"""First look at a project before anyone reviews it: structure, size, risk, connections, history. Without source text, and nothing is written.

2026-12-23 (v10) maintainer decision: look over the whole project first and decide the headcount from what it shows. Before, only lines per folder were
  counted, so every line got the same attention and 10,000,000 lines asked for 3,473 reviewers.
What it looks at, for every file:
  - kind: code, test, generated, vendored, copy (same content as an earlier file). Only code gets the full attention.
  - signals: words that show money, sign-in, stored data, parallel work, outside input, unsafe memory, error handling. A word is a hint, never a finding.
  - used_by: how many other files mention a type or function that only this file defines.
  - history: commits of the last year that touched it, how many of them were small (up to SMALL_COMMIT files) and how many of the small ones say fix.
Everything is counted from words. It cannot see dynamic calls or tell a comment from code; the lead checks the map against the real entry points.

2026-12-23 how the score was chosen (tools/risk_check.py): in 9 public projects (C, Go, Kotlin, Python, Rust, Swift, TypeScript, 1.5M lines) files were ranked with what was
  known on 2025-12-20, then compared with the files that bug fixes touched in the year after. Share of those places inside the first 20% of the lines:
  chance 20%, risk words 19%, number of users 22%, many commits 31%, small commits for its length 34%. A fit of 15 weights was one point better and gave every risk word 0.
  So the history decides. Risk words say how bad a bug would be there, not where it is: they add up to half.
"""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations
import math
import os
import re

from _review_common import BEHAVIOR_CONFIG, PAPERS, git, is_data

# (name, weight, pattern for one whole word, lower case). Words are looked up once and remembered, so size hardly matters.
SIGNALS = [
    ('money', 3.0, r'.*(?:purchas|payment|checkout|invoice|refund|subscription|entitlement|billing|storekit|stripe|paywall).*'),
    ('identity', 3.0, r'.*(?:authenticat|authoriz|password|passwd|credential|oauth|keychain|access_?token|permission|is_?admin).*|jwt|_?log_?in(?!fo|it|dex|put|st|t|valid|c)\w*|sign_?in(?!fo|g|put|t)\w*'),
    ('stored-data', 2.0, r'.*(?:migrat|persist|userdefaults|coredata|swiftdata|sqlite|filemanager|removeitem|transaction|atomically).*|unlink|save|commit|insert|truncate'),
    ('parallel', 2.0, r'async|await|actor|chan|synchronized|.*(?:mutex|nslock|semaphore|dispatchqueue|thread|atomic(?!ally)|goroutine|completablefuture|coroutine).*'),
    ('outside-input', 1.5, r'.*(?:urlsession|httpclient|websocket|decod|deserializ|unmarshal|from_?json|subprocess|processbuilder).*|fetch|request|eval|exec'),
    ('unsafe', 2.0, r'unsafe\w*|with_?unsafe\w*|reinterpret_cast|memcpy|strcpy|malloc|free|unmanaged'),
    ('failure', 1.0, r'catch|except|retry\w*|rollback\w*|timeout\w*|recover\w*|fallback\w*'),
]
PATTERNS = [(name, re.compile(pattern, re.I)) for name, _, pattern in SIGNALS]
WEIGHTS = {name: weight for name, weight, _ in SIGNALS}
KNOWN = {}  # word -> signal names, per process
DEFINES = re.compile(rb'(?m)^[ \t]*(?:@\w+(?:\([^)\n]*\))?[ \t]+)*(?:(?:export|default|public|open|internal|private|fileprivate|protected|static|final|abstract|sealed|data|async|pub(?:\([^)]*\))?|'
                     rb'nonisolated|inline|virtual|extern|unsafe)[ \t]+)*(?:class|struct|enum|protocol|interface|trait|actor|object|func|function|fun|def|fn|type|typealias|module|namespace|kernel|vertex|fragment)'
                     rb'[ \t]+(?:\([^)\n]*\)[ \t]*)?([A-Za-z_]\w{4,})')
