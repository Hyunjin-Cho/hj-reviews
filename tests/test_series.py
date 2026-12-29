"""Code that is too large for one review: the riskiest part first, and the next review goes on where the last one stopped."""
import json
from pathlib import Path
from unittest import mock

from helpers import ProjectCase, initialize
from test_lead import LeadCase
import sizing
from init_review import preview
from _review_common import load_json


class SeriesTests(ProjectCase):
    """Without agents: initialize, and a finished report written by hand."""

    def setUp(self):
        super().setUp()
        small = mock.patch.object(sizing, 'MOST', 240)  # one review of hj-review, up to 5 reviewers, holds 1,200 lines
        small.start()
        self.addCleanup(small.stop)
        for n in range(30):
            self.put(f'src/m{n % 5}/f{n:03d}.py', f'x{n} = 1\n' * 100)
        self.put('tests/test_f.py', 'def test_x():\n    pass\n')
        self.put('src/m0/.env', 'TOKEN=abc\n')
        (self.root / 'src/m4/broken.py').write_bytes(b'\xff\xfe\x00bad')

    def begin(self, after=None, **scope):
        self.path = initialize(self.root, 'm', 's', self.out, after=after, **scope)
        self.snapshot, self.data = load_json(self.path.with_suffix('.manifest.json')), load_json(self.path)
        return [f for f in self.snapshot['file_list'] if f not in (self.snapshot.get('set_aside') or {})]

    def finish(self, *unread):
        """The record as `lead.py next` writes it, everything read but `unread`."""
        sizes = {e['file']: e['lines'] for e in self.snapshot['entries']}
        for row in self.data['coverage']:
            row['ranges'] = [] if row['file'] in unread else [[1, sizes[row['file']]]]
        report = self.path.with_suffix('.md')
        report.write_text('report', encoding='utf-8', newline='\n')
        report.with_name(report.stem + '-data.json').write_text(json.dumps(self.data), encoding='utf-8', newline='\n')
        return report

    def test_every_file_is_read_once_over_the_series(self):
        seen = preview(self.root, 'm')
        self.assertEqual((seen['now']['files'], seen['to_read']['files'], seen['parts']['count']), (12, 30, 3))
        first = self.begin()
        self.assertEqual((len(first), self.data['rest']), (12, {'files': 18, 'loc': 1_800, 'reviews': 2}))
        self.assertIn('riskiest 1,200 lines. 1,800 lines have not been reviewed', self.data['scope_note'])
        self.assertEqual((self.snapshot['set_aside'], len(self.snapshot['secret_files']), len(self.snapshot['errors'])), ({'tests/test_f.py': 'test'}, 1, 1))
        report = self.finish()
        self.assertEqual(preview(self.root, 'm', self.out)['unfinished'], {'report': str(report), 'lines': 1_800})
        second = self.begin(after=str(report))
        self.assertEqual((len(second), set(first) & set(second), self.snapshot.get('set_aside'), self.snapshot['secret_files'], self.snapshot['errors']), (12, set(), None, [], []))
        self.assertIn('goes on after an earlier one. 12 files', self.data['scope_note'])
        third = self.begin(after=str(self.finish()))
        self.assertEqual((len(third), len({*first, *second, *third}), self.data.get('rest')), (6, 30, None))
        end = self.finish()
        self.assertIsNone(preview(self.root, 'm', self.out)['unfinished'])  # the series has ended
        with self.assertRaisesRegex(ValueError, 'Nothing is left'):
            preview(self.root, 'm', after=str(end))

    def test_changed_and_unread_files_come_back(self):
        first = self.begin()
        report = self.finish(first[3])
        self.put(first[0], 'x = 2\n')
        self.put('src/new.py', 'y = 1\n')
        seen = preview(self.root, 'm', after=str(report))
        self.assertEqual((seen['changed_since'], seen['read_before']['files'], seen['to_read']['files']), ([first[0]], 10, 30 - 10 + 1))

    def test_a_private_key_does_not_keep_a_file_open(self):
        for file in self.root.rglob('f0*.py'):
            file.unlink()
        self.put('k.py', 'a = 1\n-----BEGIN RSA ' + 'PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----\nb = 2\n')
        self.put('empty.py', '')
        self.begin()
        for row in self.data['coverage']:
            row['ranges'] = [[1, 1], [5, 5]] if row['file'] == 'k.py' else []
        report = self.path.with_name(self.path.stem + '-data.json')
        report.write_text(json.dumps(self.data), encoding='utf-8', newline='\n')
        with self.assertRaisesRegex(ValueError, 'Nothing is left'):
            preview(self.root, 'm', after=str(report))

    def test_wrong_reports(self):
        with self.assertRaisesRegex(ValueError, 'finished report'):
            preview(self.root, 'm', after=str(self.out / 'nothing.md'))
        self.begin()
        report = self.finish()
        other = self.base / 'other'
        other.mkdir()
        (other / 'a.py').write_text('x = 1\n', encoding='utf-8', newline='\n')
        with self.assertRaisesRegex(ValueError, 'another folder'):
            preview(other, 'm', after=str(report))

    def test_risky_code_comes_first(self):
        rows = [{'file': f'{n}.py', 'lines': 90, 'score': float(n % 11), 'kind': 'code', 'uses': {}, 'together': {}} for n in range(60)]
        parts = sizing.split_parts(rows, 1_200)
        tops = [part[0]['score'] for part in parts]
        self.assertEqual((tops, sorted(r['file'] for part in parts for r in part)), (sorted(tops, reverse=True), sorted(r['file'] for r in rows)))
        self.assertLessEqual(max(sizing.size_of(part) for part in parts), 1_200)


