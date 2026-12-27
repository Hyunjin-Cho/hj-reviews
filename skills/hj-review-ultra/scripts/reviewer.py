#!/usr/bin/env python3
"""The desk of one reviewer. The same line again and again: it hands out the next page, then the other side of every note, then the form, and checks the result.

2026-12-23 (v10) why a desk instead of a procedure to remember. In a test three reviewers wrote 83,000 characters of read commands and 103,000 of result
  forms, and needed 95 turns for it. So the tool keeps the state and the forms:
  1. pages     The share is cut into pages of about PAGE_BYTES once. Every call claims the next page, so several calls in one message get different pages.
               With a map of the scout every page ends with the questions about the features on it, and the result has to answer each question with a line.
  2. notes     The reviewer writes suspicions down page by page (notes-<worker>-NN.txt), not from memory at the end.
  3. look back Once, with the kinds of bugs that agents miss most, the pages without a note, and in the review of a change the names that other code still uses.
  4. check     For every note, other lines of the project that share its rare names (other_side.py), instead of 10 to 20 searches.
  5. result    A short form. Every note must end in a finding or be dropped with the line that settles it. In a published test more than half of what reviewers
               threw away was real (arXiv 2610.28802). With this rule none of 40 dropped notes drawn at random from a run of ours was (2026-12-24).
2026-12-24 tried and taken out again, with 17 to 30 planted bugs: a page that lays the rare names of the share side by side (3 of 20 missed bugs came back for half as many
  tokens again), and names that the reviewer asks about while reading (four runs found 11 to 14 of 17, two runs without it 13 and 15). Seeing both places was not what was missing.
All state is in the .work folder, so a reviewer goes on after its context was summarized, and another agent can take over.
Reading receipts are written for every line shown. What was only searched has none.
"""
import argparse
from functools import cached_property
import json
import os
from pathlib import Path
import re
import sys
import time
from _review_common import SCHEMA, WORKER_SLUG, JsonArgumentParser, UsageError, digest, error_reason, is_secret_file, load_json, receipt_name, safe_source
from find_lines import search, whole_project
from evidence import PLACE
from other_side import COMMON, NAME, Excerpts, Project, is_definition, left_behind, look_up, names_of, show
from ranges import merged, runs
from steering import notice
from read_diff import changed_spots, old_blob, reader_range, rows_of
from record import complete, filled, receipts_by_file, result_errors
from quality import answer_errors, required, settlement_errors, thin, trace_errors
from review_state import context_ranges, discarded, record_context, record_read, save_atomic
from survey import PROSE, TEST
from texts import command, section

PAGE_BYTES = 22_500  # Claude Code shows 30,000 characters of a command, Codex about 10,000 tokens
LANGUAGE_NAMES = {'ko': 'Korean', 'en': 'English', 'ja': 'Japanese', 'zh-Hans': 'Simplified Chinese', 'zh-Hant': 'Traditional Chinese'}
# A bullet counts only with a space after it: paths may begin with ".github/", "(tabs)/", "[id]/", "+page" or "-parts/"
NOTE = re.compile(r'^\s*(?:(?:[-*•>+·–—]+|\d+[.)])\s+)*[`"\'*]*(?P<file>(?:[A-Za-z]:(?=[\\/]))?[^\s|:`"\'*][^|:]*?):(?P<start>\d+)(?:\s*[-–]\s*(?P<end>\d+))?(?P<more>[\d\s,–-]*(?=[`"*]*\s*\|))?[`"*]*\s*[|:·—–-]*\s*(?P<text>\S.*)$')
PATH_AND_LINE = re.compile(r'\S\.\w+:\d')
FIND_MAX, NOTES_AT_ONCE = 80, 24
FOLD_MIN = 6  # keep small snippets readable without another call
REMOVED_BYTES = 5_000  # of old code shown at one place of a change. More would not fit into a page, and --show old: opens it