WORDS = re.compile(rb'[A-Za-z_]\w{2,}')
STEM = re.compile(r'[A-Za-z_]\w{4,}', re.A)
PLAIN_STEMS = {'index', 'utils', 'types', 'common', 'config', 'helper', 'helpers', 'constants', 'model', 'models', 'views', 'setup', 'server', 'client', 'style', 'styles', 'error',
               'errors', 'state', 'store', 'events', 'cache', 'table', 'button', 'layout', 'routes', 'router', 'module', 'package', 'shared', 'support', '__init__', '__main__'}
TEST = re.compile(r'(?:^|/)(?:[Tt]ests?|[Ss]pecs?|__tests__|[Tt]esting|[Ff]ixtures?|[Mm]ocks?|e2e|[Tt]est[-_]?(?:[Dd]ata|[Ff]ixtures?)|__snapshots__|[Gg]oldens?)/|Tests?/|(?:^|/)test_[^/]*$|(?:^|[/_.-])(?:tests?|specs?)\.\w+$|[a-z0-9](?:Tests?|Specs?)\.\w+$')
VENDORED = re.compile(r'(?:^|/)(?:third[-_]?party|vendor(?:ed)?|external|externals|pods|carthage|deps|submodules)(?:/|$)', re.I)
GENERATED_NAME = re.compile(r'\.(?:pb|g|gen|generated|freezed|designer)\.\w+$|(?:^|/)(?:generated|gen)/|_generated\.|_pb2(?:_grpc)?\.py$|\.min\.(?:js|css)$|(?:^|/)(?:package-lock\.json|yarn\.lock|pnpm-lock\.yaml)$'
                            r'|\.(?:pbxproj|xcworkspacedata|vcx?proj|sln)$|\.xcassets/.*\.json$', re.I)  # 2026-12-24: files an IDE writes. In one of 9 public projects they were 14% of all lines
# Counts only in the comment a file starts with. A generator prints such a line and is code itself: in 5 of 9 public projects a looser rule skipped real code (2026-12-23)
GENERATED_SAYS = re.compile(rb'(?im)@generated\b|^\W*(?:code |auto(?:matically)?[- ]?)?generated (?:by|using|with|from)\b|\bfile (?:is|was|has been) (?:auto(?:matically)?[- ]?)?generated')
GENERATED_WORD, HANDS_OFF = re.compile(rb'(?i)generated'), re.compile(rb"(?i)(?:do not|don't) (?:edit|modify|change|touch)")
COMMENTS = ((b'/*', b'*/'), (b'<!--', b'-->'), (b'"""', b'"""'), (b"'''", b"'''"))
ENTRY = re.compile(rb'(?m)^\s*@main\b|if __name__ == .__main__.|\bfunc main\(|\bfn main\(|\bint main\(|public static void main|UIApplicationDelegate\b|\bcreateRoot\(|app\.listen\(')
DEVELOPER = re.compile(r'(?:^|/)(?:scripts?|tools?|examples?|samples?|bench(?:marks?)?|docs?)/')
MANIFESTS = re.compile(r'(?:^|/)(?:readme(?:\.\w+)?|package\.json|cargo\.toml|go\.mod|pyproject\.toml|setup\.py|pom\.xml|build\.gradle(?:\.kts)?|project\.yml|package\.swift|podfile|dockerfile|docker-compose\.ya?ml|makefile|cmakelists\.txt)$', re.I)
FIX = re.compile(r'\b(?:fix|bug|hotfix|regression|revert|crash)|버그|수정|고침|오류|修正|修复|修復|不具合', re.I)
# Not read line by line unless a reviewer needs them. The report names how many (init_review --read-all turns this off)
SET_ASIDE = ('test', 'generated', 'vendored', 'copy', 'text', 'data')
MAX_SCAN_BYTES = 4 * 1024 * 1024
# 2026-12-23: --no-renames because following renames reads file contents. In a partial clone that failed without a word and every file had 0 commits
HISTORY = ('--max-count=20000', '--no-merges', '--no-renames', '--name-only', '--relative', '--format=%x01%s', '-z')
SMALL_COMMIT = 10    # a commit that touches more files says little about each of them
SHORT = 50           # a shorter file still costs a header and a thought
SEVERE = {'money': 3, 'identity': 3, 'stored-data': 2, 'unsafe': 2}
AREAS = 40  # rows the lead can still take in at once


