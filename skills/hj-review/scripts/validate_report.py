#!/usr/bin/env python3
"""Check a finished report against the source: quotes, scope, reading receipts, changes since the start, and that the pages say what the record says.

The status follows from the record, nobody can set it. "complete" means that every line of the declared scope was printed to a reviewer, that nothing changed
since the start and that what was left out is explained. It does not mean that every bug was found.
2026-12-24: a line that the tools never print (a private key, or longer than 12,000 characters) has to be explained, too. Before, four rows of numbers kept a review
of 81,658 lines "not finished" for ever.
"""
import argparse
from collections import Counter
from functools import partial
import json
from pathlib import Path
import re

from _review_common import (ALLOWED, MANIFEST_SEAL, SCHEMA, UsageError, allowed_message, confined, error_reason, load_json, masked_text, receipt_name, redact_lines, skill_config, valid_receipts)
from build_manifest import NEEDS_REASON, changed
from evidence import evidence_errors
from feature_map import RISKS
from ranges import count, covers, missing_ranges, ranges_valid, runs
from quality import answer_errors, cites_line, settlement_errors, thin, trace_errors
from record import filled, finding_errors, flow_errors, noted, receipts_by_file
from review_state import fingerprint, lead_receipts, recorded_tests, workdir
from sizing import CAPS
from steering import talking_lines


def header_errors(data):
    if not isinstance(data, dict) or data.get('schema_version') != SCHEMA:
        return [f'A record with schema_version {SCHEMA} is required. Check a record of another version with the version that made it']
    errors = [f'{key}: missing' for key in ('run_id', 'project', 'date', 'target', 'summary', 'snapshot') if not filled(data.get(key))]
    errors += [allowed_message(key, key) for key in ('report_language', 'mode', 'scope_type') if data.get(key) not in ALLOWED[key]]
    errors += [f'{key}: a list is required' for key in ('coverage', 'flows', 'findings', 'settled', 'limitations', 'checks', 'team') if not isinstance(data.get(key), list)]
    errors += [f'{key}: a list is required' for key in ('features', 'views', 'answers') if not isinstance(data.get(key, []), list)]
    reviewer = data.get('reviewer')
    if not isinstance(reviewer, dict) or not all(filled(reviewer.get(key)) for key in ('model', 'source')):
        errors.append('reviewer: the model name and how it was confirmed are required')
    elif not re.fullmatch(r'[a-z0-9][a-z0-9.-]*', reviewer['model']):
        errors.append('reviewer.model: use only lowercase letters, digits, dots and hyphens')
    return errors


def start_list(data, base, root):
    """The start list, if it is the one that this review began with."""
    snapshot = load_json(confined(base, data['snapshot']))
    if snapshot.get('schema_version') != SCHEMA or snapshot.get('target') != str(root):
        raise UsageError('The start list belongs to another target or version')
    seal = Path(base) / (data['snapshot'].removesuffix('.manifest.json') + '.work') / MANIFEST_SEAL
    if not seal.is_file() or seal.is_symlink() or seal.read_text(encoding='utf-8').strip() != fingerprint(snapshot):
        raise UsageError('The start list was edited after the start, so nothing can be checked against it. Start a new review')
    if any(snapshot.get(key) != data.get(key) for key in ('run_id', 'report_language', 'scope_type')):
        raise UsageError('The start list and the record belong to different reviews')
    workdir(base, data)
    return snapshot


def drift(snapshot, now, moved):
    """(errors, warnings): what changed in the project since the start."""
    errors, warnings = [], []
    if moved or now['entries'] != snapshot['entries'] or now['manifest_hash'] != snapshot['manifest_hash']:
        errors.append('The files changed after the start: ' + (', '.join(moved[:5]) or 'the list differs') + '. Start a new review')
    elif now['git'].get('head') != snapshot['git'].get('head'):  # the hashes guard the content, so a commit during the review is no harm
        before, after = ((info.get('head') or 'none')[:7] for info in (snapshot['git'], now['git']))
        warnings.append(f'HEAD moved from {before} to {after}. The reviewed files are the same')
    if now['secret_files'] != snapshot['secret_files']:
        warnings.append('The list of files that look like secrets differs from the start')
    new = sorted(s[3:] for s in set(now['git'].get('status', [])) - set(snapshot['git'].get('status', [])) if s.startswith('?? '))
    if new:
        warnings.append(f"{len(new)} new untracked files since the start: {', '.join(new[:5])}")
    for row in snapshot['errors'][:5]:
        warnings.append(f"Cannot be read: {row['file']} ({row['reason']})")
    return errors, warnings


