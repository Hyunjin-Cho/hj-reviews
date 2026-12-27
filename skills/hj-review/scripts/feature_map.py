"""The map of the scout: what the product does for its users, which files belong to what, how bad a bug would be there, and what to ask.

2026-12-24 maintainer decision: every reviewer looks from a position of its own. Before, a recommended headcount gave every reviewer the same general questions and only
  other files. A role such as "you are a security expert" is not used: in published tests roles did not make answers better (references/method.md). A reviewer gets
  its own features, questions that fit only them, and has to answer each one with a line of code.
Two kinds of positions come out of a map:
  - features  Every file belongs to at most one. Their owners read every line of the project once.
  - views     Other angles that cross features, such as "killed between the shutter and the gallery". Their readers read code again that an owner has read, too.
"""
import re

from _review_common import UsageError, load_json
from sizing import FILE_COUNTS_AS, LEAST

RISKS = {'high': 1.5, 'normal': 1.0, 'low': 0.4}  # how much a line counts when the work is shared out. A guess, except that developer tools got 0 to 0.7 of the later fixes
MOST_FEATURES, MOST_VIEWS, ASKS = 40, 6, (2, 6)
VIEW_LINES = 15_000                               # for one view: a share of this size was tested (references/method.md)
LEFT_OVER = 0.1                                   # this much of the code may belong to no feature
ASK_LENGTH = 500


def fits(pattern, file):
    """How exactly a path, folder or pattern with * means this file. None: not at all. Brackets are plain letters, because folders may be called [id]."""
    pattern = pattern.strip().removeprefix('./')
    if pattern == file:
        return (2, len(file))
    if '*' in pattern:
        return (1, len(pattern.replace('*', ''))) if re.fullmatch('.*'.join(map(re.escape, re.split(r'\*+', pattern))), file) else None
    folder = pattern.rstrip('/')
    if folder in ('', '.'):
        return (1, 0)
    return (1, len(folder) + 1) if file.startswith(folder + '/') else None  # as exact as folder/*


def lines_of(rows):
    return sum(max(r['lines'], FILE_COUNTS_AS) for r in rows)


def words(one, key, label, problems, limit=ASK_LENGTH):
    text = one.get(key)
    if not isinstance(text, str) or not text.strip():
        problems.append(f'{label}: "{key}" is missing')
        return ''
    if len(text) > limit:
        problems.append(f'{label}: "{key}" has {len(text)} characters. Use at most {limit}')
    return ' '.join(text.split())


def asks_of(one, label, asked, problems):
    """The questions of a feature or view. The same question in two places is a general one, and reviewers have those already."""
    given = [' '.join(ask.split()) for ask in one.get('ask') or [] if isinstance(ask, str) and ask.strip()] if isinstance(one.get('ask'), list) else []
    if not ASKS[0] <= len(given) <= ASKS[1]:
        problems.append(f'{label}: "ask" needs {ASKS[0]} to {ASKS[1]} questions')
    for ask in given:
        if len(ask) > ASK_LENGTH:
            problems.append(f'{label}: a question has {len(ask)} characters. Use at most {ASK_LENGTH}')
        if ask.lower() in asked:
            problems.append(f'{label}: "{ask[:80]}" also stands at {asked[ask.lower()]}. Ask what fits only here')
        asked[ask.lower()] = label
    return given


def patterns_of(one, label, files, problems):
    given = [p for p in one.get('files') or [] if isinstance(p, str) and p.strip()] if isinstance(one.get('files'), list) else []
    if not given:
        problems.append(f'{label}: "files" is missing')
    lost = [p for p in given if not any(fits(p, file) for file in files)]
    if lost:
        problems.append(f"{label}: no file to review fits {', '.join(lost[:8])}")
    return given


def largest(rows, limit=12):
    ordered = sorted(rows, key=lambda r: (-r['lines'], r['file']))
    return ', '.join(f"{r['file']} ({r['lines']:,})" for r in ordered[:limit]) + (f' and {len(rows) - limit} more' if len(rows) > limit else '')


