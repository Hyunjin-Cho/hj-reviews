"""Evidence is source text with its place. Here a place becomes evidence, and evidence is compared with the source.

A place such as "src/a.py:12-18" is refused when the line was not printed for this reviewer, when the file changed since the start, or when the anchor
(a few words the reviewer copied from that line) is somewhere else. So a wrong line number cannot end in a quote of an unrelated line.
"""
import re

from _review_common import UsageError, confined, digest, safe_source
from ranges import covers

PLACE = re.compile(r'(.+?):(\d+)(?:-(\d+))?')


def to_evidence(owner):
    """"at" of a finding or flow becomes "evidence". Returns the problem, and then leaves it as it was, so that nothing gets lost."""
    places, evidence = owner.get('at'), []
    if places is None:
        return None
    for place in [places] if isinstance(places, str) else places if isinstance(places, list) else [None]:
        match = PLACE.fullmatch(place.strip()) if isinstance(place, str) else None
        if not match:
            return f"{owner.get('id', '?')}: write each place in at as path:start-end"
        evidence.append({'file': match[1], 'start': int(match[2]), 'end': int(match[3] or match[2])})
    del owner['at']
    anchor = owner.pop('anchor', None)
    if anchor and evidence:
        evidence[0]['anchor'] = anchor
    owner['evidence'] = list(owner.get('evidence') or []) + evidence
    return None


def anchor_problem(anchor, quote, rows):
    if not isinstance(anchor, str) or len(anchor.strip()) < 4:
        return 'anchor must be source text of 4 or more characters that is really on that line'
    if anchor.strip() in quote:
        return None
    places = [row['line'] for row in rows if anchor.strip().split('\n')[0] in row['text']]
    return 'anchor is not in this line range. ' + (f'The same text is on line {", ".join(map(str, places[:5]))}' if places else 'It is nowhere in the file')


def add_quotes(owners, root, entries, read):
    """Write the masked source text into every place, in place. read: {file: ranges that were printed}. Returns the problems."""
    problems, sources = [], {}
    for owner in owners:
        for item in owner.get('evidence') or []:
            if not isinstance(item, dict):
                problems.append(f"{owner.get('id', '?')}: evidence must be places as path:start-end")
                continue
            file, start, end = item.get('file'), item.get('start'), item.get('end')
            label = f"{owner.get('id', '?')} {file}:{start}-{end}"
            if type(start) is not int or type(end) is not int or file not in entries:
                problems.append(f'{label}: this is not a file of this review with line numbers')
                continue
            if not covers(read.get(file, []), [[start, end]]):
                problems.append(f'{label}: these lines were not printed for this reviewer. Open them with --show first')
                continue
            if file not in sources:
                try:
                    data, rows = safe_source(root, file)
                except (OSError, ValueError):
                    problems.append(f'{label}: the file cannot be read any more. It was moved, deleted or changed after the start')
                    continue
                sources[file] = (digest(data), rows)
            sha, rows = sources[file]
            if sha != entries[file]['sha256']:
                problems.append(f'{label}: the file changed after the start')
            elif not 1 <= start <= end <= len(rows) or any(r['withheld'] for r in rows[start - 1:end]):
                problems.append(f'{label}: outside the file or in a sealed block')
            else:
                quote = '\n'.join(r['text'] for r in rows[start - 1:end])
                problem = anchor_problem(item['anchor'], quote, rows) if item.get('anchor') is not None else None
                if problem:
                    problems.append(f'{label}: {problem}')
                elif item.get('quote', quote) != quote or item.get('sha256', sha) != sha:
                    problems.append(f'{label}: the quote differs from the source')
                else:
                    item['quote'], item['sha256'] = quote, sha
    return problems


def evidence_errors(item, root, label='evidence'):
    """Compare one finished piece of evidence with the source."""
    if not isinstance(item, dict):
        return [f'{label}: not an evidence object']
    try:
        confined(root, item['file'])
        data, rows = safe_source(root, item['file'])
        start, end, quote = item['start'], item['end'], item['quote']
        if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(rows):
            return [f'{label}: invalid line range']
        if not isinstance(quote, str) or not quote.strip():
            return [f'{label}: source quote is missing']
        if any(row['withheld'] for row in rows[start - 1:end]):
            return [f'{label}: sealed secret block']
        expected, errors = '\n'.join(row['text'] for row in rows[start - 1:end]), []
        if quote != expected:
            errors.append(f'{label}: quote mismatch (source not printed)')
        if 'anchor' in item and anchor_problem(item['anchor'], expected, rows):
            errors.append(f'{label}: anchor is not in the source of this line range')
        if item.get('sha256') != digest(data):
            errors.append(f'{label}: the file changed after it was quoted')
        return errors
    except (OSError, ValueError, KeyError, TypeError) as error:
        return [f'{label}: ' + (str(error) if isinstance(error, UsageError) else 'invalid path or format, or the file cannot be read')]