def out_of_sight(root, file):
    """(lines whose masked part looks like a call or a statement: running code may hide there, {line: what it is} for lines that are never printed, lines that speak to an AI)"""
    try:
        rows = masked_text(file, confined(root, file).read_bytes())
    except (OSError, ValueError):
        return [], {}, []  # an unreadable file is caught by the comparison with the start list
    return [row['line'] for row in rows if any(m.get('code_like') for m in row['masked'])], {row['line']: row['text'] for row in rows if row['withheld']}, talking_lines([row['text'] for row in rows])


def changed_spans(record, total):
    """Changed lines, plus one line on each side of a deletion."""
    spans = [list(span) for span in record.get('lines', [])] + [[max(1, n), min(total, n + 1)] for n in record.get('removed_after', [])]
    return [[a, min(b, total)] for a, b in spans if 1 <= a <= min(b, total)]


def coverage(data, snapshot, receipts, root):
    """(errors, view): which lines of the scope were printed, what is missing, and what was set aside at the start."""
    entries, set_aside = {e['file']: e for e in snapshot['entries']}, snapshot.get('set_aside') or {}
    errors, seen, view = [], set(), {'files': 0, 'lines': 0, 'read': 0, 'unread': {}, 'unopened': {}, 'set_aside': Counter(), 'hidden': [], 'to_an_ai': []}
    for i, item in enumerate(data['coverage'], 1):
        file = item.get('file') if isinstance(item, dict) else None
        if file not in entries or file in seen:
            errors.append(f'coverage {i}: file outside the scope or listed twice')
            continue
        seen.add(file)
        total, read = entries[file]['lines'], item.get('ranges')
        if not ranges_valid(read, total):
            errors.append(f'coverage {i}: invalid line range')
            continue
        if not covers(receipts.get(file, []), read):
            errors.append(f'coverage {i}: {file} has ranges that were never printed')
        required = [[1, total]] if total else []
        if data['scope_type'] == 'change':
            required = item.get('required_ranges') or []
            touched = changed_spans(((snapshot.get('change') or {}).get('files') or {}).get(file, {}), total)
            if not ranges_valid(required, total) or not covers(required, touched):
                errors.append(f'coverage {i}: required_ranges leaves out changed lines')
        if file in set_aside and not covers(read, required):
            view['set_aside'][set_aside[file]] += 1
            continue
        view['files'] += 1
        view['lines'] += count(required)
        if entries[file].get('large'):
            view['unread'][file] = [[1, max(1, total)]]
            continue
        suspect, unopened, talking = out_of_sight(root, file)
        view['hidden'] += [f'{file}:{n}' for n in suspect]
        if (snapshot.get('contract') or {}).get('names_texts_to_an_ai'):  # reports from before 2026-12-27 have no such line
            view['to_an_ai'] += ([file] if talking_lines([file]) else []) + [f'{file}:{n}' for n in talking]
        gaps = missing_ranges(read, required)
        view['read'] += count(required) - count(gaps)
        if shut := [n for a, b in gaps for n in range(a, b + 1) if n in unopened]:
            view['unopened'][file] = [[a, b, unopened[a]] for a, b in runs(shut)]
            gaps = missing_ranges([*read, *runs(shut)], required)
        if gaps:
            view['unread'][file] = gaps
    if entries.keys() - seen:
        errors.append(f'coverage: {len(entries.keys() - seen)} files of the start list are missing')
    return errors, view


def feature_errors(data):
    """What the map of the scout adds to a record. A review without a map has none of it."""
    errors, ids = [], {f.get('id') for f in data['findings'] if isinstance(f, dict)}
    for kind, needed in (('features', ('name', 'does', 'loses')), ('views', ('name', 'why'))):
        for i, one in enumerate(data.get(kind) or [], 1):
            if not isinstance(one, dict) or not all(filled(one.get(key)) for key in needed) or not all(type(one.get(key)) is int for key in ('files', 'loc')):
                errors.append(f"{kind[:-1]} {i}: {', '.join(needed)}, files and loc are required")
            elif not isinstance(one.get('readers'), list) or not isinstance(one.get('findings'), list) or not set(one['findings']) <= ids or (kind == 'features' and one.get('risk') not in RISKS):
                errors.append(f'{kind[:-1]} {i}: risk, readers or findings do not fit this record')
    names = {one['name'] for kind in ('features', 'views') for one in data.get(kind) or [] if isinstance(one, dict) and filled(one.get('name'))}
    for i, one in enumerate(data.get('answers') or [], 1):
        if not isinstance(one, dict) or not all(filled(one.get(key)) for key in ('part', 'ask', 'answer', 'at')) or one['part'] not in names:
            errors.append(f'answer {i}: part (a feature or view), ask, answer and at are required')
    return errors