BUILD_TEXT = re.compile(r'(?:^|/)(?:cmakelists|constraints|[\w-]*requirements[\w-]*)\.txt$', re.I)  # settings, although they end in .txt
PROSE = re.compile(r'\.(?:md|markdown|rst|txt|adoc|strings|stringsdict|xcstrings|po|pot|arb|srt)$|(?:^|/)values[^/]*/strings\.xml$|(?:^|/)' + PAPERS + r'$|(?:^|/)\.(?:\w+ignore|gitattributes|editorconfig|gitkeep|mailmap)$', re.I)
# 2026-12-24: texts and pictures that end like settings. A translation of an app, the page with the licenses, a drawing of Android
TRANSLATED = re.compile(r'(?:^|/)_?(?:lang|langs|languages?|locales?|i18n|l10n|translations?)/(?:.*/)?[^/]+\.(?:json|ya?ml|properties|toml|ftl|php|xml)$', re.I)
LICENSES = re.compile(r'(?:^|/)(?:[\w-]*licen[cs]es?|gpl|copying|acknowledge?ments?)\.(?:html?|json|plist|xml)$', re.I)
DRAWING = re.compile(r'(?:^|/)res/(?:drawable|mipmap|color|font)[\w-]*/[^/]+\.xml$')
DATA_SET = 20        # so many JSON files in one folder are data (block lists, command tables), not settings
CONFIG = re.compile(r'\.(?:ya?ml|toml|json|jsonc|xml|plist|ini|cfg|conf|properties|gradle|entitlements|lock|csv|tsv|html|css|scss)$', re.I)


def opening_comment(head):
    lines, end = [], None
    for line in head[:3000].removeprefix(b'\xef\xbb\xbf').split(b'\n'):
        word = line.strip()
        if end is None:
            opened = next(((a, z) for a, z in COMMENTS if word.startswith(a)), None)
            if opened and opened[1] not in word[len(opened[0]):]:
                end = opened[1]
            elif not opened and word and not word.startswith((b'//', b'#', b'--', b';', b'%')):
                break
        elif end in word:
            end = None
        lines.append(word)
    return b'\n'.join(lines)


def generated(head):
    said = opening_comment(head)
    return bool(GENERATED_SAYS.search(said) or (GENERATED_WORD.search(said) and HANDS_OFF.search(said)))


def kind_of(file, head):
    if BUILD_TEXT.search(file):
        return 'config'
    if PROSE.search(file) or LICENSES.search(file) or (TRANSLATED.search(file) and not BEHAVIOR_CONFIG.search(file)):
        return 'text'
    if DRAWING.search(file):
        return 'data'
    if GENERATED_NAME.search(file) or generated(head):
        return 'generated'
    if VENDORED.search(file):
        return 'vendored'
    return 'test' if TEST.search(file) else 'config' if CONFIG.search(file) else 'code'


def read(path):
    try:
        with open(path, 'rb') as stream:
            return stream.read(MAX_SCAN_BYTES)
    except OSError:
        return b''


def signals_in(data):
    found = Counter()
    for word, n in Counter(WORDS.findall(data)).items():
        names = KNOWN.get(word)
        if names is None:
            text = word.decode('ascii', 'replace')
            names = KNOWN[word] = tuple(name for name, pattern in PATTERNS if pattern.fullmatch(text))
        for name in names:
            found[name] += n
    return dict(found)


def first_pass(job):
    root, files = job
    rows = []
    for file in files:
        data = read(os.path.join(root, file))
        kind = kind_of(file, data)
        rows.append((file, kind, signals_in(data) if kind in ('code', 'test', 'config') else {}, kind == 'code' and bool(ENTRY.search(data)),
                     set(DEFINES.findall(data)) if kind == 'code' else set()))
    return rows


