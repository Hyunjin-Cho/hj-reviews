"""The desk of a reviewer, with the real command: pages, notes, the other side, the result, and what it refuses."""
import json
import re
import subprocess
import sys

from helpers import SCRIPTS, ProjectCase, initialize, run
import other_side
import reviewer
from _review_common import load_json
from record import receipts_by_file


class DeskCase(ProjectCase):
    def start(self, mine, position='follow', **scope):
        self.draft = initialize(self.root, 'm', 'test', self.out, language='en', **scope)
        self.work = self.draft.with_suffix('.work')
        (self.work / 'assign-w1.json').write_text(json.dumps({'worker': 'w1', 'position': position, 'files': [{'file': f} for f in mine]}), encoding='utf-8', newline='\n')

    def desk(self, *args, worker='w1', code=0):
        shown = run('reviewer.py', self.work, worker, *args)
        self.assertEqual(shown.returncode, code, shown.stdout + shown.stderr)
        self.assertLess(len(shown.stdout.encode()), 30_000)  # what Claude Code shows of one command
        return shown.stdout

    def until(self, words):
        """Run the line until its output contains these words."""
        for _ in range(9):
            if words in (out := self.desk()):
                return out
        self.fail(f'{words!r} never came')

    def note(self, name, *lines):
        (self.work / f'notes-w1-{name}.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')

    def result(self, **data):
        (self.work / 'result-w1.json').write_text(json.dumps(data), encoding='utf-8', newline='\n')

    def receipts(self):
        path = self.work / 'reads-w1.jsonl'
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.is_file() else []

    def finding(self, **extra):
        return {'title': 'A draft is lost', 'priority': 'P2', 'at': ['a.py:10-12'], 'anchor': 'value_10 = 10', 'condition': 'The disk is full', 'impact': 'The text is gone', 'recommendation': 'Write first', 'why': 'The state changes before the write', 'against': 'nothing', **extra}