def told(snapshot):
    """Was the review started by v10.7 or later? Then findings need content and the report says what was printed. Older ones keep their rules and wording, so that they still pass."""
    return bool((snapshot.get('contract') or {}).get('tells_what_happens'))


def content_errors(data, snapshot):
    """Findings, features, promises, checks and approval."""
    errors = feature_errors(data)
    for kind, check in (('findings', partial(finding_errors, told=told(snapshot))), ('flows', flow_errors)):
        ids = [owner.get('id') for owner in data[kind] if isinstance(owner, dict)]
        if len(ids) != len(set(ids)) or not all(map(filled, ids)):
            errors.append(f'{kind}: every one needs its own id')
        for i, owner in enumerate(data[kind], 1):
            errors += check(owner, f'{kind[:-1]} {i}')
    for i, check in enumerate(data['checks'], 1):
        if not isinstance(check, dict) or not all(filled(check.get(key)) for key in ('command', 'result')) or check.get('outcome') not in ALLOWED['checks[].outcome']:
            errors.append(f"check {i}: command, result and outcome ({' / '.join(ALLOWED['checks[].outcome'])}) are required")
    if not all(isinstance(text, str) for text in data['limitations']):
        errors.append('limitations: a list of sentences is required')
    if data['scope_type'] == 'change':
        impact = data.get('impact')
        empty = [key for key in ('api', 'config', 'deploy') if not isinstance(impact, dict) or not filled(impact.get(key))]
        if empty or not filled(data.get('scope_note')):
            errors.append('A change review needs scope_note and its impact on api, config and deploy ("not applicable, because ..." counts). Empty: ' + ', '.join(empty or ['scope_note']))
    approval = data.get('approval')
    agents = approval.get('agents') if isinstance(approval, dict) else None
    cap = CAPS.get(snapshot.get('skill'), skill_config()['max_workers'])
    if type(agents) is not int or agents < 0 or (data['mode'] == 'solo') != (agents == 0):
        errors.append('approval: the headcount does not fit the mode')
    elif agents and (not filled(approval.get('record')) or not isinstance(approval.get('roles'), list) or len(approval['roles']) != agents):
        errors.append('approval: the words of the approval and the role of every reviewer are required')
    elif agents > cap:
        errors.append(f"approval: {snapshot.get('skill')} allows up to {cap} reviewers")
    return errors


def texts(value, place=''):
    """(where, text) of everything somebody wrote. Not the quotes: they are compared with the masked source, and user interface text such as "password" = "Kennwort" is no secret."""
    if isinstance(value, str):
        yield place, value
    elif isinstance(value, dict):
        for key, one in value.items():
            if key not in ('quote', 'anchor'):
                yield from texts(one, f"{value['id']} {key}" if filled(value.get('id')) else place if place.startswith('findings') else f'{place} {key}'.strip())
    elif isinstance(value, list):
        for one in value:
            yield from texts(one, place)