def stem_of(file):
    """The module name, which others may import without naming anything inside. b'' for names that say nothing."""
    stem = file.rsplit('/', 1)[-1].split('.', 1)[0]
    return stem.encode() if STEM.fullmatch(stem) and stem.lower() not in PLAIN_STEMS else b''


OWNERS = {}


def share(owners):
    global OWNERS
    OWNERS = owners


def second_pass(job):
    """Per file: how many names of which other file it uses."""
    root, files = job
    found = [(file, Counter(OWNERS[w] for w in set(WORDS.findall(read(os.path.join(root, file)))) if w in OWNERS)) for file in files]
    return [(file, {other: names[other] for other in sorted(names) if other != file}) for file, names in found]


def spread(job, root, files, bytes_total, initializer=None, initargs=()):
    """Use several processes for a large project. A sandbox without them still works, only slower."""
    size = max(1, min(400, math.ceil(len(files) / 32)))
    jobs = [(root, files[i:i + size]) for i in range(0, len(files), size)]
    if bytes_total > 20_000_000 and len(jobs) > 1:
        try:
            with ProcessPoolExecutor(min(8, os.cpu_count() or 1), initializer=initializer, initargs=initargs) as pool:
                return [row for rows in pool.map(job, jobs) for row in rows]
        except (OSError, PermissionError, RuntimeError, ImportError):
            pass
    if initializer:
        initializer(*initargs)
    return [row for one in jobs for row in job(one)]


YEAR = 365 * 24 * 3600


def history(root, at='HEAD', since=None):
    """Commits, small commits, those of them that say fix, and the files that small commits changed together with it, per file over the year before the last commit, so that the
    same code always gets the same order. None without Git."""
    if since is None:
        last = git(root, 'log', '-1', '--format=%ct', at)
        if not last:
            return None
        since = f'@{int(last) - YEAR}'
    out = git(root, 'log', at, f'--since={since}', *HISTORY)
    if not out:
        return None
    commits, small, fixes, together = Counter(), Counter(), Counter(), {}
    for block in out.split('\x01')[1:]:
        subject, _, names = block.partition('\0')
        files = [name.strip('\n') for name in names.split('\0') if name.strip('\n')]
        if len(files) > 200:  # a mass rename or an import says nothing about a single file
            continue
        commits.update(files)
        if len(files) <= SMALL_COMMIT:
            small.update(files)
            if FIX.search(subject):
                fixes.update(files)
            for one, other in permutations(files, 2):
                near = together.setdefault(one, {})
                near[other] = near.get(other, 0) + 1 / (len(files) - 1)
    return commits, small, fixes, together


def risk(lines, signals, used_by, small):
    """Expected trouble per line read. Small commits in the last year for the length of the file, up to half more where a bug would be severe.
    The last term only orders files without history. It is no better than chance (see above)."""
    severe = min(1, sum(weight * math.log2(1 + signals.get(name, 0)) for name, weight in SEVERE.items()) / 20)
    return round(100 * (math.log2(1 + small) * (1 + severe / 2) + 0.05 * (math.log2(1 + used_by) + 2 * severe)) / math.sqrt(max(lines, SHORT)), 1)