def check(raw, rows):
    """(map with the files of every feature and view, problems) from what the scout wrote. rows: the code to review, from survey.look."""
    if not isinstance(raw, dict):
        return None, ['The map must be one object with about, features and views']
    problems, asked, names, files = [], {}, set(), [r['file'] for r in rows]
    row_of = {r['file']: r for r in rows}
    result = {'about': words(raw, 'about', 'map', problems, 800), 'features': [], 'views': []}
    kinds = {}
    for kind, limit in (('features', MOST_FEATURES), ('views', MOST_VIEWS)):
        kinds[kind] = [one for one in raw.get(kind) or [] if isinstance(one, dict)] if isinstance(raw.get(kind), list) else []
        if not 1 <= len(kinds[kind]) <= limit:
            problems.append(f'"{kind}" needs 1 to {limit} entries')
    claims = {}
    for number, one in enumerate(kinds['features']):
        name = words(one, 'name', f'feature {number + 1}', problems, 80)
        label = f'feature "{name}"' if name else f'feature {number + 1}'
        if name.lower() in names:
            problems.append(f'{label}: this name is used twice')
        names.add(name.lower())
        if one.get('risk') not in RISKS:
            problems.append(f"{label}: \"risk\" must be {', '.join(RISKS)}")
        result['features'].append({'name': name, 'does': words(one, 'does', label, problems), 'loses': words(one, 'loses', label, problems),
                                   'risk': one.get('risk'), 'ask': asks_of(one, label, asked, problems), 'files': []})
        for pattern in patterns_of(one, label, files, problems):
            for file in files:
                if (fit := fits(pattern, file)) and fit > claims.get(file, ((0, 0), None))[0]:  # the more exact one wins, then the first one
                    claims[file] = (fit, number)
    for file in files:
        if file in claims:
            result['features'][claims[file][1]]['files'].append(file)
    for number, one in enumerate(kinds['views']):
        name = words(one, 'name', f'view {number + 1}', problems, 80)
        label = f'view "{name}"' if name else f'view {number + 1}'
        if name.lower() in names:
            problems.append(f'{label}: this name is used twice')
        names.add(name.lower())
        why, ask = words(one, 'why', label, problems), asks_of(one, label, asked, problems)
        # in the order in which the scout named them: that is the way through the code
        inside = list(dict.fromkeys(file for pattern in patterns_of(one, label, files, problems) for file in files if fits(pattern, file)))
        size = lines_of(row_of[file] for file in inside)
        if size > VIEW_LINES and len(inside) > 1:
            problems.append(f'{label}: its files have {size:,} lines, at most {VIEW_LINES:,} fit. Name only the files on its way: {largest([row_of[f] for f in inside], 6)}')
        result['views'].append({'name': name, 'why': why, 'ask': ask, 'files': inside})
    empty = [one['name'] for one in result['features'] if not one['files'] and one['name']]
    if empty:
        problems.append(f"No file is left for {', '.join(empty[:6])}, because other features name the same files more exactly")
    rest = [row_of[file] for file in files if file not in claims]
    if lines_of(rest) > LEFT_OVER * lines_of(rows):
        problems.append(f'{len(rest)} files with {lines_of(rest):,} lines belong to no feature. Add them where they belong, or as a feature of their own: {largest(rest)}')
    return result, problems


def within(plan, files):
    """The same map for fewer files, for example only the riskiest ones."""
    files = set(files)
    keep = lambda rows: [{**one, 'files': inside} for one in rows if (inside := [file for file in one['files'] if file in files])]
    return {**plan, 'features': keep(plan['features']), 'views': keep(plan['views'])}


def covers(plan, rows, snapshot=None):
    """Does this map say something about nearly all of this code? A map of an earlier review may be about other files."""
    if snapshot is not None:
        if plan.get('target') != snapshot['target']:
            return False
        hashes = plan.get('hashes', {})
        current = {e['file']: e['sha256'] for e in snapshot['entries']}
        if any(r['file'] not in hashes or hashes[r['file']] != current.get(r['file']) for r in rows):
            return False
    known = {file for one in plan['features'] for file in one['files']}
    return lines_of(r for r in rows if r['file'] not in known) <= 2 * LEFT_OVER * lines_of(rows)


def home_of(plan):
    """{file: its feature}"""
    return {file: one for one in (plan or {}).get('features', ()) for file in one['files']}


def load(path):
    """An accepted map, or a clear message."""
    try:
        plan = load_json(path)
    except (OSError, ValueError):
        plan = None
    if not isinstance(plan, dict) or not all(isinstance(plan.get(kind), list) for kind in ('features', 'views')):
        raise UsageError('There is no finished map in this folder. Pass the folder that lead.py look named')
    return plan


def worth_a_scout(size):
    """Below this one reviewer reads everything anyway, so there is nothing to share out."""
    return size >= LEAST