def proof_errors(data, work, root, entries, contract):
    """Recheck what each owner owed, even if somebody edited the merged record."""
    problems = []
    done = {row['worker'] for row in data['team'] if isinstance(row, dict) and filled(row.get('worker'))}
    assignments = {p.stem.removeprefix('assign-'): p for p in work.glob('assign-*.json')}
    if len(done) != len(data['team']) or not done <= assignments.keys():
        return ['The list of reviewers does not match the assignments']
    if any(not isinstance(one, dict) or one.get('worker') not in done for one in data.get('answers', []) + data['flows'] + data['settled']):
        return ['An answer, trace or settled note belongs to an unknown reviewer']
    if any(thin(one.get('because')) or not filled(one.get('settled_at')) for one in data['settled']):
        problems.append('Each settled note needs a source location and a concrete explanation')
    if contract.get('verify_drops'):
        lead_read = receipts_by_file(lead_receipts(work, data['mode'] == 'solo'), entries)
        for finding in data['findings']:
            if finding['status'] != 'rejected':
                continue
            if not filled(finding.get('reason')):
                problems.append(f"{finding['id']}: a rejected finding needs a reason")
            elif finding['priority'] in ('P1', 'P2') and not cites_line(finding['reason'], entries, lead_read):
                problems.append(f"{finding['id']}: drop cites no line printed for the lead")
    counts = Counter(one['worker'] for one in data['settled'])
    if any(row.get('settled') != counts[row['worker']] or type(row.get('notes', 0)) is not int or row.get('notes', row['settled']) < row['settled'] for row in data['team']):
        problems.append('Settled notes do not match the reviewer totals')
    for worker in sorted(done):
        path = assignments[worker]
        if path.is_symlink():
            return ['An assignment cannot be a link']
        assignment = load_json(path)
        if worker != assignment['worker']:
            return ['An assignment names a different reviewer']
        read = receipts_by_file([work / receipt_name(worker)], entries)
        mine = lambda kind: [one for one in data.get(kind, []) if one.get('worker') == worker]
        if contract.get('verify_drops'):
            problems += settlement_errors(mine('settled'), worker, work, root, entries, read)
        problems += answer_errors(assignment, mine('answers'), root, entries, read)
        flows = mine('flows')
        problems += trace_errors(assignment, flows, contract)
        for flow in flows:
            for item in flow['evidence']:
                if not isinstance(item, dict) or not isinstance(item.get('file'), str) or type(item.get('start')) is not int or type(item.get('end')) is not int:
                    problems.append(f"{worker}: invalid trace evidence")
                elif not covers(read.get(item['file'], []), [[item['start'], item['end']]]):
                    problems.append(f"{worker}: trace cites a line not shown to this reviewer")
    return problems