def look(root, entries, past=None):
    """One row per file with kind, signals, used_by, commits, fixes and score. Sorted by path. past: history() of another moment (tools/risk_check.py)."""
    root = str(root)
    lines = {e['file']: e['lines'] for e in entries}
    same, copies = {}, {}
    for entry in entries:
        same.setdefault(entry['sha256'], []).append(entry['file'])
    for names in same.values():
        if len(names) > 1 and lines[names[0]] >= 20:
            # one of them is read: product code before a test or a vendored copy, otherwise nobody would read the product code
            original = min(names, key=lambda name: (kind_of(name, b'') not in ('code', 'config'), name))
            copies.update({name: original for name in names if name != original})
    folder = lambda file: file.lower().endswith('.json') and not BEHAVIOR_CONFIG.search(file) and os.path.dirname(file)
    sets = Counter(folder(file) for file in lines)
    data_files = {e['file'] for e in entries if is_data(e) or (folder(e['file']) and sets[folder(e['file'])] >= DATA_SET)}
    files = [f for f in lines if f not in copies and f not in data_files]
    volume = sum(lines.values()) * 40
    first = spread(first_pass, root, files, volume)
    count = Counter(name for _, _, _, _, names in first for name in names)
    owners = {name: file for file, _, _, _, names in first for name in names if count[name] == 1}
    stems = Counter(stem_of(file) for file, kind, *_ in first if kind == 'code')
    owners.update({stem: file for file, kind, *_ in first if kind == 'code' and (stem := stem_of(file)) and stems[stem] == 1 and stem not in count})
    code = [file for file, kind, *_ in first if kind in ('code', 'test')]
    uses = dict(spread(second_pass, root, code, volume, share, (owners,)))
    kinds = {file: kind for file, kind, *_ in first}
    used_by = Counter(target for file, targets in uses.items() if kinds[file] == 'code' for target in targets)
    tested = {target for file, targets in uses.items() if kinds[file] == 'test' for target in targets}
    commits, small, fixes, together = past or history(root) or ({}, {}, {}, {})
    rows = {}
    for file, kind, signals, entry, _ in first:
        score = risk(lines[file], signals, used_by[file], small.get(file, 0)) * (1 if kind == 'code' else 0.4) if kind in ('code', 'config') else 0.0
        rows[file] = {'file': file, 'lines': lines[file], 'kind': kind, 'signals': signals, 'used_by': used_by[file], 'tested': file in tested,
                      'commits': commits.get(file, 0), 'small': small.get(file, 0), 'fixes': fixes.get(file, 0), 'entry': entry, 'score': round(score, 1), 'uses': uses.get(file, {}),
                      'together': together.get(file, {})}
    for file, original in copies.items():
        rows[file] = {'file': file, 'lines': lines[file], 'kind': 'copy', 'copy_of': original, 'signals': {}, 'used_by': 0, 'tested': False,
                      'commits': 0, 'small': 0, 'fixes': 0, 'entry': False, 'score': 0.0, 'uses': {}, 'together': {}}
    for file in data_files:
        rows[file] = {'file': file, 'lines': lines[file], 'kind': 'data', 'signals': {}, 'used_by': 0, 'tested': False,
                      'commits': 0, 'small': 0, 'fixes': 0, 'entry': False, 'score': 0.0, 'uses': {}, 'together': {}}
    return [rows[f] for f in sorted(rows)]


def area_of(files, limit=AREAS):
    """Folder per file, as deep as needed so that no area holds more than its share, and at most about `limit` areas."""
    total = sum(files.values()) or 1
    result = {}

    def descend(names, depth):
        folders = {}
        for name in names:
            parts = name.split('/')[:-1]
            folders.setdefault('/'.join(parts[:depth]) or '.', []).append(name)
        for folder, inside in folders.items():
            deeper = {'/'.join(n.split('/')[:-1][:depth + 1]) for n in inside}
            if sum(files[n] for n in inside) > total / limit * 2 and len(deeper) > 1:
                descend(inside, depth + 1)
            else:
                result.update(dict.fromkeys(inside, folder))
    descend(list(files), 1)
    return result


def words(signals, top=4):
    return ' '.join(f'{name} {n}' for name, n in sorted(signals.items(), key=lambda x: -WEIGHTS[x[0]] * math.log2(1 + x[1]))[:top])