class Desk:
    def __init__(self, work, worker, line=None):
        self.work, self.worker = Path(work).expanduser().resolve(strict=True), worker
        if not WORKER_SLUG.fullmatch(worker) or not self.work.name.endswith('.work'):
            raise UsageError('Pass the .work folder of this review and your own name, as in your brief')
        self.snapshot = load_json(self.work.with_name(self.work.name.removesuffix('.work') + '.manifest.json'))
        self.root = Path(self.snapshot['target']).resolve(strict=True)
        if self.work.is_relative_to(self.root):
            raise UsageError('The .work folder must be outside the review target')
        self.entries = {e['file']: e for e in self.snapshot['entries']}
        self.source = self.work / f'assign-{worker}.json'
        if not self.source.is_file():
            raise UsageError(f'No assignment {self.source.name} in this .work folder. The lead creates it')
        self.assignment = load_json(self.source)
        self.stamp = digest(self.source.read_bytes())
        self.line = line or command('reviewer.py', work, worker)
        self.change = self.snapshot.get('change') or {}
        self.pending = None  # claims owned by this step until the output and its receipts are delivered

    def path(self, name):
        return self.work / name

    # ---- pages
    @cached_property
    def pages(self):
        path = self.path(f'pages-{self.worker}.json')
        if path.is_file():
            table = load_json(path)
            if table.get('assignment') == self.stamp:
                return table
        table = {'assignment': self.stamp, **build_pages(self.root, self.assignment, self.changes)}
        save_atomic(path, table)
        return table

    @cached_property
    def claims(self):
        folder = self.path(f'taken-{self.worker}')
        folder.mkdir(exist_ok=True)
        return folder

    def claim(self, name):
        """True for exactly one caller, also when several calls run at the same time."""
        path = self.claims / f'{self.stamp[:8]}-{name}'
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            return False
        if self.pending is not None:
            self.pending.append(path)
        return True

    def notes_to(self, kind, number):
        """The file for the notes that belong to one output."""
        return self.path(f'notes-{self.worker}-{"" if kind == "page" else kind + "-"}{number:02d}.txt')

    def reopen(self):
        """For a new agent in the same place: every output whose notes were never written is open again. Returns the number of pages."""
        self.claim('reassigned')  # prior receipts still count for coverage, but the new reader lacks the old context
        lost = [(kind, n) for kind in ('page', 'look') for n in self.claimed(kind) if not self.notes_to(kind, n).is_file()]
        for kind, n in lost:
            (self.claims / f'{self.stamp[:8]}-{kind}-{n}').unlink(missing_ok=True)
        return sum(kind == 'page' for kind, _ in lost)

    def claimed(self, kind):
        return {int(p.name.rsplit('-', 1)[1]) for p in self.claims.glob(f'{self.stamp[:8]}-{kind}-*')}

    def old_rows(self, file):
        """The lines of a file before the change, masked. [] when it did not exist, None when it was no UTF-8 text."""
        before = old_blob(self.root, self.change['merge_base'], file)
        try:
            return before, rows_of(file, before) if before is not None else []
        except UsageError:
            return before, None

    def changes(self, file):
        """For a change review: (added line numbers, {line: old text that stood before it})."""
        if file not in (self.change.get('files') or {}):
            return set(), {}
        added, removed, (before, old) = set(), {}, self.old_rows(file)
        for a, b, c, d in changed_spots(self.root, self.change['merge_base'], file):
            added.update(range(c, c + d))
            if b:
                removed[c if d else c + 1] = self.removed_text(file, old, *reader_range(before, a, b))
        return added, removed

    def removed_text(self, file, old, first, count):
        if old is None:
            return [f'({count} removed lines: the old file was not UTF-8 text)']
        lines, size = [], 0
        for number, row in enumerate(old[first - 1:first - 1 + count], first):
            size += len(row['text'].encode()) + 3
            if size > REMOVED_BYTES and lines:
                return lines + [f'… {first + count - number} more removed lines: --show old:{file}:{number}-{first + count - 1}']
            lines.append(row['text'])
        return lines

    def page_text(self, page):
        out, receipts, cache, before = [], [], {}, None
        for file, start, end in page:
            if file not in cache:
                data, rows = safe_source(self.root, file)
                cache[file] = (digest(data), rows, *self.changes(file))
            sha, rows, added, removed = cache[file]
            if end > len(rows) or any(row['withheld'] for row in rows[start - 1:end]) or sha != self.entries[file]['sha256']:
                raise UsageError(f'{file} changed after the start. Tell the lead: the review has to start again')
            lines = []
            for n in range(start, end + 1):
                lines += [f'-\t{text}' for text in removed.get(n, [])]
                lines.append(f'{n}{"+" if n in added else ""}\t{rows[n - 1]["text"]}')
            if end == len(rows):
                lines += [f'-\t{text}' for text in removed.get(end + 1, [])]
            out.append(('⋯\n' if file == before else f'=== {file} · {len(rows)} lines' + (f', from {start}' if start > 1 else '')
                        + (' · + is new, - was removed' if added or removed else '') + '\n') + '\n'.join(lines))
            before = file
            receipts.append((file, start, end))
        return '\n'.join(out), receipts

    def put(self, text, receipts=(), worker='', context=()):
        """Print, then record what was shown. A receipt only exists for text that reached the reader. worker None is the lead of a parallel review."""
        print(notice(text) + text)
        sys.stdout.flush()
        if discarded(sys.stdout):
            return
        reader = self.worker if worker == '' else worker
        for file, start, end in receipts:
            record_read(self.work, reader, {'file': file, 'start': start, 'end': end, 'sha256': self.entries[file]['sha256'], 'bytes': 0, 'receipt': receipt_name(reader)})
        for entry in context:
            record_context(self.work, reader, *entry)
        if self.pending is not None:
            self.pending.clear()

    def printed(self, reader):
        return receipts_by_file([self.path(receipt_name(reader))], self.entries)

    def reassigned(self, reader):
        return reader == self.worker and (self.claims / f'{self.stamp[:8]}-reassigned').exists()

    def page(self, number):
        pages = self.pages['pages']
        text, receipts = self.page_text(pages[number - 1])
        ask = self.ask_here({file for file, _, _ in pages[number - 1]})
        self.put(f'{self.unread_notes()}{text}\n=== end of page {number} of {len(pages)}. ' + section('reviewer', 'notes', ask=ask, notes=self.notes_to('page', number)), receipts)

    # ---- the questions of the scout
    @cached_property
    def questions(self):
        """[{'q', 'part', 'ask'}] for all features of this reviewer, or for the view."""
        rows = [(part['name'], ask) for part in self.assignment.get('parts') or () for ask in part['ask']]
        return [{'q': number, 'part': part, 'ask': ask} for number, (part, ask) in enumerate(rows, 1)]

    def ask_here(self, files):
        """The questions about what is on a page. They stand at its end, because there they are read right before the notes are written."""
        parts = self.assignment.get('parts') or []
        here = {parts[item['part']]['name'] for item in self.assignment['files'] if item['file'] in files and 'part' in item}
        rows = [f"- q{one['q']} ({one['part']}): {one['ask']}" for one in self.questions if one['part'] in here]
        return section('reviewer', 'ask here', questions='\n'.join(rows)) + '\n' if rows else ''

    # ---- notes
    def unread_notes(self):
        """Once, with the next output after it was written: what the tool could not read. In a test one of 15 reviewers wrote every path with the name of the project folder
        in front and heard of it only after 86 pages: 144 notes were gone, and 52 came back from memory (2026-12-24)."""
        fresh = [line for line in self.notes()[1] if self.claim(f'unread_{digest(line.encode())[:16]}')]
        if not fresh:
            return ''
        return f"{len(fresh)} of your notes cannot be used, because path or line do not exist in this review. Write them again as path:line | text: {' / '.join(fresh[:12])}\n\n"

    def notes(self):
        """All notes with a fixed number, and the lines that could not be read. New notes get the next numbers."""
        path, lock = self.path(f'notes-{self.worker}.json'), self.path(f'.notes-{self.worker}.lock')
        for _ in range(100):
            try:
                os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
                break
            except FileExistsError:
                time.sleep(0.05)
        try:
            known, bad = load_json(path) if path.is_file() else [], []
            seen = {(n['file'], n['start'], n['end'], n['text']) for n in known}
            for source in sorted(self.work.glob(f'notes-{self.worker}-*.txt')):
                for raw in source.read_text(encoding='utf-8', errors='replace').split('\n'):
                    match = NOTE.match(raw)
                    file = (self.resolve(match['file']) or self.resolve(match['file'].split()[-1])) if match else None
                    if file is None:
                        if '|' in raw or PATH_AND_LINE.search(raw):
                            bad.append(raw.strip()[:160])
                        continue
                    start = int(match['start'])
                    end, total = max(start, int(match['end'] or start)), self.entries[file]['lines']
                    if not 1 <= start <= total:
                        bad.append(raw.strip()[:160] + f'  ({file} has {total} lines)')
                        continue
                    if self.entries[file].get('large'):
                        bad.append(raw.strip()[:160] + '  (this data file is too large to cite: name the code that uses it)')
                        continue
                    also = re.sub(r'\s+', '', match['more'] or '').strip(',')
                    key = (file, start, min(end, total), match['text'].strip() + (f' (also {also})' if also else ''))
                    if key not in seen:
                        seen.add(key)
                        known.append({'n': len(known) + 1, 'file': key[0], 'start': key[1], 'end': key[2], 'text': key[3]})
            save_atomic(path, known)
            return known, bad
        finally:
            lock.unlink(missing_ok=True)

    def resolve(self, name, files=None):
        """The listed file that a path means. A shortened path counts when only one file fits, a longer one when it starts with the project folder."""
        files = self.entries if files is None else files
        name = name.strip('`"* ').removeprefix('./')
        name = name if name in files else name.lstrip('([{<')
        if name in files:
            return name
        name = re.sub(r'^/([A-Za-z])/', r'\1:/', name) if os.name == 'nt' else name  # as Git Bash writes C:/
        name = name.replace('\\', '/').removeprefix('./')
        if name in files:
            return name
        root = f"/{self.root.as_posix().lstrip('/')}/"
        above = [f for f in files if name.endswith('/' + f) and root.lower().endswith('/' + name[:-len(f)].lstrip('/').lower())]
        if above:
            return max(above, key=len)
        fitting = [f for f in files if f.endswith('/' + name)]
        return fitting[0] if len(fitting) == 1 else None

    @cached_property
    def lengths(self):
        """How many lines each file has: the ones of this review, then all of the project."""
        return {f: e['lines'] for f, e in self.entries.items()}, {e['file']: e['lines'] for e in self.listing}

    def canonical_place(self, place):
        """Resolve short paths before checking receipts. The settling line can lie outside the review."""
        match = PLACE.fullmatch(place.strip())
        for files in self.lengths if match else ():
            if file := self.resolve(match[1], files):
                if 1 <= int(match[2]) <= int(match[3] or match[2]) <= files[file]:
                    return file + match[0][len(match[1]):]
                break
        return None

    # ---- look back and check
    @cached_property
    def mine(self):
        return [item['file'] for item in self.assignment['files'] if not is_secret_file(item['file'])]

    @cached_property
    def found(self):
        """{name: [(file, line)]} for the names in my files. Kept, because one search through ten million lines takes half a minute and every batch of notes needs it."""
        path = self.path(f'found-{self.worker}.json')
        if path.is_file() and (table := load_json(path)).get('assignment') == self.stamp:
            return {name: [(table['files'][i], n) for i, n in places] for name, places in table['names'].items()}
        found = self.project.mentions(names_of(self.project, self.mine))
        index = {file: i for i, file in enumerate(dict.fromkeys(file for places in found.values() for file, _ in places))}
        save_atomic(path, {'assignment': self.stamp, 'files': list(index), 'names': {name: [(index[file], n) for file, n in places] for name, places in found.items()}})
        return found

    def still_used(self):
        """In the review of a change: {name: places} that it stopped to define and other code still uses. Nobody reads a deleted file, so the first reviewer hears of those."""
        gone, deleted = {}, (self.change.get('deleted') or []) if self.worker in ('w1', 'lead') else []
        for file in [*self.mine, *deleted] if self.change else ():
            if file in deleted or file in (self.change.get('files') or {}):
                before, old = self.old_rows(file)
                spots = [(1, len(old or ()))] if file in deleted else [reader_range(before, a, b) for a, b, _, _ in changed_spots(self.root, self.change['merge_base'], file) if b]
                for text in (row['text'] for first, count in spots for row in (old or [])[first - 1:first - 1 + count]):
                    gone.update((name, file) for name in NAME.findall(text) if name.lower() not in COMMON and is_definition(name, text, file))
        return left_behind(self.project, gone) if gone else {}

    def look_back(self):
        noted = {(n['file'], line) for n in self.notes()[0] for line in range(n['start'], n['end'] + 1)}
        silent = [str(i) for i, page in enumerate(self.pages['pages'], 1) if not any((f, n) in noted for f, a, b in page for n in range(a, b + 1))]
        shut = [f"{one['file']}:{one['lines'][0]} {one['what']}" for one in self.pages['withheld'] if one.get('lines')]
        used = [f"{name} ({', '.join(f'{f}:{n}' for f, n in places[:4])}{', …' if len(places) > 4 else ''})" for name, places in self.still_used().items()]
        asked = ' '.join(f"q{one['q']} {one['ask']}" for one in self.questions)
        ways = [f"{part['name']}: {', '.join(part['path'])}" for part in self.assignment.get('parts') or () if 'path' in part]
        more = ([f"The ways across features that nobody else follows. Go along each one now, from start to end, and open with --show what you have not read: {'; '.join(ways)}"] if ways else []) \
            + ([f'Your questions. Which of them has no good answer in what you read? {asked}'] if asked else []) \
            + ([f"Pages without a note so far: {', '.join(silent)}. Is there really nothing?"] if silent else []) \
            + ([f"This change took away names that other code still uses: {'; '.join(used[:30])}. Does that code still work?"] if used else []) \
            + ([f"Never printed: {'; '.join(shut[:8])}. If running code may hide in such a long line, look at parts of it with your own tools."] if shut else [])
        self.put(self.unread_notes() + section('reviewer', 'look back', pages=len(self.pages['pages']), notes=self.notes_to('look', 1), more=''.join(f'{n}. {text}\n' for n, text in enumerate(more, 6))))

    @cached_property
    def project(self):
        """Every file a name may lead to, also outside this review."""
        files = [e['file'] for e in self.listing if not e.get('large') and not PROSE.search(e['file'])]
        mine = set(self.mine)
        return Project(self.root, files, self.entries, [file for file in files if TEST.search(file) and file not in mine])

    @cached_property
    def listing(self):
        return whole_project(self.snapshot, self.work)

    def check(self, notes):
        """Claim open notes until the output is full. False when none is open."""
        done = self.claimed('note')
        todo = [n for n in notes if n['n'] not in done]
        if not todo:
            return False
        files = (entry['file'] for entry in self.listing)
        excerpts = Excerpts({} if self.reassigned(self.worker) else self.printed(self.worker), files)
        parts, receipts, size, last = [], [], 0, 0
        for some in batched(todo, NOTES_AT_ONCE):
            if parts and (size > PAGE_BYTES - 4_000 or len(parts) >= NOTES_AT_ONCE):
                break
            plans, found = look_up(self.project, [(n['file'], n['start'], n['end']) for n in some], self.found)
            for note, plan in zip(some, plans):  # calls at the same time may have taken some of them
                name = f'note-{note["n"]}'
                if size > PAGE_BYTES - 4_000 or len(parts) >= NOTES_AT_ONCE or not self.claim(name):
                    continue
                text, shown = show(self.project, plan, found, excerpts)
                parts.append(f"[{note['n']}] {note['file']}:{note['start']}-{note['end']} | {note['text']}\n{text}")
                receipts += shown
                size += len(parts[-1].encode())
                last = note['n']
        if not parts:
            return False
        calls = min(4, -(-(len(todo) - len(parts)) // len(parts)))
        then = f'Run the line {calls} times in one message for the others' if calls > 1 else 'Run the line again'
        text = f"{self.unread_notes()}{section('reviewer', 'check')}\n\n" + '\n\n'.join(parts) + f'\n\n=== notes up to {last} of {len(notes)}. {then}'
        self.put(text, receipts, context=excerpts.outside(self.project))
        return True

    # ---- result
    def form(self, notes):
        follow = self.assignment.get('position') in ('follow', 'all')
        traces = required(self.assignment, self.snapshot.get('contract', {}))
        numbers = ', '.join(str(n['n']) for n in notes) or 'none. Write "findings": [] and say in limitations why there was nothing to note'
        text = section('reviewer', 'result', result=self.path(f'result-{self.worker}.json'), language=LANGUAGE_NAMES.get(self.snapshot.get('report_language'), 'the language of the user'),
                       flows=('\n' + section('reviewer', 'answers') if self.questions else '') +
                             ('\n' + section('reviewer', 'trace') if traces else '\n' + section('reviewer', 'flows') if follow and not self.questions else ''),
                       flows_rule=('\n' + section('reviewer', 'answers rule') if self.questions else '') +
                                  ('\n' + section('reviewer', 'trace rule', names=', '.join(traces)) if traces else
                                   '\n' + section('reviewer', 'flows rule') if follow and not self.questions else ''))
        questions = ''.join(f"\nq{one['q']} ({one['part']}): {one['ask']}" for one in self.questions)
        self.put(f'{self.unread_notes()}Your notes: {numbers}' + (f'\nYour questions:{questions}' if questions else '') + '\n\n' + text)

    def accounts(self, data, notes):
        """Every note must end somewhere. Returns the problems."""
        problems, used = [], set()
        numbers = {n['n']: n for n in notes}
        for i, finding in enumerate(data['findings'], 1):
            mine = finding.get('notes') if isinstance(finding, dict) else None
            for n in mine if isinstance(mine, list) else []:
                if type(n) is not int or n not in numbers:
                    problems.append(f'finding {i}: there is no note {n}')
                else:
                    used.add(n)
        for i, one in enumerate(data['dropped'], 1):
            if not isinstance(one, dict) or type(one.get('note')) is not int or one['note'] not in numbers or not filled(one.get('because')):
                problems.append(f'dropped {i}: note (its number), settled_at and because are required')
                continue
            if one['note'] in used:
                problems.append(f"dropped {i}: note {one['note']} already accounted for")
            if thin(one['because']):
                problems.append(f'dropped {i}: explain why the cited line settles the concern')
            used.add(one['note'])
            if place := self.canonical_place(str(one.get('settled_at') or '')):
                one['settled_at'] = place
            else:
                problems.append(f"dropped {i} (note {one['note']}): settled_at must be a line of this project that makes it impossible, as path:line. "
                                'If you cannot name one, report it as a finding with "status": "needs_check"')
        problems += self.answer_errors(data)
        if self.assignment.get('position') in ('follow', 'all') and not self.questions and not data['flows'] and not any(not thin(t) for t in data['limitations']):
            problems.append('flows: name at least one promise you followed from start to end, or say in limitations why there was none')
        left = sorted(numbers.keys() - used)
        if left:
            problems.append(f"Notes {', '.join(map(str, left))} are in no finding and not in dropped")
        return problems

    def answer_errors(self, data):
        """Every question of the scout needs an answer that names a line. When the answer is bad, it names the finding that says so."""
        problems, given = [], {}
        for number, one in enumerate(data['answers'], 1):
            q = one.get('q') if isinstance(one, dict) else None
            if type(q) is not int or q not in range(1, len(self.questions) + 1) or q in given or not filled(one.get('answer')):
                problems.append(f'answer {number}: q (the number of a question, each once) and answer are required')
                continue
            given[q] = one
            if place := self.canonical_place(str(one.get('at') or '')):
                one['at'] = place
            else:
                problems.append(f'answer to q{q}: at must be a line of this project that shows it, as path:line')
            finding = one.get('finding')
            if finding is not None and (type(finding) is not int or finding not in range(1, len(data['findings']) + 1)):
                problems.append(f'answer to q{q}: there is no finding {finding}. Count your findings from 1, or leave it out when all is well')
        left = [f"q{one['q']}" for one in self.questions if one['q'] not in given]
        return problems + ([f"Questions without an answer: {', '.join(left)}"] if left and not problems else [])

    def finish(self, notes):
        """Check the short result and write the finished one. Returns True when it is accepted."""
        path = self.path(f'result-{self.worker}.json')
        try:
            data = load_json(path)
        except ValueError as error:
            self.put(f'{path.name} is not valid JSON: {str(error)[:200]}. Repair it and run the line again')
            return False
        kinds = ('findings', 'dropped', 'flows', 'answers', 'limitations')
        if not isinstance(data, dict) or not all(isinstance(data.setdefault(kind, []), list) for kind in kinds):
            self.put(f"{path.name} must hold an object with the lists findings, dropped, {'answers' if self.questions else 'flows'} and limitations")
            return False
        problems, text = self.accounts(data, notes), {n['n']: n for n in notes}
        for number, finding in enumerate(data['findings'], 1):
            if isinstance(finding, dict):
                finding['id'] = str(number)
        for number, flow in enumerate(data['flows'], 1):
            if isinstance(flow, dict):
                flow['id'] = f'flow-{number}'
        read = self.printed(self.worker)
        problems += complete(data, self.root, self.entries, read)
        data = {'schema_version': SCHEMA, 'run_id': self.snapshot['run_id'], 'worker': self.worker, 'position': self.assignment.get('position'), **{kind: data[kind] for kind in kinds}}
        if not problems:
            asked = {one['q']: one for one in self.questions}
            data['answers'] = [{'part': asked[one['q']]['part'], 'ask': asked[one['q']]['ask'], 'answer': one['answer'], 'at': one['at'],
                                **{k: one[k] for k in ('finding', 'via') if one.get(k)}} for one in sorted(data['answers'], key=lambda one: one['q'])]
            problems += answer_errors(self.assignment, data['answers'], self.root, self.entries, read)
            contract = self.snapshot.get('contract', {})
            problems += trace_errors(self.assignment, data['flows'], contract)
            if contract.get('verify_drops'):
                problems += settlement_errors(data['dropped'], self.worker, self.work, self.root, self.entries, read)
        problems = problems or result_errors(data, data['run_id'], self.root, self.entries, self.work)
        if problems:
            self.put(f'{path.name} is not accepted yet:\n- ' + '\n- '.join(problems[:30])
                     + '\nRepair these points in the file and run the line again. Text you still have to read: --show path:start-end')
            return False
        data['dropped'] = [{**{key: text[one['note']][key] for key in ('file', 'start', 'end', 'text')}, 'settled_at': one['settled_at'], 'because': one['because']} for one in data['dropped']]
        save_atomic(self.path(f'worker-{self.worker}.json'), data)
        if self.worker == 'lead':  # goes on with the report at once
            return True
        print(json.dumps({'status': 'done', 'findings': len(data['findings']), 'dropped': len(data['dropped']),
                          'next': f'You are finished. Answer with the number of findings and this path: {self.path(f"worker-{self.worker}.json")}'}, ensure_ascii=False))
        return True

    # ---- the line
    def step(self, repeat=None):
        """Retry an undelivered page, look-back or note check. Never release a concurrent caller's claims."""
        self.pending = []
        try:
            return self.page(repeat) if repeat is not None else self.advance()
        finally:
            for path in self.pending:
                path.unlink(missing_ok=True)
            self.pending = None

    def advance(self):
        total = len(self.pages['pages'])
        for number in range(1, total + 1):
            if self.claim(f'page-{number}'):
                return self.page(number)
        if self.claim('look-1'):
            return self.look_back()
        notes = self.notes()[0]
        if self.check(notes):
            return None
        if not self.path(f'result-{self.worker}.json').is_file():
            return self.form(notes)
        return self.finish(notes)

    def status(self):
        total, notes = len(self.pages['pages']), self.notes()[0]
        open_pages = sorted(set(range(1, total + 1)) - self.claimed('page'))
        print(json.dumps({'pages': total, 'open_pages': open_pages, 'withheld': self.pages['withheld'], 'notes': notes, 'open_notes': sorted({n['n'] for n in notes} - self.claimed('note')),
                          'result': self.path(f'result-{self.worker}.json').is_file(), 'done': self.path(f'worker-{self.worker}.json').is_file(),
                          'next': 'Run the line again. Show a page again with --page N'}, ensure_ascii=False))

    def lookup(self, args, lead=False):
        if args.find is not None:
            self.find(args.find)
        else:
            self.show(args.show or args.expand, lead=lead, expand=bool(args.expand))

    def show(self, places, lead=False, expand=False):
        """Fold only runs of previously printed lines. Old revisions and explicit rereads stay literal."""
        reader = None if lead else self.worker
        remember = self.worker != 'scout'
        reuse = remember and not expand and not self.reassigned(reader)
        read, extra = (self.printed(reader), context_ranges(self.work, reader)) if reuse else ({}, {})
        context, folded = [], False
        parts, receipts, size, left = [], [], 0, []
        for place in places:
            past = bool(self.change) and place.startswith('old:')
            match = PLACE.fullmatch(place.removeprefix('old:') if past else place)
            file = match and (self.resolve(match[1]) or self.resolve(match[1], self.lengths[1]) or match[1])
            if not file:
                parts.append(f'{place}: write places as path:start-end')
                continue
            try:
                data, rows = self.old_rows(file) if past else safe_source(self.root, file)
                if past and not rows:
                    raise UsageError('there was no such text before the change')
            except (OSError, ValueError) as error:
                parts.append(f'{place}: {error_reason(error)}')
                continue
            start, end = max(1, int(match[2])), min(len(rows), int(match[3] or match[2]))
            sha = None if past else digest(data)
            if not past and file in self.entries and sha != self.entries[file]['sha256']:
                raise UsageError(f'{file} changed after the start. Tell the lead: the review has to start again')
            seen = []
            if reuse and not past:
                seen = read.setdefault(file, []) if file in self.entries else extra.setdefault((file, sha), [])
            block, printed = [], []
            for n, last, line, full in lookup_lines(rows, start, end, seen):
                cost = len(rows[n - 1]['text'].encode()) + 7 if full else len(line.encode()) + 1
                if size + cost > PAGE_BYTES and size:
                    size = PAGE_BYTES  # keep later requests in order on the continuation
                    left.append(f"{'old:' if past else ''}{file}:{n}-{end}")
                    break
                size += cost
                block.append(line)
                folded |= last > n
                if full:
                    printed.append(n)
            where = ' before the change: describe it, do not cite it' if past else '' if file in self.entries else ' (outside this review: fine for settled_at, not for at)'
            parts.append(f'=== {file} · {len(rows)} lines{where}\n' + '\n'.join(block))
            if printed and not past:
                spans = runs(printed)
                seen.extend(spans)
                if file in self.entries:
                    receipts.extend((file, a, b) for a, b in spans)
                elif remember:
                    context.append((file, sha, len(rows), spans))
        if folded:
            parts.append('=== Seen earlier. If unavailable or uncertain, reopen the needed lines with --expand path:start-end before deciding.')
        if left:
            parts.append(f'=== not shown, call again: {" ".join(left)}' + (' (use --expand)' if expand else ''))
        self.put('\n'.join(parts), receipts, reader, context)

    def find(self, pattern):
        result = search(self.root, pattern, self.snapshot, self.work, FIND_MAX)
        outside = set(result.get('outside_scope') or ())
        rows, previous = [], None
        for hit in result['hits']:
            file = hit['file']
            label = f"{file}{' (outside)' if file in outside else ''}:" if previous != file else '  '
            rows.append(f"{label}{hit['line']}: {hit['text'].strip()[:240]}")
            previous = file
        skipped = [row['file'] for row in result['skipped']]
        self.put('\n'.join(rows or ['no line matches']) + (f'\n=== stopped at {FIND_MAX}. Use a narrower pattern' if result['truncated'] else '')
                 + (f"\n=== not searched, because they cannot be read as text: {', '.join(skipped[:5])}{f' +{len(skipped) - 5}' if len(skipped) > 5 else ''}" if skipped else ''))


def lookup_lines(rows, start, end, seen):
    """Yield (first, last, text, complete). Keep small snippets verbatim, including on a reread."""
    folded = {}
    for a, b in merged(seen):
        first, last = max(a, start), min(b, end)
        if last - first + 1 >= FOLD_MIN and not any(rows[i]['withheld'] for i in range(first - 1, last)):
            folded[first] = last
    n = start
    while n <= end:
        if n in folded:
            yield n, folded[n], f'{n}-{folded[n]}\t[seen]', False
            n = folded[n] + 1
        else:
            row = rows[n - 1]
            yield n, n, f'{n}\t{row["text"]}', not row['withheld']
            n += 1


def batched(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)]


def readable(rows, start, end):
    """Split a range at withheld lines. Withheld lines are named but never shown or receipted."""
    return runs(n for n in range(start, end + 1) if not rows[n - 1]['withheld'])


def build_pages(root, assignment, changes=lambda file: (set(), {})):
    """[[file, start, end], ...] per page, in the order of the assignment. A file that fits on one page is not split."""
    pages, current, used, withheld = [], [], 0, []

    def close():
        nonlocal current, used
        if current:
            pages.append(current)
        current, used = [], 0

    for item in assignment['files']:
        file = item['file']
        if is_secret_file(file):
            withheld.append({'file': file, 'reason': 'secret-file'})
            continue
        _, rows = safe_source(root, file)
        if not rows:
            continue
        pieces = readable(rows, 1, len(rows))
        if len(pieces) != 1 or pieces[0] != [1, len(rows)]:
            shut = [r for r in rows if r['withheld']]
            withheld.append({'file': file, 'lines': [r['line'] for r in shut][:20], 'reason': 'withheld-lines', 'what': shut[0]['text']})
        removed = changes(file)[1]
        old = lambda n: sum(len(text.encode()) + 3 for text in removed.get(n, []))
        cost = [len(row['text'].encode('utf-8')) + 7 + old(n) + (old(n + 1) if n == len(rows) else 0) for n, row in enumerate(rows, 1)]
        total = sum(sum(cost[a - 1:b]) for a, b in pieces)
        if used and used + total > PAGE_BYTES and (total <= PAGE_BYTES or used > PAGE_BYTES // 2):
            close()
        for start, end in pieces:
            first = start
            used += 90 if start == pieces[0][0] else 4  # header, or the mark for skipped lines
            for number in range(start, end + 1):
                if used + cost[number - 1] > PAGE_BYTES and (current or number > first):
                    if number > first:
                        current.append([file, first, number - 1])
                    close()
                    first, used = number, 90
                used += cost[number - 1]
            current.append([file, first, end])
    close()
    return {'pages': pages, 'withheld': withheld}


def lookup_options(group):
    group.add_argument('--show', nargs='+', metavar='PATH:START-END', help='Read these places, folding ranges already printed')
    group.add_argument('--expand', nargs='+', metavar='PATH:START-END', help='Reopen even previously printed lines')
    group.add_argument('--find', metavar='REGEX', help='Search the whole project without creating reading receipts')


def main():
    ap = JsonArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('work', help='The .work folder of this review')
    ap.add_argument('worker', help='Your name, as in your brief')
    group = ap.add_mutually_exclusive_group()
    lookup_options(group)
    group.add_argument('--page', type=int, help='Show this page again, for example after a cut-off output')
    group.add_argument('--status', action='store_true', help='What is done and what is open')
    args = ap.parse_args()
    try:
        desk = Desk(args.work, args.worker)
        if args.show or args.expand or args.find is not None:
            desk.lookup(args)
        elif args.status:
            desk.status()
        elif args.page is not None:
            if not 1 <= args.page <= len(desk.pages['pages']):
                raise UsageError(f"--page takes 1 to {len(desk.pages['pages'])}")
            desk.step(args.page)
        else:
            desk.step()
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'error', 'note': error_reason(error)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
