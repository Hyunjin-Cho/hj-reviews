"""The lead's judgment: which findings belong together, how they are shown next to their source, and what one verdict changes.

Verdicts: keep · drop (reason) · same (as: id of the one to keep) · check (reason: what to run or look at). A priority may correct P1, P2 or P3.
The verdict is a judgment of the lead. The tool checks only that it is complete and that nothing disappears without a trace: a dropped candidate stays in the
report with the reason, and a double one is named at the one that is kept.
"""
from _review_common import digest, receipt_name, safe_source
from ranges import merged, runs

AROUND = 8  # lines of source on each side of a cited place
AROUND_MINOR, PLACES, PLACES_MINOR = 3, 4, 2  # a minor finding of one reviewer is shown shorter: there are many of them
NEAR = 3    # places this close count as the same place


def places(finding):
    return [(e['file'], e['start'], e['end']) for e in finding.get('evidence') or []
            if isinstance(e, dict) and type(e.get('start')) is int and type(e.get('end')) is int]


def touching(one, other):
    """Do the first two places of two findings meet? The first is where it goes wrong, the second its other side, and two reviewers may name them the other way round."""
    return any(fa == fb and sa <= eb + NEAR and sb <= ea + NEAR for fa, sa, ea in places(one)[:2] for fb, sb, eb in places(other)[:2])


def groups(findings):
    """Findings that touch each other are probably one problem. The most serious group first."""
    result = []
    for finding in findings:
        near = [g for g in result if any(touching(finding, other) for other in g)]
        for g in near:
            result.remove(g)
        result.append([f for g in near for f in g] + [finding])
    order = {'P1': 0, 'P2': 1, 'P3': 2}
    return sorted(result, key=lambda g: (min(order.get(f.get('priority'), 3) for f in g), str(g[0].get('id'))))


def claims_text(finding):
    rows = [f"[{finding['id']}] {finding['priority']}{' (reviewer is not sure)' if finding['status'] == 'needs_check' else ''} · {finding['title']}",
            '  at: ' + ', '.join(f'{f}:{a}-{b}' for f, a, b in places(finding))]
    rows += [f'  {label}: {finding[key].strip()}' for label, key in (('when', 'condition'), ('effect', 'impact'), ('why', 'why'), ('against', 'against'), ('to settle', 'next_check')) if finding.get(key)]
    return '\n'.join(rows)


def candidate_text(root, group, cache):
    """(claims and source of findings that belong together, receipts for the source)"""
    minor = len(group) == 1 and group[0]['priority'] == 'P3'
    source, receipts = source_text(root, [p for f in group for p in places(f)[:PLACES_MINOR if minor else PLACES]], cache, AROUND_MINOR if minor else AROUND)
    return ('=== maybe one problem, found more than once\n' if len(group) > 1 else '=== candidate\n') + '\n'.join(map(claims_text, group)) + f'\n{source}\n', receipts


def source_text(root, spots, cache, around=AROUND):
    """Masked source around the places, joined where they touch, plus the receipts for it."""
    wanted, out, receipts = {}, [], []
    for file, start, end in spots:
        if file not in cache:
            data, rows = safe_source(root, file)
            cache[file] = (digest(data), rows)
        total = len(cache[file][1])
        wanted.setdefault(file, []).append([max(1, start - around), min(total, end + around)])
    for file, spans in wanted.items():
        sha, rows = cache[file]
        for start, end in merged(spans):
            body = '\n'.join(f"{n}\t{rows[n - 1]['text']}" for n in range(start, end + 1))
            out.append(f'--- {file}\n{body}')
            receipts += [{'file': file, 'start': a, 'end': b, 'sha256': sha, 'bytes': 0, 'receipt': receipt_name(None)}
                         for a, b in runs(n for n in range(start, end + 1) if not rows[n - 1]['withheld'])]
    return '\n'.join(out), receipts


def wrong_verdicts(findings, verdicts):
    """{id: what is wrong with its verdict}. Such a verdict does not count, and its candidate stays open."""
    known, problems = {f['id']: f for f in findings}, {}
    for name, one in verdicts.items():
        if one['verdict'] in ('drop', 'check') and not one.get('reason'):
            problems[name] = f"{one['verdict']} needs a reason"
        elif one.get('priority') not in (None, known[name]['priority']) and not one.get('reason'):
            problems[name] = 'a corrected priority needs a reason'
    for name, one in verdicts.items():
        if one['verdict'] == 'same':
            other = one.get('as')
            if other not in known or other == name or other in problems or verdicts.get(other, {'verdict': 'keep'})['verdict'] not in ('keep', 'check'):
                problems[name] = 'same needs the id of a candidate that is kept'
    return problems


def apply(findings, verdicts):
    """The findings after the verdicts. Only checked verdicts (wrong_verdicts) may come here."""
    known = {f['id']: f for f in findings}
    for name, one in verdicts.items():
        finding, reason = known[name], one.get('reason')
        finding['priority'] = one.get('priority') or finding['priority']
        if one['verdict'] == 'keep':
            finding['status'] = 'accepted'
        elif one['verdict'] == 'check':
            finding['status'], finding['next_check'] = 'needs_check', reason
        elif one['verdict'] == 'drop':
            finding['status'] = 'rejected'
        if reason and one['verdict'] != 'check':
            finding['reason'] = reason
    for name, one in verdicts.items():
        if one['verdict'] == 'same':
            kept, double = known[one['as']], known.pop(name)
            if not verdicts.get(one['as'], {}).get('priority'):  # the better explanation is kept, the more serious priority too, unless the lead corrected it
                kept['priority'] = min(kept['priority'], double['priority'])
            kept.setdefault('also_found', []).append({key: double[key] for key in ('id', 'worker', 'title')})
            seen = set(places(kept))
            kept['evidence'] += [e for e in double['evidence'] if (e['file'], e['start'], e['end']) not in seen]
    return [f for f in findings if f['id'] in known]