class PageTests(DeskCase):
    def setUp(self):
        super().setUp()
        self.put('a.py', ''.join(f'value_{n} = {n}\n' for n in range(1, 3001)))
        self.put('b.py', 'x = 1\n')
        self.put('c.py', 'token = "ghp_' + 'abcdefghijklmnopqrstuvwxyz0123456789"\ny = 2\n')
        self.put('empty.py', '')
        self.start(['a.py', 'b.py', 'c.py', 'empty.py'])

    def test_pages_cover_everything_once_with_receipts(self):
        seen = ''
        while 'Every page is out' not in (out := self.desk()):
            self.assertIn('notes-w1-', out)
            seen += out
        self.assertNotIn('ghp_', seen)
        for n in (1, 1500, 3000):
            self.assertEqual(seen.count(f'\n{n}\tvalue_{n} = {n}\n'), 1)
        entries = {e['file']: e for e in load_json(self.draft.with_suffix('.manifest.json'))['entries']}
        self.assertEqual(receipts_by_file([self.work / 'reads-w1.jsonl'], entries), {'a.py': [[1, 3000]], 'b.py': [[1, 1]], 'c.py': [[1, 2]]})

    def test_calls_at_the_same_time_get_different_pages(self):
        command = [sys.executable, '-B', str(SCRIPTS / 'reviewer.py'), str(self.work), 'w1']
        calls = [subprocess.Popen(command, stdout=subprocess.PIPE, text=True, encoding='utf-8') for _ in range(3)]
        taken = [n for call in calls for n in re.findall(r'=== end of page (\d+)', call.communicate()[0])]
        self.assertGreaterEqual(len(taken), 2)
        self.assertEqual(len(taken), len(set(taken)))

    def test_a_page_again_and_wrong_calls(self):
        self.assertEqual(self.desk(), self.desk('--page', 1))
        status = json.loads(self.desk('--status'))
        self.assertEqual((status['open_pages'][0], status['notes'], status['done']), (2, [], False))
        self.desk('--page', 99, code=2)
        self.desk(worker='nobody', code=2)
        self.desk('--page', 1, '--status', code=2)

    def test_a_private_key_is_named_but_not_shown(self):
        self.put('k.py', 'a = 1\n-----BEGIN RSA ' + 'PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----\nb = 2\n')
        self.start(['k.py'])
        self.assertNotIn('MIIabc', self.desk() + self.desk('--show', 'k.py:1-5') + self.desk('--find', 'MII|= [12]'))
        self.assertEqual({(r['start'], r['end']) for r in self.receipts()}, {(1, 1), (5, 5)})
        self.assertEqual(json.loads(self.desk('--status'))['withheld'][0]['lines'], [2, 3, 4])

    def test_show_and_find(self):
        out = self.desk('--show', 'a.py:2990-9999', 'b.py:1', 'nope.py:3', 'odd')
        for words in ('\n3000\tvalue_3000 = 3000', '=== b.py · 1 lines', 'odd: write places as path:start-end', 'nope.py:3:'):
            self.assertIn(words, out)
        self.assertIn('a.py:77: value_77 = 77', self.desk('--find', 'value_77 '))
        self.assertIn('stopped at', self.desk('--find', 'value'))
        self.assertIn('not shown, call again: a.py:', self.desk('--show', 'a.py:1-3000'))

    def test_a_file_that_changed_stops_the_page(self):
        self.desk('--status')
        self.put('a.py', 'other = 1\n')
        self.assertIn('changed after the start', self.desk(code=2))
        self.assertIn(1, json.loads(self.desk('--status'))['open_pages'])

    def test_discarding_a_page_or_look_back_does_not_skip_it(self):
        self.start(['b.py'])
        cmd = [sys.executable, '-B', str(SCRIPTS / 'reviewer.py'), self.work, 'w1']
        for expected in ('end of page 1 of 1', 'Every page is out'):
            subprocess.run(cmd, stdout=subprocess.DEVNULL, check=True)
            self.assertIn(expected, self.desk())

    def test_seen_spans_are_not_new_reads_and_can_be_reopened(self):
        self.desk('--show', 'a.py:5-22')
        out = self.desk('--show', 'a.py:1-25', 'a.py:2-11')
        self.assertIn('5-22\t[seen]', out)
        self.assertIn('2-11\t[seen]', out)
        self.assertIn('--expand', out)
        self.assertIn('23\tvalue_23 = 23', out)
        self.assertNotIn('value_8 =', out)
        self.assertEqual([(r['start'], r['end']) for r in self.receipts()], [(5, 22), (1, 4), (23, 25)])
        self.assertIn('value_8 = 8', self.desk('--expand', 'a.py:1-25'))
        self.assertIn('value_8 = 8', self.desk('--show', 'a.py:8'))
        self.assertIn('value_8 = 8', self.desk())  # assigned pages always print
        self.put('a.py', 'changed\n' * 25)
        for flag in ('--show', '--expand'):
            self.assertIn('changed after the start', self.desk(flag, 'a.py:1-25', code=2))

    def test_outside_reads_are_isolated_by_reader_and_content(self):
        self.start(['b.py'], only=['b.py'])
        args = ('--show', 'a.py:1-25')
        self.assertIn('value_8 = 8', self.desk(*args))
        self.assertIn('[seen]', self.desk(*args))
        (self.work / 'assign-w2.json').write_bytes((self.work / 'assign-w1.json').read_bytes())
        self.assertIn('value_8 = 8', self.desk(*args, worker='w2'))
        self.put('a.py', 'changed\n' * 25)
        self.assertIn('8\tchanged', self.desk(*args))
        self.assertEqual(list(self.work.glob('reads*.jsonl')), [])
        self.assertNotIn('value_8', (self.work / 'context-reads-w1.jsonl').read_text(encoding='utf-8'))

    def test_search_and_discarded_output_cannot_hide_a_later_lookup(self):
        self.start(['b.py'], only=['b.py'])
        self.assertIn('value_8 = 8', self.desk('--find', 'value_'))
        args = ('--show', 'a.py:1-25')
        subprocess.run([sys.executable, '-B', str(SCRIPTS / 'reviewer.py'), self.work, 'w1', *args], stdout=subprocess.DEVNULL, check=True)
        self.assertIn('value_8 = 8', self.desk(*args))
        self.assertIn('[seen]', self.desk(*args))
        reviewer.Desk(self.work, 'w1').reopen()
        self.assertIn('value_8 = 8', self.desk(*args))

    def test_cutoff_does_not_hide_the_unprinted_tail(self):
        first = self.desk('--show', 'a.py:1-3000', 'b.py:1')
        self.assertNotIn('1\tx = 1', first)
        self.assertIn('b.py:1-1', first)
        start = int(re.search(r'not shown, call again: a.py:(\d+)', first)[1])
        again = self.desk('--show', f'a.py:1-{start + 5}')
        self.assertIn(f'1-{start - 1}\t[seen]', again)
        self.assertIn(f'value_{start} = {start}', again)

    def test_context_never_crosses_runs_or_counts_for_a_different_file(self):
        self.start(['b.py'], only=['b.py'])
        self.put('alias.py', (self.root / 'a.py').read_text(encoding='utf-8'))
        self.desk('--show', 'a.py:1-20')
        path = self.work / 'context-reads-w1.jsonl'
        row = json.loads(path.read_text(encoding='utf-8'))
        self.assertIn('value_7 = 7', self.desk('--show', 'alias.py:1-20'))
        path.write_text(json.dumps(dict(row, run_id='different')) + '\n' + 'broken\n', encoding='utf-8', newline='\n')
        self.assertIn('value_7 = 7', self.desk('--show', 'a.py:1-20'))
        self.assertEqual(self.receipts(), [])

    def test_a_change_review_marks_new_and_removed_lines(self):
        self.put('a.py', 'one = 1\ntwo = 2\nthree = 3\nfour = 4\n')
        self.commit()
        self.put('a.py', 'one = 1\ntwo = 22\nthree = 3\n')
        self.start(['a.py'], base='main')
        out = self.desk()
        self.assertIn('1\tone = 1\n-\ttwo = 2\n2+\ttwo = 22\n3\tthree = 3\n-\tfour = 4\n', out)
        self.assertIn('+ is new, - was removed', out)

    def test_a_large_deletion_is_cut_and_can_be_opened(self):
        self.put('a.py', 'top = 1\n' + ''.join(f'gone_{n} = {n}\n' for n in range(2, 1502)) + 'end = 1\n')
        self.put('old.py', 'x = 1\n')
        (self.root / 'old.py').write_bytes('이름 = 1\n'.encode('cp949'))
        self.commit()
        self.put('a.py', 'top = 1\nend = 1\n')
        self.put('old.py', 'name = 1\n')
        self.start(['a.py', 'old.py'], base='main')
        out = self.desk()
        place = re.search(r'more removed lines: --show (old:a\.py:(\d+)-1501)', out)
        self.assertIn('-\tgone_2 = 2\n', out)
        self.assertIn('(1 removed lines: the old file was not UTF-8 text)', out)
        more = self.desk('--show', place[1], 'old:nothing.py:1')
        self.assertIn(f'{place[2]}\tgone_{place[2]} = {place[2]}\n', more)
        self.assertIn('before the change: describe it, do not cite it', more)
        self.assertEqual({(r['file'], r['start'], r['end']) for r in self.receipts()}, {('a.py', 1, 2), ('old.py', 1, 1)})

    def test_a_change_names_what_other_code_still_uses(self):
        self.put('a.py', 'def old_name(x):\n    return x\n\ndef same_name(x):\n    return x\n\ndef moved_away(x):\n    return x\n')
        self.put('b.py', 'from c import from_deleted\n\ndef use(x):\n    old_name(x)\n    same_name(x)\n    moved_away(x)\n    from_deleted(x)\n')
        self.put('c.py', 'def from_deleted(x):\n    return x\n')
        self.put('d.py', 'x = 1\n')
        self.commit()
        self.put('a.py', 'def new_name(x):\n    return x\n\ndef same_name(x):\n    return x + 1\n')
        self.put('d.py', 'def moved_away(x):\n    return x\n')
        (self.root / 'c.py').unlink()
        self.start(['a.py', 'd.py'], base='main')
        self.assertIn('took away names that other code still uses: from_deleted (b.py:7); old_name (b.py:4). Does that code still work?\n', self.until('Every page is out'))
        self.start(['a.py', 'd.py'])  # a review of everything has no such list
        self.assertNotIn('took away', self.until('Every page is out'))

    def test_find_names_what_it_could_not_search(self):
        (self.root / 'latin.py').write_bytes('name = "é"\n'.encode('latin-1'))
        self.start(['b.py'])
        self.assertIn('not searched, because they cannot be read as text: latin.py', self.desk('--find', 'name'))
        (self.root / 'c.py').unlink(missing_ok=True)
        (self.root / 'a.py').unlink()  # gone since the start
        self.assertIn('latin.py, a.py', self.desk('--find', 'name'))