def developer_folders(code):
    """(folders, their rows) that are probably tools of the developers and not part of the product, when they hold 10 to 50% of the code. More than half means that they are the
    product. In 7 of 9 public projects bug fixes went to such folders less often than to the rest, 0 to 0.7 times for the same number of lines (2026-12-23)."""
    found = {}
    for row in code:
        match = DEVELOPER.search(row['file'])
        if match:
            found.setdefault(row['file'][:match.end() - 1], []).append(row)
    size, total = {name: sum(r['lines'] for r in rows) for name, rows in found.items()}, sum(r['lines'] for r in code)
    if not total or not 0.1 <= sum(size.values()) / total <= 0.5:
        return [], []
    names = [name for name in sorted(found, key=lambda n: (-size[n], n)) if size[name] >= total * 0.01][:8]
    return names, [row for name in names for row in found[name]]


def where(rows, limit=3):
    """The folders with most of these lines, so that a wrong guess about their kind can be seen."""
    lines = Counter()
    for row in rows:
        lines['/'.join(row['file'].split('/')[:-1][:3]) or row['file']] += row['lines']
    return ', '.join(name for name, _ in lines.most_common(limit)) + (f' +{len(lines) - limit}' if len(lines) > limit else '')


def describe(rows):
    """The map for the lead: about 100 short lines, whatever the size of the project. Names and counts only, no source text."""
    kinds = {}
    for row in rows:
        kinds.setdefault(row['kind'], []).append(row)
    sizes = sorted(((kind, sum(r['lines'] for r in found), found) for kind, found in kinds.items()), key=lambda x: -x[1])
    code = [r for r in rows if r['kind'] == 'code']
    place = area_of({r['file']: r['lines'] for r in code})
    areas, links = {}, Counter()
    for row in code:
        area = areas.setdefault(place[row['file']], {'files': 0, 'lines': 0, 'score': 0.0, 'signals': Counter(), 'fixes': 0, 'untested': 0})
        area['files'] += 1
        area['lines'] += row['lines']
        area['score'] = max(area['score'], row['score'])
        area['signals'].update(row['signals'])
        area['fixes'] += row['fixes']
        area['untested'] += 0 if row['tested'] else row['lines']
        for other in row['uses']:
            if place.get(other, place[row['file']]) != place[row['file']]:
                links[(place[row['file']], place[other])] += 1
    ranked = sorted(areas.items(), key=lambda x: (-x[1]['score'], x[0]))
    return {
        'kinds': {kind: f'{len(found)} files, {lines:,} lines' + (f': {where(found)}' if kind in SET_ASIDE else '') for kind, lines, found in sizes},
        'read_first': sorted((r['file'] for r in rows if MANIFESTS.search(r['file']) and r['kind'] in ('text', 'config', 'code')), key=lambda f: (f.count('/'), f))[:12],
        'entry_points': [r['file'] for r in sorted(code, key=lambda r: (bool(DEVELOPER.search(r['file'])), r['file'].count('/'), -r['score'])) if r['entry']][:12],
        'areas': [f"{name} · {a['files']} files {a['lines']} lines · top score {a['score']:.0f} · {words(a['signals']) or 'no signals'}"
                  + (f" · fixes {a['fixes']}" if a['fixes'] else '') + (f" · untested {100 * a['untested'] // max(1, a['lines'])}%" if a['untested'] else '')
                  for name, a in ranked[:AREAS]] + ([f'and {len(ranked) - AREAS} more areas'] if len(ranked) > AREAS else []),
        'hot_files': [f"{r['file']} · {r['lines']} lines · score {r['score']:.0f}" + (f" · {words(r['signals'], 3)}" if r['signals'] else '')
                      + (f" · used by {r['used_by']}" if r['used_by'] else '') + (f" · {r['small']} small commits this year, {r['fixes']} say fix" if r['commits'] else '')
                      + ('' if r['tested'] else ' · no test names it')
                      for r in sorted(code, key=lambda r: (-r['score'], r['file']))[:25]],
        'links': [f'{a} → {b} ({n})' for (a, b), n in links.most_common(12)],
        'note': 'Counted, not understood. ' + ('The score is small commits of the last year for the length of the file, up to half more where a mistake would be severe'
                                                if any(r['commits'] for r in code) else 'No Git history of these files can be read here, so their order is only a guess: ask the user which parts matter most'),
    }

