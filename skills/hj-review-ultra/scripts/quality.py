"""2026-12-27. Check answers, traces and reasons to dismiss a note at submission and publication."""
from collections import Counter
from pathlib import Path
import re
import unicodedata

from _review_common import digest, safe_source
from evidence import PLACE, add_quotes
from i18n import LANGUAGES, catalog
from ranges import covers
from review_state import context_ranges

UNFINISHED = {'todo', 'tbd', 'tbc', 'fixme', 'xxx', 'wip', 'placeholder'}
TRACE = ('condition', 'result', 'failure', 'recovery', 'boundary', 'tests')


def key(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text).casefold() if c.isalnum()) if isinstance(text, str) else ''


EMPTY = {key(word) for language in LANGUAGES for word in catalog(language)['placeholders'].split('|')}
LABELS = '|'.join(re.escape(label) for language in LANGUAGES for label in catalog(language)['answer_labels'].split('|'))
NUMBERED = re.compile(rf'^\s*(?:(?:{LABELS})\s*)?#?\d+\s*[:.)-]\s*', re.I)


def answer_key(text):
    return key(NUMBERED.sub('', unicodedata.normalize('NFKC', text))) if isinstance(text, str) else ''


def placeholder(value):
    return re.sub(r'^q?\d+|\d+$', '', value) in EMPTY


def thin(text):
    value = answer_key(text)
    return len(value) < 3 or value.isdigit() or placeholder(value)


def unfinished(text):
    """A mark left for later, or a single letter. "None" is an answer here, also as one Chinese character: often nothing speaks against a finding."""
    value = answer_key(text)
    return not value or value in UNFINISHED or len(value) == 1 and value.isascii()


def settlement_errors(notes, worker, work, root, entries, read):
    """A reason to dismiss a note must refer to text shown to this reviewer, including outside the assignment."""
    errors, context, checked = [], None, {}
    for i, note in enumerate(notes, 1):
        place = note.get('settled_at')
        match = PLACE.fullmatch(place) if isinstance(place, str) else None
        if not match:
            errors.append(f'{worker} dropped {i}: settled_at needs path:line or path:start-end')
            continue
        file, first, last = match[1], int(match[2]), int(match[3] or match[2])
        if file not in entries and file not in checked:
            if context is None:
                context = context_ranges(work, worker, include_checks=True)
            try:
                data, _ = safe_source(root, file)
            except (OSError, ValueError):
                checked[file] = []
            else:
                checked[file] = context.get((file, digest(data)), [])
        spans = read.get(file, ()) if file in entries else checked[file]
        if first < 1 or first > last or not covers(spans, [[first, last]]):
            errors.append(f'{worker} dropped {i}: {place} was not printed in full for this reviewer. Use --show and reconsider it')
    return errors


def cites_line(text, entries, read=None):
    """A reason can contain spaces and brackets. Accept a full path or an unambiguous suffix."""
    for match in re.finditer(r':(\d+)(?:-(\d+))?', text):
        before = text[:match.start()]
        path = max((f for f in entries if before.endswith(f) and
                    (before == f or before[-len(f) - 1] in ' \t([{<`"\'')), key=len, default=None)
        if not path and before.split():
            short = before.split()[-1].lstrip('([{<`"\'')
            matches = [f for f in entries if f.endswith('/' + short)]
            path = matches[0] if len(matches) == 1 else None
        first, last = int(match[1]), int(match[2] or match[1])
        if path and 1 <= first <= last <= entries[path]['lines'] and (read is None or covers(read.get(path, ()), [[first, last]])):
            return True
    return False


def has_code(quote, file):
    """Reject obvious comment-only evidence without treating directives as comments."""
    if not isinstance(quote, str) or not isinstance(file, str):
        return False
    suffix = Path(file).suffix.lower()
    directives = suffix in {'.swift', '.m', '.mm', '.c', '.cc', '.cpp', '.h', '.hpp', '.rs', '.cs', '.js', '.ts'}
    for line in quote.splitlines():
        text = re.sub(r'/\*.*?\*/|<!--.*?-->', '', line).strip()
        if text.startswith('#') and not directives:
            continue
        if key(text) and not text.startswith(('//', '/*', '* ', '-- ', '<!--')):
            return True
    return False