class NoteTests(DeskCase):
    def setUp(self):
        super().setUp()
        self.put('a.py', ''.join(f'value_{n} = {n}\n' for n in range(1, 40)) + '\ndef save_draft(item):\n    draft_state = item\n    write_file(item)\n')
        self.put('ui/screen.py', 'from a import save_draft\n\ndef on_tap(item):\n    if item:\n        save_draft(item)\n    close()\n' + '\n' * 30 + 'def far_away():\n    pass\n')
        self.put('core/files.py', 'def write_file(item):\n    """Raises OSError when the disk is full."""\n    open(item.name, "w").write(item.text)\n')
        self.start(['a.py'])

    def test_repeated_callers_keep_their_locations_and_first_full_text(self):
        self.desk()
        self.note('01', 'a.py:42 | first risk', 'a.py:42 | second risk')
        out = self.until('=== notes up to')
        self.assertEqual(out.count('5\t        save_draft(item)'), 1)
        again = out.split('[2] a.py:42')[1]
        self.assertIn('ui/screen.py', out.split('[2] a.py:42')[0])
        self.assertIn('screen.py', again)
        self.assertIn('[seen] 3-7', again)
        self.assertIn('5\t        save_draft(item)', self.desk('--expand', 'screen.py:3-7'))

    def test_discarded_crosscheck_is_retried(self):
        self.desk()
        self.note('01', 'a.py:42 | first risk')
        self.assertIn('Every page is out', self.desk())
        subprocess.run([sys.executable, '-B', str(SCRIPTS / 'reviewer.py'), self.work, 'w1'],
                       stdout=subprocess.DEVNULL, check=True)
        self.assertIn('[1] a.py:42-42 | first risk', self.desk())

    def test_outside_excerpt_can_settle_without_folding_a_first_lookup(self):
        self.start(['a.py'], only=['a.py'])
        self.desk()
        self.note('01', 'a.py:42 | first risk')
        self.until('ui/screen.py (outside this review')
        from review_state import context_ranges
        self.assertEqual(context_ranges(self.work, 'w1'), {})
        checks = context_ranges(self.work, 'w1', include_checks=True)
        self.assertIn('ui/screen.py', {file for file, sha in checks})
        self.assertEqual({r['file'] for r in self.receipts()}, {'a.py'})
        self.assertIn('5\t        save_draft(item)', self.desk('--show', 'screen.py:1-8'))


    def test_the_whole_way(self):
        self.assertIn('=== end of page 1 of 1', self.desk())
        self.note('01', 'a.py:42-43 | the state changes before the write', '- `a.py:10` - ten is odd', 'just words', 'zzz.py:3 | no such file')
        back = self.desk()
        self.assertIn('1 of your notes cannot be used', back)
        self.assertIn('text: zzz.py:3 | no such file\n', back)
        self.assertIn('Variants', back)
        self.assertNotIn('Pages without a note', back)
        self.assertNotIn('6. ', back)
        checked = self.desk()
        self.assertNotIn('zzz.py', checked)  # said once
        for words in ('inside save_draft, from line 41', '5\t        save_draft(item)', 'core/files.py defines it', 'Raises OSError'):
            self.assertIn(words, checked)
        form = self.desk()
        self.assertIn('Your notes: 1, 2', form)
        self.assertIn('"flows"', form)
        (self.work / 'result-w1.json').write_text('{', encoding='utf-8', newline='\n')
        self.assertIn('Repair', self.desk())
        one = [self.finding(notes=[1])]
        for data, words in (({'findings': []}, 'Notes 1, 2 are in no finding'),
                            ({'findings': [self.finding(notes=[1, 2, 7])]}, 'there is no note 7'),
                            ({'findings': one, 'dropped': [{'note': 2, 'because': 'I think so'}]}, 'settled_at must be a line'),
                            ({'findings': one, 'dropped': [{'note': 2, 'settled_at': 'a.py:999', 'because': 'x'}]}, 'settled_at must be a line'),
                            ({'findings': one, 'dropped': [{'note': 2, 'settled_at': 'a.py:10', 'because': 'OK'}]}, 'explain why'),
                            ({'findings': one, 'dropped': [{'note': 1, 'settled_at': 'a.py:10', 'because': 'already handled'}]}, 'already accounted for'),
                            ({'findings': [self.finding(notes=[1, 2], priority='P9')]}, 'priority'),
                            ({'findings': [self.finding(notes=[1, 2], anchor='value_30 = 30')]}, 'The same text is on line 30'),
                            ({'findings': [self.finding(notes=[1, 2], at=['core/files.py:1'], anchor='def write_file')], 'dropped': 'none'}, 'must hold an object')):
            self.result(**{'limitations': ['no promise to follow'], **data})
            self.assertIn(words, self.desk())
            self.assertFalse((self.work / 'worker-w1.json').exists())
        self.result(findings=[self.finding(notes=[1, 2])])
        self.assertIn('flows: name at least one', self.desk())
        self.result(findings=[self.finding(notes=[1], at=['a.py:42-43', 'core/files.py:1-3'], anchor='draft_state = item')], dropped=[{'note': 2, 'settled_at': 'a.py:10', 'because': 'it is ten'}],
                    flows=[{'expected': 'a tap saves', 'basis': 'name', 'condition': 'tap', 'result': 'saved', 'at': ['ui/screen.py:3-6']}])
        self.assertEqual(json.loads(self.desk())['status'], 'done')
        data = load_json(self.work / 'worker-w1.json')
        self.assertEqual((data['worker'], data['position'], data['findings'][0]['status'], data['findings'][0]['evidence'][1]['file'], data['flows'][0]['id']), ('w1', 'follow', 'accepted', 'core/files.py', 'flow-1'))
        self.assertEqual(data['dropped'], [{'file': 'a.py', 'start': 10, 'end': 10, 'text': 'ten is odd', 'settled_at': 'a.py:10', 'because': 'it is ten'}])
        self.assertEqual(json.loads(self.desk())['status'], 'done')

    def test_a_line_that_is_too_long_to_print_is_named(self):
        """A row of numbers and packed code look the same from outside, so the reviewer hears what the line consists of."""
        self.put('table.py', 'x = 1\nrows = [' + '1234, ' * 3_000 + ']\n')
        self.start(['table.py'])
        self.assertNotIn('1234', self.desk())
        self.assertIn('Never printed: table.py:2 [REDACTED:long-line] 18,009 characters, 66% digits, 0% letters.', self.desk())

    def test_lines_that_were_never_shown_cannot_be_cited(self):
        self.desk()
        self.note('01', 'a.py:42 | x')
        self.until('=== notes up to 1 of 1')
        cited = self.finding(notes=[1], priority='P3', at=['ui/screen.py:37'], anchor='def far_away')
        self.result(findings=[cited], limitations=['no promise to follow'])
        self.assertIn('were not printed for this reviewer', self.desk())
        self.desk('--show', 'ui/screen.py:30-38')
        self.result(findings=[cited], limitations=['no promise to follow'])
        self.assertEqual(json.loads(self.desk())['status'], 'done')

    def test_notes_keep_their_numbers_and_late_notes_are_checked_too(self):
        self.desk()
        self.note('05', 'a.py:42 | first')
        self.until('[1] a.py:42-42 | first')
        self.note('01', 'a.py:43 | second', 'a.py:42 | first')
        out = self.desk()
        self.assertIn('[2] a.py:43-43 | second', out)
        self.assertNotIn('[1]', out)

    def test_many_notes_come_in_several_calls_at_once(self):
        self.put('long.py', ''.join(f'def function_{n}(value):\n    """{"words " * 30}"""\n    return value\n\n' for n in range(90)))
        self.put('use.py', ''.join(f'function_{n}({n})\n' * 5 for n in range(90)))
        self.start(['long.py'])
        self.until('end of page 1 of')
        self.note('01', *(f'long.py:{4 * n + 1} | note {n}' for n in range(90)))
        first = self.until('=== notes up to')
        times = int(re.search(r'=== notes up to \d+ of 90\. Run the line (\d) times in one message', first)[1])
        command = [sys.executable, '-B', str(SCRIPTS / 'reviewer.py'), str(self.work), 'w1']
        calls = [subprocess.Popen(command, stdout=subprocess.PIPE, text=True, encoding='utf-8') for _ in range(times)]
        outs = [first] + [call.communicate()[0] for call in calls]
        numbers = [n for out in outs for n in re.findall(r'(?m)^\[(\d+)\] ', out)]
        self.assertEqual([out[-300:] for out in outs if '=== notes up to' not in out], [])
        self.assertEqual(sorted(numbers), sorted(map(str, range(1, 91))))  # nothing twice, nothing forgotten

    def test_a_function_with_many_tests_still_shows_its_caller(self):
        self.put('tests/test_a.py', 'def test_it():\n' + '    save_draft(1)\n' * 60)
        self.start(['a.py'])
        self.until('end of page 1 of')
        self.note('01', 'a.py:42 | x')
        checked = self.until('=== notes up to')
        self.assertIn('5\t        save_draft(item)', checked)
        self.assertNotIn('tests/test_a.py', checked)  # 60 lines of tests say nothing

    def test_every_usual_way_to_write_a_place(self):
        self.put('part/deep.py', 'x = 1\n' * 9)
        self.start(['a.py', 'part/deep.py'])
        self.desk()
        name = self.root.name
        self.note('01', f'{name}/a.py:1 | with the project folder', f'{self.root}/part/deep.py:2-3 | the whole path', 'deep.py:4 | only the name', 'part\\deep.py:6 | as Windows writes it', '`./a.py:5` · in quotes', 'a.py:7,12-14, 20 | several places',
                  'other/a.py:6 | another folder', 'a.py:999 | behind the end', 'a.py | no line', 'Nothing else here.')
        out = self.desk()
        self.assertIn('3 of your notes cannot be used', out)
        for bad in ('other/a.py:6', 'a.py:999', 'a.py | no line'):
            self.assertIn(bad, out)
        self.assertEqual([(n['file'], n['start'], n['end'], n['text']) for n in json.loads(self.desk('--status'))['notes']],
                         [('a.py', 1, 1, 'with the project folder'), ('part/deep.py', 2, 3, 'the whole path'), ('part/deep.py', 4, 4, 'only the name'), ('part/deep.py', 6, 6, 'as Windows writes it'), ('a.py', 5, 5, 'in quotes'), ('a.py', 7, 7, 'several places (also 12-14,20)')])

    def test_paths_that_begin_with_a_sign(self):
        names = ('.github/run.py', '(tabs)/home.py', '[id]/page.py', '+page.py')
        for name in names:
            self.put(name, 'x = 1\n' * 9)
        self.start(['a.py', *names], include_hidden=['.github'])
        self.desk()
        self.note('01', '.github/run.py:1 | one', '- (tabs)/home.py:2 | two', '3. [id]/page.py:3 | three', '* `+page.py:4` | four', '(a.py:5) | five')
        self.assertNotIn('cannot be used', self.desk())
        self.assertEqual([(n['file'], n['start']) for n in json.loads(self.desk('--status'))['notes']], [*zip(names, (1, 2, 3, 4)), ('a.py', 5)])

    def test_a_data_file_that_is_too_large_cannot_be_cited(self):
        self.put('words.txt', 'word\n' * 900_000)
        self.start(['a.py'])
        self.desk()
        self.note('01', 'words.txt:3 | wrong word', 'a.py:42 | x')
        self.assertIn('too large to cite', self.desk())
        self.until('[1] a.py:42')

    def test_nothing_to_note(self):
        self.desk()
        self.until('Pages without a note so far: 1')
        self.assertIn('Your notes: none', self.desk())
        self.result(findings=[], limitations=['only constants'])
        self.assertEqual(json.loads(self.desk())['status'], 'done')

    def test_callers_outside_the_scope_are_shown_but_are_no_evidence(self):
        self.start(['a.py'], only=['a.py'])
        self.desk()
        self.note('01', 'a.py:42 | x')
        self.until('ui/screen.py (outside this review')
        self.assertEqual({r['file'] for r in self.receipts()}, {'a.py'})
        self.assertIn('\n5\t        save_draft(item)', self.desk('--show', 'screen.py:5'))  # a short name is enough
        self.result(findings=[], dropped=[{'note': 1, 'settled_at': 'ui/screen.py:4', 'because': 'the caller checks it first'}], limitations=['x'])
        self.assertIn('flows: name at least one', self.desk())
        for place, answer in (('ui/screen.py:9999', 'must be a line of this project'), ('nowhere.py:1', 'must be a line of this project'), ('ui/screen.py:4', '"status": "done"')):
            self.result(findings=[], dropped=[{'note': 1, 'settled_at': place, 'because': 'the caller checks it first'}],
                        limitations=['The UI caller is outside the agreed review scope.'])
            self.assertIn(answer, self.desk(), place)  # but such a line may settle a suspicion


