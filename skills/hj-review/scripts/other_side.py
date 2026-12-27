"""Bring the other side of a suspicion: who calls the function, and where the rare names on those lines are defined, written, read or tested.

2026-12-23 (v10): a bug usually needs two places. Reviewers opened the second one with 10 to 20 separate commands, or not at all.
  - Only for lines a reviewer has a question about. A study that added callers to every prompt saw three of four models find less (arXiv 2610.28802).
  - Names are compared as words, in any language. Rare names say most: a key, a state or a function that 3 other lines mention. A name on 40 lines says nothing.
  - It cannot see calls through a string, a selector or reflection. The reviewer can still search.
"""
from collections import Counter
import contextlib
from pathlib import Path
import re
from _review_common import UsageError, digest, is_secret_file, safe_source
from find_lines import plain
from ranges import runs

NAME = re.compile(r'\b[A-Za-z_]\w{3,}', re.A)
WORD = re.compile(rb'\b[A-Za-z_]\w{3,}')
COMMON = frozenset('''
abstract alignas assert associatedtype async await base bool boolean break byte case catch char class clone companion const constexpr continue default defer deinit delegate
delete double dynamic elif else elseif enum error except explicit export extends extension extern fallthrough false fileprivate final finally float foreach friend from func
function global goto guard impl implements import include indirect infix init inline inout instanceof interface internal into iterator lambda lateinit lazy long loop match
mutable mutating namespace native nonisolated noexcept none null nullptr object open operator optional override package pass precondition print private protected protocol
public raise range readonly register repeat required return rethrows satisfies sealed self short signed sizeof some static std strictfp string struct subscript super suspend
switch synchronized template then this throw throws trait transient true tuple type typealias typedef typename typeof union unless unowned unsafe unsigned until using value
varchar virtual void volatile weak when where while with yield
array count data date dict double element index int32 int64 item items key keys label length list main name next number object result size sorted text time title uint8 uint32 uint64
'''.split())
KEYWORD_DEFINITION = r'(?:\b(?:func|function|fun|def|fn|class|struct|enum|protocol|interface|trait|actor|object|type|typealias|module|namespace|const|let|var|val|static)\s+(?:\([^)\n]*\)\s*)?|#\s*define\s+)'
KEYWORD_FUNCTION = re.compile(r'^\s*(?:[\w@]+(?:\([^)\n]*\))?\s+)*?(?:func|function\*?|fun|def|fn)\s+(?:\([^)\n]*\)\s*|<[^>\n]*>\s*|[\w.]+\.)?([A-Za-z_]\w*)')
ARROW = re.compile(r'^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_]\w*)\s*(?::[^=\n]+)?=\s*(?:async\s*)?(?:\([^)\n]*\)?|\w+)\s*(?::[^=\n]+)?=>')
OBJC = re.compile(r'^[-+]\s*\([^)\n]*\)\s*(\w+)')
COMPUTED = re.compile(r'^\s*(?:[\w@()]+\s+)*var\s+(\w+)\s*:\s*[^={]+\{\s*$')  # a Swift property with a body
IMPORT = re.compile(r'^\s*(?:import|from|#\s*include|use|using|require|export\s+\{|\}\s*from)\b')
QUIET = re.compile(IMPORT.pattern + r'|^\s*(?://|/?\*|#\s|--\s|<!--)')  # an import or a remark uses nothing
# A type and a name before "(", without ";" and "=": C, C++, C#, Java. Generic arguments are taken out first.
TYPED = re.compile(r'^\s*(?!(?:return|else|if|for|while|switch|catch|throw|new|await|case|goto|do|try|guard|using|lock|yield|in|and|or|not|assert|raise|echo|print|delete|go|defer)\b)'
                   r'(?:[\w@~*](?:[\w\[\]*&?~.@]|::)*[\s*&]+)+?(?:\w+::)*~?([A-Za-z_]\w*)\s*\([^;=]*$')
