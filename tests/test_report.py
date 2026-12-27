"""The three pages: what is on the first one, links, languages, and that nothing is overwritten or changed later."""
import json
import os
import re
from unittest import mock

from helpers import ReviewCase, excerpt, initialize, run
from _review_common import write_new
from i18n import LANGUAGES, catalog
from report_pages import evidence_index, fenced, free_revision, paths, publish


class ReportTests(ReviewCase):
    def many(self):
        found = [self.finding(id=f'w1-{n}', title=f'Issue {n}', priority='P1' if n == 11 else 'P3') for n in range(12)]
        return [*found, self.finding(id='w2-1', title='Open one', status='needs_check', next_check='Test on a device'), self.finding(id='w2-2', title='Not real', status='rejected', reason='Guarded in line 2')]

    def test_the_first_page_answers_what_to_fix_first(self):
        first, details, evidence = self.pages(findings=self.many(), summary='Do not ship yet. ' * 20)
        self.assertIn('Do not ship yet. ' * 19, first)  # the summary is not cut
        self.assertIn('**Complete** · Critical 1 · Minor 11 · To settle 1', first)
        self.assertLess(first.index('Issue 11'), first.index('Issue 0'))  # serious ones first
        for words in ('Issue 8', 'Open one', 'Test on a device', '`app.py:1`', 'All 2 lines of code in 1 files were read', 'The real product was not run.'):
            self.assertIn(words, first)
        self.assertNotIn('Not real', first)
        self.assertNotIn('def total', first)
        for words in ('When it happens', 'What the user sees', 'The way there', 'Nothing stops it', 'Guarded in line 2', 'Not real'):
            self.assertIn(words, details)
        self.assertEqual(evidence.count('def total(items):'), 1)

    def test_every_finding_has_one_number_on_all_pages(self):
        first, details, _ = self.pages(findings=self.many())
        anchors = re.findall(r'<a id="n(\d+)"></a>\n\n### (\d+) · ', details)
        self.assertEqual(anchors, [(str(n), str(n)) for n in range(1, 15)])
        self.assertLessEqual(set(re.findall(r'-details\.md#n(\d+)\)', first)), {a for a, _ in anchors})
        self.assertRegex(first, r'\| 12 \| Minor \| \[Issue 10\]')

    def test_a_clean_result_says_so(self):
        first, details, _ = self.pages()
        self.assertIn('No problems found', first)
        self.assertNotIn('Fix first', first)
        self.assertIn('Adds up the items', details)
        only_open = self.pages(findings=[self.finding(status='needs_check', next_check='Try it')])[0]
        self.assertNotIn('No problems found', only_open)
        self.assertIn('To settle 1', only_open)

    def test_what_was_not_read_is_on_the_first_page(self):
        self.put('.env', 'x=1\n')
        self.put('odd.zzlang', 'x\n')
        self.put('b.py', 'x = 1\ny = 2\n')
        self.commit()
        self.begin()
        next(c for c in self.data['coverage'] if c['file'] == 'b.py')['ranges'] = [[1, 1]]
        first, _, evidence = self.pages()
        for words in ('**Not finished**', '3 of 4 lines', '`b.py:2`', '.zzlang 1', '`.env`', 'In Git, although it looks like a secret'):
            self.assertIn(words, first)
        self.assertIn('| b.py | 1 | 2 |', evidence)

    def test_settled_suspicions_stay_visible(self):
        settled = [{'worker': 'w1', 'file': 'app.py', 'start': 2, 'end': 2, 'text': 'an empty list fails', 'settled_at': 'app.py:2', 'because': 'sum of nothing is 0'}]
        evidence = self.pages(settled=settled)[2]
        self.assertIn('an empty list fails → sum of nothing is 0 (`app.py:2`)', evidence)

    def test_checks_and_team(self):
        first, details, evidence = self.pages(checks=[{'command': 'make test', 'result': '3 passed', 'outcome': 'pass'}], mode='fanout', approval={'agents': 1, 'record': 'one, please', 'roles': ['w1: all · src']})
        self.assertNotIn('Nothing was run', first)
        self.assertIn('Reviewers: 1', first)
        self.assertIn('**Passed** · 3 passed', details)
        self.assertIn('one, please', evidence)

    def test_all_languages(self):
        for language in LANGUAGES:
            with self.subTest(language=language):
                self.assertEqual(set(catalog(language)), set(catalog('en')))
                self.assertTrue(all(value.strip() for value in catalog(language).values()))
                self.begin(language=language)
                pages = self.pages(findings=self.many(), checks=[{'command': 'x', 'result': 'x', 'outcome': 'blocked'}], settled=[
                    {'worker': 'w1', 'file': 'app.py', 'start': 2, 'end': 2, 'text': 't', 'settled_at': 'app.py:2', 'because': 'b'}])
                self.assertNotRegex(' '.join(pages), r'\{\w+\}')
                self.assertIn(catalog(language)['first'], pages[0])

    def test_names_cannot_break_the_page(self):
        first, details, _ = self.pages(findings=[self.finding(title='a | b <img src=x> `c <d>` [e](f) `g|h` ``i ` j')])
        for page in (first, details):
            self.assertIn(r'a \| b &lt;img src=x&gt; `c <d>` \[e\](f) \`g\|h\` \`\`i \` j', page)
            self.assertNotIn('<img', page)

    def test_excerpts_are_joined_and_fenced(self):
        lines = ['x', '  y  ', '', 'z', 'skip', 'a', '~~~', '`' * 4]
        spans = [(2, 4), (1, 2), (2, 2), (6, 6), (7, 8)]
        items = [{'file': 'f', 'start': a, 'end': b, 'quote': '\n'.join(lines[a - 1:b])} for a, b in spans]
        blocks, lookup = evidence_index({'flows': [{'evidence': items}], 'findings': []})
        self.assertEqual([b['quote'] for b in blocks], ['x\n  y  \n\nz', '\n'.join(lines[5:])])
        self.assertEqual([lookup['f', a, b] for a, b in spans], [1, 1, 1, 2, 2])
        self.assertEqual(fenced(blocks[1]['quote'])[0], '`' * 5)