class OtherSideTests(ProjectCase):
    def test_only_unambiguous_paths_are_shortened_in_one_response(self):
        files = ['src/core/main.py', 'test/main.py', 'src/ui/v.py', 'lib/helper.py']
        for _ in range(2):
            printed = other_side.Excerpts({}, files)
            self.assertEqual(printed.label('src/ui/v.py', False), 'src/ui/v.py')
            self.assertEqual(printed.label('src/ui/v.py', False), 'v.py')
            for file in files[:2] * 2:
                self.assertEqual(printed.label(file, False), file)
            self.assertIn('outside this review', printed.label('lib/helper.py', True))
            self.assertEqual(printed.label('lib/helper.py', True), 'helper.py (outside)')

    def test_the_function_around_a_line(self):
        for file, text, name in (('a.swift', 'class A {\n  func load(_ x: Int) async throws -> Int {\n    if x > 0 {\n      go(x)\n    }\n  }\n}', 'load'),
                                 ('a.c', 'static int read_all(struct buf *b,\n                    int n)\n{\n    while (n) {\n        step(b);\n    }\n}', 'read_all'),
                                 ('b.c', 'static int\nread_all(struct buf *b)\n{\n    step(b);\n}', 'read_all'),
                                 ('a.ts', 'export const fetchUser = async (id) => {\n  try {\n    await get(id)\n    done()\n  }\n}', 'fetchUser'),
                                 ('b.ts', 'class A {\n  onClick(event): void {\n    if (event) {\n      go(event)\n    }\n  }\n}', 'onClick'),
                                 ('a.go', 'func (s *Server) Handle(w Writer) {\n\tfor {\n\t\tgo()\n\t\tstop()\n\t}\n}', 'Handle'),
                                 ('a.cs', '    public async Task<Dictionary<string, int>> SaveAsync(Item item)\n    {\n        if (item != null)\n            Write(item);\n    }', 'SaveAsync'),
                                 ('a.m', '- (void)viewDidLoad {\n    [super viewDidLoad];\n    if (x) {\n        go();\n    }\n}', 'viewDidLoad')):
            rows = [{'line': n, 'text': line, 'withheld': False} for n, line in enumerate(text.split('\n'), 1)]
            self.assertEqual(other_side.enclosing(rows, 4, file)[0], name, text)

    def test_definitions(self):
        for name, text, file, yes in (('saveDraft', '  func saveDraft(_ x: Int)', 'a.swift', True), ('saveDraft', '  await saveDraft(x)', 'a.swift', False), ('saveDraft', '  saveDraft(x)', 'a.swift', False),
                                      ('makeName', '    title: makeName(x),', 'a.cs', False), ('MAX_ROWS', '#define MAX_ROWS 5', 'a.h', True), ('total', 'let total = 3', 'a.ts', True),
                                      ('total', 'return total(3)', 'a.c', False), ('step', 'int step(struct buf *b)', 'a.c', True), ('step', '    step(b);', 'a.c', False), ('step', '    x = step(b,', 'a.c', False)):
            self.assertEqual(other_side.is_definition(name, text, file), yes, text)