def required(assignment, contract):
    """The named features that need a trace, or '*' for owners working without a map."""
    if assignment['position'] == 'view':
        return []
    features = [p for p in assignment.get('parts', []) if 'risk' in p]
    deep = contract.get('deep')
    if deep and not features:
        return ['*'] if contract.get('mapped') else contract.get('features') or ['*']
    return [p['name'] for p in features if deep or p['risk'] == 'high']


def trace_errors(assignment, flows, contract):
    needs = required(assignment, contract)
    problems, traced, seen = [], set(), set()
    assigned = {item['file'] for item in assignment['files']}
    files = {p['name']: {item['file'] for item in assignment['files'] if item.get('part') == i}
             for i, p in enumerate(assignment.get('parts', []))}
    for row in flows:
        if not isinstance(row, dict):
            continue
        places = {e['file'] for e in row.get('evidence') or [] if isinstance(e, dict) and has_code(e.get('quote'), e.get('file'))}
        if not places:
            problems.append('flows: cite behavior, not only a blank or comment')
        if any(placeholder(answer_key(row.get(field))) for field in ('expected', 'condition', 'result', 'basis')):
            problems.append('flows: replace placeholder text with a concrete condition, source and observed result')
        if not needs or not key(row.get('feature')):
            continue
        name = row['feature']
        if '*' not in needs and name not in needs:
            continue
        traced.add(name)
        label = f'{name} trace'
        missing = [k for k in TRACE if thin(row.get(k))]
        if missing:
            problems.append(f"{label}: describe {', '.join(missing)}")
        if key(row.get('condition')) == key(row.get('failure')):
            problems.append(f'{label}: distinguish the failure condition from the normal case')
        signature = tuple(key(row.get(k)) for k in TRACE)
        if signature in seen:
            problems.append(f'{label}: repeated trace for another feature')
        seen.add(signature)
        if not places.intersection(files.get(name, assigned)):
            problems.append(f'{label}: cite the assigned feature')
        if len(places) < 2 and thin(row.get('local')):
            problems.append(f'{label}: cite both sides of the boundary or explain in local why it ends in one file')
    left = [name for name in needs if name not in traced and not (name == '*' and traced)]
    if left:
        problems.append('Missing feature trace: ' + ', '.join(left))
    return problems


def answer_errors(assignment, answers, root, entries, read):
    """Each answer must account for its own question, using short spans actually shown to that worker."""
    parts = assignment.get('parts', [])
    expected = Counter((p['name'], ask) for p in parts for ask in p['ask'])
    files = {p['name']: set(p.get('path', [])) for p in parts}
    for item in assignment['files']:
        if 'part' in item:
            files[parts[item['part']]['name']].add(item['file'])
    problems, seen, refs = [], set(), []
    for i, one in enumerate(answers, 1):
        if not isinstance(one, dict):
            problems.append(f'answer {i}: object required')
            continue
        part, ask, text = one.get('part'), one.get('ask'), one.get('answer')
        label = f'answer {i}'
        if not isinstance(part, str) or not isinstance(ask, str) or expected[part, ask] <= 0:
            problems.append(f'{label}: unexpected or repeated question')
            continue
        expected[part, ask] -= 1
        norm = answer_key(text)
        if thin(text) or norm == key(ask):
            problems.append(f'{label}: state what the code does, not a placeholder or the question')
        if norm in seen:
            problems.append(f'{label}: repeated answer. Explain this condition separately')
        seen.add(norm)
        match = PLACE.fullmatch(one['at'].strip()) if isinstance(one.get('at'), str) else None
        if not match:
            problems.append(f'{label}: at must be path:line or path:start-end')
            continue
        file, start, end = match[1], int(match[2]), int(match[3] or match[2])
        if file not in files[part] and thin(one.get('via')):
            problems.append(f'{label}: cite this feature or explain the connection to {file} in via')
        if not 1 <= start <= end < start + 30:
            problems.append(f'{label}: cite 1 to 30 lines')
            continue
        refs.append({'id': label, 'evidence': [{'file': file, 'start': start, 'end': end}]})
    if +expected:
        problems.append(f'{sum(expected.values())} unanswered questions')
    problems += add_quotes(refs, root, entries, read)
    for ref in refs:
        quote = ref['evidence'][0].get('quote')
        if quote is not None and not has_code(quote, ref['evidence'][0]['file']):
            problems.append(f"{ref['id']}: a blank or comment alone cannot show the behavior")
    return problems