class FileTests(ReviewCase):
    def publish(self, output):
        output.with_name(output.stem + '-data.json').write_text(json.dumps(self.data), encoding='utf-8', newline='\n')
        return publish(self.data, self.validate(), output, self.root)

    def test_later_edits_are_noticed(self):
        output = self.path.with_suffix('.md')
        self.publish(output)
        self.assertEqual(run('validate_report.py', output).returncode, 0)
        self.assertEqual(run('validate_report.py', output.with_name(output.stem + '-data.json'), '--root', self.root).returncode, 0)
        excerpt(self.root, 'app.py', 1, 1, self.work)  # somebody reads on after the report
        self.assertEqual(run('validate_report.py', output).returncode, 0)
        self.put('notes.log', 'made later\n')  # new files and commits do not touch what was reviewed
        self.commit('everything')
        shown = run('validate_report.py', output)
        self.assertEqual((shown.returncode, 'HEAD moved' in shown.stdout), (0, True), shown.stdout)
        for page in paths(output):
            before = page.read_bytes()
            page.write_bytes(before.replace(b'\n', b'\r\n'))
            shown = run('validate_report.py', output)
            self.assertEqual((shown.returncode, json.loads(shown.stdout)['review_status']), (1, 'partial'))
            page.write_bytes(before)

    def test_nothing_is_overwritten(self):
        output = self.out / 'test (v1) #1.md'
        paths(output)[2].write_text('keep this', encoding='utf-8', newline='\n')
        revision = free_revision(output)  # one taken page moves all three to the next name
        self.assertEqual(revision.name, output.stem + '-r02.md')
        halfway = self.out / 'half.md'
        halfway.with_name('half-data.json').write_text('{}', encoding='utf-8', newline='\n')
        self.assertEqual(free_revision(halfway).name, 'half-r02.md')
        self.publish(revision)
        self.assertEqual(paths(output)[2].read_text(encoding='utf-8'), 'keep this')
        self.assertIn('test%20%28v1%29%20%231-r02-details.md', revision.read_text(encoding='utf-8'))
        self.assertIn('-r02-evidence.md#e1', paths(revision)[1].read_text(encoding='utf-8'))
        taken = self.out / 'unique.md'
        write_new(taken, 'first', self.root)
        with self.assertRaises(FileExistsError):
            write_new(taken, 'second', self.root)
        with self.assertRaises(ValueError):
            write_new(self.root / 'report.md', 'never into the project', self.root)

    def test_two_reviews_in_one_minute_get_two_names(self):
        first = self.path
        original = first.read_bytes()
        self.begin()
        self.assertNotEqual(first, self.path)
        self.assertEqual(first.read_bytes(), original)

    def test_receipts_are_never_written_through_a_link(self):
        (self.work / 'reads-w1.jsonl').symlink_to(self.root / 'app.py')
        before = (self.root / 'app.py').read_bytes()
        with self.assertRaises(ValueError):
            excerpt(self.root, 'app.py', 1, 2, self.work, 'w1')
        self.assertEqual((self.root / 'app.py').read_bytes(), before)

    def test_the_output_folder_can_be_moved(self):
        with mock.patch.dict(os.environ, {'HOME': str(self.base / 'home'), 'HJ_REVIEW_OUTPUT_DIR': str(self.base / 'env')}):
            initialize(self.root, 'm', 's')
        self.assertEqual(len(list((self.base / 'env').glob('*/*/m/*.manifest.json'))), 1)
        self.assertFalse((self.base / 'home').exists())
        locked = self.base / 'locked'
        locked.mkdir()
        locked.chmod(0o500)
        self.addCleanup(locked.chmod, 0o700)
        if os.name == 'posix':  # Windows does not lock a folder this way
            with self.assertRaisesRegex(ValueError, 'HJ_REVIEW_OUTPUT_DIR'):
                initialize(self.root, 'm', 's', locked / 'reviews')