class WholeSeriesTests(LeadCase):
    """With the real commands: what the user is told, and the line that goes on."""

    def test_the_riskiest_lines_first_and_the_rest_later(self):
        for n in range(13):
            self.put(f'big/part {n}.py', f'x{n} = 1\n' * 3_000)
        common = ('--model', 'm', '--language', 'en', '--output-dir', self.out, '--no-scout')
        small = next(one for one in self.first(self.lead('look', self.root, *common))['options'] if 'add_to_start' in one)
        self.assertEqual((small['reviewers'], small['add_to_start']), (2, '--lines 20000'))
        out = self.lead('look', self.root, *common, '--lines', '30000')
        self.assertIn('All of this code takes 2 reviews', out)
        seen = self.first(out)
        self.assertEqual((seen['more_than_one_review']['reviews_for_all_of_it'], [one for one in seen['options'] if 'add_to_start' in one]), (2, []))
        out = self.start('alone', '--lines', '30000')
        self.assertIn('left_for_later_reviews', out)
        mine = load_json(self.work / 'assign-lead.json')['files'][0]['file']
        self.review('lead', [f'{mine}:1 | never used'], [], [{'note': 1, 'settled_at': f'{mine}:1', 'because': 'It is a plain value'}], step=self.next, flows=[{**self.flows[0], 'at': [f'{mine}:1']}])
        self.summary()
        out = self.next()
        end = self.first(out)
        self.assertEqual((end['status'], end['left_for_later']['reviews']), ('complete', 1))
        self.assertIn('This was not all of the code', out)
        report = Path(end['report']).read_text(encoding='utf-8')
        self.assertIn('**Complete for this part**', report)
        self.assertIn('ask it to continue', report)
        self.assertIn('--after', self.first(self.lead('look', self.root, *common))['earlier_review']['to_go_on_add'])
        for words in ('lead.py look', ' --lines 30000', f' --after {Path(end["report"]).as_posix()}'):
            self.assertIn(words, end['left_for_later']['to_go_on'])
        out = self.lead('look', self.root, *common, '--after', end['report'])
        seen = self.first(out)
        self.assertNotIn('more_than_one_review', seen)
        self.assertNotIn('earlier_review', seen)
        self.assertIn('--after', seen['start'])
        rest = int(seen['read_line_by_line'].split()[0])
        self.assertEqual(rest + int(seen['read_in_earlier_reviews'].split()[0]), 16)

    def test_wrong_numbers(self):
        self.commit()
        for more in (('--lines', '0'), ('--lines', '100', '--base', 'main')):
            self.assertIn('--lines takes', self.lead('look', self.root, '--model', 'm', '--language', 'en', *more, code=2))