METHOD = re.compile(r'^\s*(?:(?:async|static|get|set|public|private|protected|override)\s+)*[*#]?([A-Za-z_]\w*)\s*\([^()]*\)\s*(?::\s*[^={]+)?\{\s*$')
WEB, C_LIKE = re.compile(r'\.(?:[cm]?[jt]sx?|vue|svelte)$'), re.compile(r'\.(?:c|h|cc|cpp|cxx|hpp|m|mm)$')
CALL_WORDS = re.compile(r'\.(?:swift|kts?|py|rb|go|rs|sh|php)$')  # these languages have a word for functions, so "name(" alone is a call
NOT_FUNCTIONS = {'if', 'for', 'while', 'switch', 'catch', 'return', 'guard', 'init', 'constructor', 'main', 'else', 'do', 'try', 'function', 'func', 'body'}
TOO_COMMON = 40      # a name that stands in more places than this tells nothing
NAMES_PER_NOTE = 6
PLACES_PER_NAME = 5
BODY = 8             # lines shown from a definition
LONG_LINE = 220
NOTE_BYTES = 3_000   # so that eight notes fit into one output


class Project:
    """Masked text of the project files, read once. `files` are all searchable files, `scope` those that may be cited as evidence, `tests` those that only test the others."""

    def __init__(self, root, files, scope, tests=()):
        self.root, self.files, self.scope, self.tests, self.rows, self.sha = Path(root), list(files), scope, set(tests), {}, {}

    def lines(self, file):
        if file not in self.rows:
            data, self.rows[file] = safe_source(self.root, file)
            self.sha[file] = digest(data)
        return self.rows[file]

    def mentions(self, names):
        """{name: [(file, line)]}, nothing for a name that stands in the project more than TOO_COMMON times. One pass over the words of every file, because looking for
        hundreds of names one by one takes minutes in a large project, and only files that hold a rare name are masked. Tests are counted apart: until 2026-12-24 a function
        that was tested in 40 lines was too common to show even its only caller."""
        wanted, count, tested, holders = {name.encode(): name for name in names}, Counter(), Counter(), {}
        for file in self.files:
            words = []
            with contextlib.suppress(OSError, ValueError):
                words = [] if is_secret_file(file) else WORD.findall(plain(self.root, file))
            here = wanted.keys() & set(words)
            if here:
                (tested if file in self.tests else count).update(word for word in words if word in here)
            for word in here:
                holders.setdefault(word, []).append(file)
        found, rare = {name: [] for name in names}, {}
        for word, files in holders.items():
            for file in files:
                if (tested if file in self.tests else count)[word] <= TOO_COMMON:
                    rare.setdefault(file, set()).add(wanted[word])
        for file in filter(rare.__contains__, self.files):
            with contextlib.suppress(OSError, ValueError):
                for row in self.lines(file):
                    for name in rare[file].intersection(NAME.findall(row['text'])) if not row['withheld'] else ():
                        found[name].append((file, row['line']))
        return found


def indent(text):
    return len(text) - len(text.lstrip()) if text.strip() else None


def defined_name(text, file=''):
    """The function a line begins to define, or None. A call must not look like a definition: in Swift, Kotlin or Python "save(item)" is always a call."""
    match = KEYWORD_FUNCTION.match(text) or ARROW.match(text) or OBJC.match(text) or COMPUTED.match(text)
    if not match and not CALL_WORDS.search(file):
        plain = re.sub(r'<[^<>()]*>', '', re.sub(r'<[^<>()]*>', '', text))
        match = TYPED.match(plain)
        if not match and WEB.search(file):
            match = METHOD.match(plain)
        if not match and C_LIKE.search(file):  # the return type may stand on the line above
            match = re.match(r'([A-Za-z_]\w*)\s*\([^;"]*$', plain)
    return match[1] if match and match[1] not in NOT_FUNCTIONS else None