def check_data(data, base, expected_root=None):
    """{errors, warnings, review_status, unconfirmed, view, aside}. view holds what the first page of the report tells about the scope.
    unconfirmed: everything was printed, but nobody left a note or a finding. The tools cannot tell clean code from a reader who did not look (2026-12-29)."""
    errors, warnings, view, receipts, aside = [], [], {}, {}, []

    def result(status='partial'):
        silent = status == 'complete' and not view['older'] and not data['findings'] and noted(data) == 0
        return {'errors': errors, 'warnings': warnings, 'review_status': status, 'unconfirmed': silent, 'view': view, 'aside': aside}
    errors += header_errors(data)
    if errors:
        return result()
    root = Path(data['target']).expanduser().resolve(strict=True)
    if expected_root and root != Path(expected_root).expanduser().resolve(strict=True):
        errors.append('target: differs from the folder given on the command line')
    try:
        snapshot = start_list(data, base, root)
    except UsageError as error:
        errors.append(str(error))
        return result()
    entries = {e['file']: e for e in snapshot['entries']}
    aside += snapshot.get('set_aside') or {}
    moved, now = changed(snapshot)
    wrong, notes = drift(snapshot, now, moved)
    errors += wrong
    warnings += notes
    for row in valid_receipts(sorted(workdir(base, data).glob('reads*.jsonl')), entries):
        receipts.setdefault(row['file'], []).append([row['start'], row['end']])
    wrong, view = coverage(data, snapshot, receipts, root)
    view['older'] = not told(snapshot)
    errors += wrong + content_errors(data, snapshot)
    contract = snapshot.get('contract', {})
    work = workdir(base, data)
    pending = False
    if contract and not errors:
        errors += proof_errors(data, work, root, entries, contract)
        if 'part_status' in data and (thin(data['summary']) or data.get('scope_review') and thin(data['scope_review'])):
            errors.append('The summary or scope explanation contains a placeholder')
        pending = len(data['team']) < max(1, data['approval']['agents'])
        if pending:
            warnings.append('A reviewer did not finish this review')
        if not any(data.get(k) for k in ('flows', 'answers', 'findings', 'settled')):
            pending = True
            warnings.append('No reviewed behavior or resolved suspicion. Limitations alone leave this review partial.')
        if bool(data.get('tests_requested')) != contract['tests']:
            errors.append('Test request differs from the start list')
        checks = data['checks']
        # Frozen reports can predate a later rerun on this draft.
        recorded = recorded_tests(work, snapshot['run_id']) if contract['tests'] else []
        if checks != recorded[:len(checks)] or contract['tests'] and data.get('test_receipts') != fingerprint(checks):
            errors.append('Test results do not match the execution receipts')
        if contract['tests'] and (not checks or any(c['outcome'] != 'pass' for c in checks)):
            pending = True
            warnings.append('Requested tests are missing, blocked or failed. See the test results.')
    reasons = Counter(row['reason'] for row in snapshot['omitted'] if row['file'] != '.git')
    kinds = Counter(Path(row['file']).suffix.lower() or Path(row['file']).name for row in snapshot['omitted'] if row['reason'] == 'unlisted-text')
    kinds.update({name: reasons[name] for name in NEEDS_REASON if name != 'unlisted-text' and reasons[name]})
    view.update(excluded=sum(reasons.values()), left_out=sorted(kinds.items(), key=lambda x: (-x[1], x[0])), sealed=[row['file'] for row in snapshot['secret_files']],
                asked_out=[*snapshot['scope']['exclude_paths'], *snapshot['scope']['exclude_dirs']], sealed_in_git=[row['file'] for row in snapshot['secret_files'] if row.get('tracked')], unreadable=[row['file'] for row in snapshot['errors']])
    secret = list(dict.fromkeys(place for place, text in texts(data) if any(row['kinds'] for row in redact_lines(text))))
    if secret:
        errors.append(f"Something that looks like a secret stands in the text of {', '.join(secret[:5])}. Describe it without the value")
    if type(data.get('receipts')) is not int or data['receipts'] > sum(map(len, receipts.values())):
        errors.append('receipts must be a number, and not more than were written')
    if not errors:  # the most expensive comparison comes last, and file by file, because then each file is masked once
        items = [(owner, item) for kind in ('findings', 'flows') for owner in data[kind] for item in owner['evidence']]
        for owner, item in sorted(items, key=lambda pair: str(pair[1].get('file'))):
            label = f"{owner['id']} {item.get('file')}:{item.get('start')}-{item.get('end')}"
            wrong = evidence_errors(item, root, label)
            if not wrong and not covers(receipts.get(item['file'], []), [[item['start'], item['end']]]):
                wrong = [f'{label}: these lines were never printed']
            errors += wrong
    explained = filled(data.get('scope_review'))
    if not explained:
        warnings += [f'{what}. Explain it in scope_review' for what in (
            view['left_out'] and 'Files were left out: ' + ', '.join(f'{k} {n}' for k, n in view['left_out'][:8]),
            view['hidden'] and 'Masked text may hide running code: ' + ', '.join(view['hidden'][:5]),
            view['unopened'] and 'Lines that are never printed: ' + ', '.join(f'{file}:{rows[0][0]}' for file, rows in list(view['unopened'].items())[:5])) if what]
    unfinished = errors or pending or view['unread'] or view['unreadable'] or not explained and (view['left_out'] or view['hidden'] or view['unopened'])
    status = 'partial' if unfinished else 'complete'
    if not errors and data.get('part_status', status) != status:
        errors.append('Saved part status differs from the verified review')
    return result('partial' if errors else status)


def check_pages(data, result, report):
    """The pages must be exactly what the record gives."""
    from report_pages import documents
    return [f'{page.name}: missing, or it differs from the record' for page, text in documents(data, result, report).items()
            if page.is_symlink() or not page.is_file() or page.read_bytes() != text.encode('utf-8')]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('report', help='The first page of a report, <name>.md. Its record <name>-data.json lies next to it')
    ap.add_argument('--root', help='The folder that was reviewed, if you want to be sure it is this one')
    args = ap.parse_args()
    try:
        report = Path(args.report).expanduser().resolve(strict=True)
        report = report.with_name(report.name.removesuffix('-data.json') + '.md') if report.name.endswith('-data.json') else report
        record = report.with_name(report.stem + '-data.json')
        if report.suffix != '.md' or not record.is_file():
            raise UsageError('Pass the first page of a report, <name>.md, with its record <name>-data.json next to it')
        data = load_json(record)
        result = check_data(data, report.parent, args.root)
        if not result['errors']:
            result['errors'] += check_pages(data, result, report)
        if result['errors']:
            result['review_status'] = 'partial'
        result.pop('aside')
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return int(bool(result['errors']))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'error', 'note': error_reason(error)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
