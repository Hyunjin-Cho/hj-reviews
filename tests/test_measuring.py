"""The tools for measuring: the blind comparison and the check of the risk order. No AI."""
import json
import sys

from helpers import REPO, ProjectCase

sys.path.insert(0, str(REPO / 'tools'))
import evaluate  # noqa: E402
import risk_check  # noqa: E402


class CompareTests(ProjectCase):
    def setUp(self):
        super().setUp()
        old = [{'at': ['a.py:1'], 'text': 'loses data'}, {'at': ['b.py:2'], 'text': 'odd color'}]
        finding = {'title': 'loses data w1-2', 'condition': 'c', 'impact': 'i', 'why': 'as in lead-1', 'evidence': [{'file': 'a.py', 'start': 1, 'end': 3}]}
        new = {'findings': [{**finding, 'status': 'accepted'}, {**finding, 'status': 'accepted'}, {**finding, 'status': 'needs_check'}, {**finding, 'status': 'rejected'}]}
        for name, data in (('old', old), ('new', new)):
            (self.base / f'{name}.json').write_text(json.dumps(data), encoding='utf-8', newline='\n')
        self.folder = self.base / 'grading'
        self.made = evaluate.pool(self.folder, [(name, self.base / f'{name}.json') for name in ('old', 'new')])

    def test_the_pool_hides_where_a_finding_came_from(self):
        self.assertEqual(self.made, {'findings': 5, 'runs': {'old': 2, 'new': 3}})
        text = (self.folder / 'pool.json').read_text(encoding='utf-8')
        for word in ('old', 'new', 'w1-2', 'lead-1'):
            self.assertNotIn(word, text)
        with self.assertRaises(FileExistsError):
            evaluate.pool(self.folder, [])
        with self.assertRaises(SystemExit):
            evaluate.pool(self.base / 'twice', [('old', self.base / 'old.json')] * 2)
        with self.assertRaises(FileNotFoundError):
            evaluate.pool(self.base / 'typo', [('old', self.base / 'odl.json')])
        self.assertFalse((self.base / 'typo').exists())  # the same command works after the typo is corrected

    def test_counting(self):
        key = json.loads((self.folder / 'key.json').read_text(encoding='utf-8'))['findings']

        def verdict(number, row):
            if (row['run'], row['number']) == ('old', 2):
                return {'id': number, 'verdict': 'false', 'bug': None, 'issue': 'color'}
            if (row['run'], row['number']) == ('new', 3):
                return {'id': number, 'verdict': 'real', 'bug': None, 'issue': 'other', 'severity': 'P2'}
            return {'id': number, 'verdict': 'real', 'bug': 'B1', 'issue': 'loss'}
        judged = [verdict(number, row) for number, row in key.items()]
        old, new = evaluate.count(self.folder, judged, [{'id': 'B1'}, {'id': 'B2'}])
        self.assertEqual((old['planted'], old['of'], old['missed'], old['false'], old['said_twice']), (1, 2, ['B2'], 1, 0))
        self.assertEqual((new['planted'], new['other_real'], new['other_real_P1_P2'], new['said_twice']), (1, 1, 1, 1))
        small = evaluate.count(self.folder, [{**row, 'verdict': 'trivial'} if row['verdict'] == 'false' else row for row in judged], [{'id': 'B1'}, {'id': 'B2'}])[0]
        self.assertEqual((small['trivial'], small['false'], small['other_real']), (1, 0, 0))
        for bad in (judged[1:], judged + judged[:1], [{**row, 'bug': 'B9'} if row['bug'] else row for row in judged]):
            with self.assertRaises(SystemExit):
                evaluate.count(self.folder, bad, [{'id': 'B1'}])
        for missing in ([], None):  # nobody may count bugs without saying how many there are
            with self.assertRaises(SystemExit):
                evaluate.count(self.folder, judged, missing)
        found = evaluate.count(self.folder, [{**row, 'bug': None} for row in judged])  # real code, no planted bugs
        self.assertEqual([(row['of'], row['other_real']) for row in found], [(0, 1), (0, 2)])
        with self.assertRaises(SystemExit):
            evaluate.count(self.folder, [{**row, 'verdict': 'undecided'} if row['bug'] else row for row in judged], [{'id': 'B1'}])


class RiskOrderTests(ProjectCase):
    def test_a_fix_whose_files_had_one_reader(self):
        shares = [[{'file': 'a'}, {'file': 'b'}], [{'file': 'c'}]]
        self.assertEqual(risk_check.together(shares, [['a', 'b']]), 100)
        self.assertEqual(risk_check.together(shares, [['a', 'c'], ['a', 'b', 'not code']]), 50)
        self.assertEqual(risk_check.together(shares, [['a', 'b', 'c']]), 33)
        self.assertIsNone(risk_check.together(shares, [['a'], ['a', *map(str, range(20)), 'b']]))

    def test_places_inside_the_first_lines(self):
        rows = [{'file': 'a', 'lines': 100}, {'file': 'b', 'lines': 300}]
        self.assertEqual(risk_check.caught(rows, {'a': 3, 'b': 1}, (25, 50, 100)), [75, 83, 100])
        self.assertEqual(risk_check.caught(rows, {'a': 0, 'b': 0}, (25,)), [None])

    def test_the_order_uses_only_what_was_known_on_that_day(self):
        for month, name, subject in ((1, 'busy.py', 'add'), (2, 'busy.py', 'change'), (3, 'busy.py', 'change'), (4, 'quiet.py', 'add'), (8, 'busy.py', 'fix crash')):
            self.put(name, f'x = {month}\n' * 60)
            self.commit(subject, day=f'2025-0{month}-01T00:00:00')
        seen = risk_check.check(self.root, '2025-06-01')
        self.assertEqual((seen['code_files'], seen['fixes_after'], seen['percent_of_fixed_places'][-1]), (2, 1, 100))
        self.assertEqual((seen['readers'], seen['percent_of_a_fix_with_one_reader']), (2, None))  # the only fix changed one file