def enclosing(rows, line, file=''):
    """(name, line) of the function around a line, judged by indentation. (None, None) when there is none."""
    edge = next((indent(rows[n - 1]['text']) for n in range(line, max(0, line - 5), -1) if rows[n - 1]['text'].strip()), None)
    if edge is None:
        return None, None
    for number in range(line, max(0, line - 600), -1):
        text = rows[number - 1]['text']
        depth = indent(text)
        if depth is None or (number != line and depth >= edge and not (depth == edge == 0)):
            continue
        name = defined_name(text, file)
        if name:
            return name, number
        edge = min(edge, depth + (text.strip()[0] in '{)'))  # the head of the function has the same depth as a brace or ")" on its own line
        if not edge and text.startswith('}'):
            break
    return None, None


def is_definition(name, text, file=''):
    return bool(re.search(KEYWORD_DEFINITION + re.escape(name) + r'(?!\w)', text)) or defined_name(text, file) == name


def names_of(project, files):
    """Every name in these files that may be worth a search."""
    return {name for file in files for row in project.lines(file) if not row['withheld'] for name in NAME.findall(row['text']) if name.lower() not in COMMON}


def left_behind(project, gone):
    """{name: places}: other code still uses it, and nobody defines it any more. gone: {name: the file that a change took it from}"""
    text_at, found, left = lambda place: project.lines(place[0])[place[1] - 1]['text'], project.mentions(gone), {}
    for name in sorted(gone):
        places = [place for place in found[name] if not QUIET.match(text_at(place))]
        if places and not any(place[0] == gone[name] or is_definition(name, text_at(place), place[0]) for place in places):
            left[name] = places
    return left


def names_on(rows, start, end):
    """Names worth looking up around the lines, long ones first."""
    text = '\n'.join(row['text'] for row in rows[max(0, start - 2):end + 1] if not row['withheld'])
    names = {name for name in NAME.findall(re.sub(r'\[REDACTED:[a-z-]+\]', '', text)) if name.lower() not in COMMON}
    return sorted(names, key=lambda n: (-len(n), n))[:24]


def look_up(project, notes, known=None):
    """Everything the notes need. notes: [(file, start, end)], known: what mentions() found before. The project is only searched for names that are not in it."""
    plans, wanted, known = [], set(), known or {}
    for file, start, end in notes:
        try:
            rows = project.lines(file)
        except (OSError, ValueError):  # gone or changed since: the note stays, only without its other side
            rows = []
        end = min(end, len(rows))
        inside, since = enclosing(rows, start, file) if start <= len(rows) else (None, None)
        names = names_on(rows, start, end)
        plans.append({'file': file, 'start': start, 'end': end, 'inside': inside, 'since': since, 'names': names})
        wanted.update(names, [inside] if inside else [])
    missing = wanted - known.keys()
    return plans, known | (project.mentions(missing) if missing else {})


class Excerpts:
    """One output only. Show matches once even after a page read. Collapse only known context."""

    def __init__(self, read, files):
        self.read = read
        self.printed = set()
        self.labels = set()
        self.basenames = Counter(f.rsplit('/', 1)[-1] for f in files)
        self.outside_explained = False

    def label(self, file, outside):
        """Full path on first use in this response. A repeated basename must resolve unambiguously."""
        name = file.rsplit('/', 1)[-1]
        label = name if file in self.labels and self.basenames[name] == 1 else file
        self.labels.add(file)
        if outside:
            label += ' (outside)' if self.outside_explained else ' (outside this review: fine for settled_at, not for at)'
            self.outside_explained = True
        return label

    def split(self, file, match, numbers):
        spans = self.read.get(file, ())
        visible, seen = [], []
        for n in numbers:
            if (file, n) in self.printed or (n != match and any(a <= n <= b for a, b in spans)):
                seen.append(n)
            else:
                visible.append(n)
        return visible, seen

    def outside(self, project):
        """Printed outside lines can disprove a note, never increase review coverage."""
        files = {}
        for file, n in sorted(self.printed):
            if file not in project.scope:
                files.setdefault(file, []).append(n)
        for file, numbers in files.items():
            yield file, project.sha[file], len(project.rows[file]), runs(numbers), True


