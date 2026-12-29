"""From what the reviewers write to one record. Each reviewer writes places and sentences. The tools add status, source text and coverage, check one result and join all.

Coverage comes only from receipts of printed pages (same file hash): nobody can claim a line that was not printed.
"""
import json

from _review_common import ALLOWED, SCHEMA, WORKER_SLUG, allowed_message, receipt_name, valid_receipts
from evidence import add_quotes, evidence_errors, to_evidence
from quality import thin, unfinished
from ranges import covers, merged

FINDING = ('title', 'condition', 'impact', 'recommendation', 'why', 'against')
TOLD = ('title', 'condition', 'impact', 'recommendation', 'why')  # what the reader acts on. against may say that there is nothing
FLOW = ('id', 'expected', 'basis', 'condition', 'result')


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def receipts_by_file(receipt_files, entries):
    found = {}
    for row in valid_receipts(receipt_files, entries):
        found.setdefault(row['file'], []).append([row['start'], row['end']])
    return {file: merged(spans) for file, spans in found.items()}


def complete(data, root, entries, read):
    """Turn places into evidence and set the status of findings, in place. Returns the problems."""
    owners = [owner for kind in ('findings', 'flows') for owner in data[kind] if isinstance(owner, dict)]
    problems = [problem for owner in owners if (problem := to_evidence(owner))]
    for finding in data['findings']:
        if isinstance(finding, dict):
            finding.setdefault('status', 'accepted')
    return problems + add_quotes(owners, root, entries, read)


def finding_errors(finding, label, told=True):
    """What a finding needs before anybody can judge or read it."""
    if not isinstance(finding, dict):
        return [f'{label}: not an object']
    missing = [key for key in FINDING if not filled(finding.get(key))]
    errors = [f"{label}: {', '.join(missing)} missing"] if missing else []
    # 2026-12-29: a critical finding whose reason was "TODO" reached the report, because only empty fields were refused
    empty = [key for key in FINDING if told and key not in missing and (unfinished(finding[key]) or key in TOLD and thin(finding[key]))]
    if empty:
        errors.append(f"{label}: {', '.join(empty)}: write what happens in a sentence, not a placeholder")
    for key in ('priority', 'status'):
        if finding.get(key) not in ALLOWED[f'findings[].{key}']:
            errors.append(allowed_message(label, f'findings[].{key}'))
    evidence = finding.get('evidence')
    if not isinstance(evidence, list) or not evidence:
        errors.append(f'{label}: at needs at least one place')
    elif not any(isinstance(e, dict) and e.get('anchor') for e in evidence):
        errors.append(f'{label}: needs an anchor, exact text from the first place you cite')
    if finding.get('status') == 'needs_check' and (not filled(finding.get('next_check')) or told and unfinished(finding['next_check'])):
        errors.append(f'{label}: needs_check needs next_check, what to run or look at and what to expect')
    return errors


def flow_errors(flow, label):
    if not isinstance(flow, dict):
        return [f'{label}: not an object']
    missing = [key for key in FLOW if not filled(flow.get(key))]
    errors = [f"{label}: {', '.join(missing)} missing"] if missing else []
    if not isinstance(flow.get('evidence'), list) or not flow['evidence']:
        errors.append(f'{label}: at needs at least one place')
    return errors


def result_errors(result, run_id, root, entries, work):
    """Is this the finished result of one reviewer of this review?"""
    if not isinstance(result, dict) or result.get('schema_version') != SCHEMA or result.get('run_id') != run_id:
        return ['not a result of this review']
    worker = result.get('worker')
    if not isinstance(worker, str) or not WORKER_SLUG.fullmatch(worker):
        return ['worker: a short name (lowercase letters, digits, hyphens) is required']
    if any(not isinstance(result.get(key), list) for key in ('findings', 'flows', 'dropped', 'limitations')) or not isinstance(result.get('answers', []), list):
        return ['findings, flows, dropped, answers and limitations must be lists']
    errors, read = [], receipts_by_file([work / receipt_name(worker)], entries)
    for kind, check in (('findings', finding_errors), ('flows', flow_errors)):
        for i, owner in enumerate(result[kind], 1):
            label = f'{worker} {kind[:-1]} {i}'
            problems = check(owner, label)
            if kind == 'findings' and isinstance(owner, dict) and owner.get('status') == 'rejected':
                problems.append(f'{label}: only the lead can mark a finding rejected. Use dropped with a cited reason or needs_check')
            for item in owner.get('evidence') or [] if not problems else []:
                problems += evidence_errors(item, root, label)
                if not problems and not covers(read.get(item['file'], []), [[item['start'], item['end']]]):
                    problems.append(f'{label}: these lines were not printed for this reviewer')
            errors += problems
    return errors


def join(record, results, root, entries, work):
    """The record with every result in it, and the problems. Findings get the reviewer in front of their id. Nobody's verdict is changed here:
    the lead decides about findings that touch the same place."""
    record, problems, team = json.loads(json.dumps(record)), [], []
    for name, result in results:
        wrong = result_errors(result, record['run_id'], root, entries, work)
        if not wrong and any(row['worker'] == result['worker'] for row in team):
            wrong = ['more than one result from the same reviewer']
        if wrong:
            problems += [f'{name}: {p}' for p in wrong]
            continue
        worker = result['worker']
        for kind in ('findings', 'flows'):
            record[kind] += [{**one, 'id': f"{worker}-{one['id']}", 'worker': worker} for one in result[kind]]
        record['settled'] += [{**{key: one[key] for key in ('file', 'start', 'end', 'text', 'settled_at', 'because')}, 'worker': worker} for one in result['dropped']]
        record['answers'] = record.get('answers', []) + [{**one, 'worker': worker, **({'finding': f"{worker}-{one['finding']}"} if 'finding' in one else {})} for one in result.get('answers') or []]
        record['limitations'] += [text if worker == 'lead' else f'[{worker}] {text}' for text in result['limitations'] if filled(text)]
        noted = {n for one in result['findings'] for n in one.get('notes') or () if type(n) is int}
        team.append({'worker': worker, 'findings': len(result['findings']), 'settled': len(result['dropped']), 'notes': len(noted) + len(result['dropped'])})
    record['team'] = team
    return record, problems


def noted(data):
    """How many suspicions the reviewers wrote down. None for a record that does not say so."""
    counts = [row.get('notes') for row in data['team'] if isinstance(row, dict)]
    return sum(counts) if counts and all(type(n) is int for n in counts) else None