def show(project, plan, found, excerpts=None):
    """(text, receipts) for one note. Shown lines are masked, and complete ones may be cited.
    Every place gets one line first, and only then definitions and callers get the lines around them, as far as NOTE_BYTES goes: before 2026-12-24 one long definition
    could use up the room, and the line that contradicts the note was never shown."""
    excerpts = excerpts or Excerpts({}, project.files)
    near = lambda f, n: f == plan['file'] and plan['start'] - 3 <= n <= plan['end'] + 3
    elsewhere = {}
    for name in dict.fromkeys(([plan['inside']] if plan['inside'] else []) + plan['names']):
        places = [(f, n) for f, n in found.get(name, []) if not near(f, n)]
        if places:
            elsewhere[name] = places
    order = sorted(elsewhere, key=lambda n: (n != plan['inside'], len(elsewhere[n]), n))[:NAMES_PER_NOTE]
    text_at = lambda place: project.lines(place[0])[place[1] - 1]['text']
    shown, size, blocks = set(), 0, {name: [] for name in order}

    def lines_of(file, start, end):
        rows = project.lines(file)
        return [n for n in range(max(1, start), min(end, len(rows)) + 1) if not rows[n - 1]['withheld'] and (file, n) not in shown]

    def room_for(file, numbers, extra):
        nonlocal size
        cost = extra + sum(min(LONG_LINE, len(text_at((file, n)).encode())) + 12 for n in numbers)
        if not numbers or size + cost > NOTE_BYTES and size:
            return False
        size += cost
        shown.update((file, n) for n in numbers)
        return True

    for rank in range(PLACES_PER_NAME):
        for name in order:
            key = lambda place: (not is_definition(name, text_at(place), place[0]), bool(IMPORT.match(text_at(place))), place[0] in project.tests, place[0] == plan['file'], place)
            for file, number in sorted(elsewhere[name], key=key)[rank:rank + 1]:
                if room_for(file, lines_of(file, number, number), len(file.encode()) + 6):
                    blocks[name].append([file, number, is_definition(name, text_at((file, number)), file), [number]])
    for name in order:
        for block in blocks[name]:
            file, number, defines, numbers = block
            more = lines_of(file, number, number + BODY - 1) if defines and name != plan['inside'] else lines_of(file, number - 2, number + 2) if name == plan['inside'] else []
            if room_for(file, more, 0):
                block[3] = sorted(numbers + more)
    out, receipts = [f"  inside {plan['inside']}, from line {plan['since']}"] if plan['inside'] else [], []
    for name in order:
        left = len(elsewhere[name]) - len(blocks[name])
        out.append(f"  {name}" + (f" (+{left} more)" if left else ''))
        above = None
        for file, match, defines, numbers in blocks[name]:
            if file in project.scope and project.sha[file] != project.scope[file]['sha256']:
                raise UsageError(f'{file} changed after the start. Tell the lead: the review has to start again')
            visible, seen = excerpts.split(file, match, numbers)
            if (file, defines) != above:
                label = excerpts.label(file, file not in project.scope)
                out.append(f'    {label}' + (' defines it' if defines else ''))
            if seen:
                spans = ','.join(str(a) if a == b else f'{a}-{b}' for a, b in runs(seen))
                out.append(f'[seen] {spans}')
            whole = [n for n in visible if len(text_at((file, n))) <= LONG_LINE]  # a cut line may not be cited
            out.extend(f"{n}\t{text_at((file, n))[:LONG_LINE]}{'' if n in whole else ' …'}" for n in visible)
            excerpts.printed.update((file, n) for n in whole)
            receipts += [(file, a, b) for a, b in runs(whole)] if file in project.scope else []
            above = (file, defines)
    if not order:
        out.append('  no other line in the project shares a rare name with these lines')
    return '\n'.join(out), receipts
