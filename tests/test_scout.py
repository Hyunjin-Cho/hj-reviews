"""The scout: its map is checked, from it follow headcount, shares, questions and the pages of the report."""
import json
from pathlib import Path
import re
import time

from helpers import ProjectCase, run
import assignment
import feature_map
import lead
import scout
import sizing
from _review_common import load_json
from test_lead import LeadCase

PAD = '\n# note'


def row(file, lines=300, score=1.0):
    return {'file': file, 'lines': lines, 'score': score, 'uses': {}, 'together': {}}


def feature(name, files, risk='normal', **more):
    return {'name': name, 'does': f'{name} works', 'loses': f'{name} is lost', 'risk': risk, 'files': files, 'ask': [f'Is {name} stored?', f'Is {name} shown?'], **more}


def view(name, files, **more):
    return {'name': name, 'why': 'it crosses features', 'files': files, 'ask': [f'{name}: what if it stops?', f'{name}: what if it runs twice?'], **more}


def drawing(features, views):
    return {'about': 'A shop.', 'features': features, 'views': views}


class MapTests(ProjectCase):
    rows = [row('src/pay/charge.py', 900), row('src/pay/refund.py'), row('src/cart.py'), row('app/[id]/page.tsx'), row('scripts/release.sh', 100)]
    good = drawing([feature('Paying', ['src/pay/'], 'high'), feature('Cart', ['src/*', 'app/[id]/']), feature('Tools', ['scripts'], 'low')], [view('Charge to refund', ['src/pay/refund.py', 'src/pay'])])

    def problems(self, **change):
        return ' / '.join(feature_map.check({**json.loads(json.dumps(self.good)), **change}, self.rows)[1])

    def test_a_good_map_gives_every_file_one_home(self):
        plan, problems = feature_map.check(self.good, self.rows)
        self.assertEqual(problems, [])
        self.assertEqual([one['files'] for one in plan['features']], [['src/pay/charge.py', 'src/pay/refund.py'], ['src/cart.py', 'app/[id]/page.tsx'], ['scripts/release.sh']])  # src/pay/ is more exact than src/*
        self.assertEqual(plan['views'][0]['files'], ['src/pay/refund.py', 'src/pay/charge.py'])  # in the order of the scout, each file once

    def test_what_is_wrong_is_named(self):
        tools = self.good['features'][2]
        for change, words in (({'features': []}, '"features" needs 1 to 40'), ({'views': []}, '"views" needs 1 to 6'), ({'about': ' '}, '"about" is missing'),
                              ({'features': [tools]}, 'to no feature'), ({'features': self.good['features'] + [feature('Ghost', ['nowhere/'])]}, 'no file to review fits nowhere/'),
                              ({'features': [*self.good['features'], feature('paying', ['src/cart.py'])]}, 'used twice'), ({'features': [feature('Paying', ['src', 'app', 'scripts'], 'huge')]}, '"risk" must be high, normal, low'),
                              ({'features': [feature('All', ['.'], ask=['Is it right?'])]}, 'needs 2 to 6 questions'), ({'views': [view('Charge', ['src'], ask=['Is Paying stored?', 'x?'])]}, 'also stands at feature "Paying"'),
                              ({'features': [*self.good['features'], feature('Late', ['src/pay/*'])]}, 'No file is left for Late'), ({'features': [feature('All', ['.'], ask=['a' * 501, 'b?'])]}, 'at most 500')):
            self.assertIn(words, self.problems(**change), change)
        self.assertEqual(feature_map.check([], self.rows)[1], ['The map must be one object with about, features and views'])
        for broken in ({'features': 'x'}, {'features': [None, 3]}, {'views': [{'name': 5}]}, {'features': [{'files': [1], 'ask': [2]}]}):
            self.assertTrue(self.problems(**broken))

    def test_a_view_is_a_way_and_not_the_whole_project(self):
        rows = [row(f'src/{n}.py', 4_000) for n in range(6)]
        good = drawing([feature('All', ['src'])], [view('Way', ['src'])])
        self.assertIn('24,000 lines, at most 15,000 fit', ' '.join(feature_map.check(good, rows)[1]))
        good['views'][0]['files'] = ['src/1.py', 'src/2.py']
        self.assertEqual(feature_map.check(good, rows)[1], [])
        self.assertEqual(feature_map.check(drawing([feature('All', ['.'])], [view('One', ['big.py'])]), [row('big.py', 40_000)])[1], [])  # a single file cannot be cut

    def test_a_map_for_a_part_of_the_code(self):
        plan = feature_map.check(self.good, self.rows)[0]
        less = feature_map.within(plan, ['src/cart.py'])
        self.assertEqual(([one['name'] for one in less['features']], less['views']), (['Cart'], []))
        self.assertTrue(feature_map.covers(plan, self.rows))
        self.assertFalse(feature_map.covers(plan, [*self.rows, row('new/thing.py', 2_000)]))


class SharingTests(ProjectCase):
    def plan(self, rows, features, views=()):
        plan, problems = feature_map.check(drawing(features, list(views) or [view('Way', [rows[0]['file']])]), rows)
        self.assertEqual(problems, [])
        return plan

    def test_a_feature_stays_with_one_owner_unless_it_is_larger_than_a_share(self):
        rows = [row(f'{folder}/{name}{n}.py', 500) for name in 'abcdef' for folder, n in (('ui', 1), ('core', 2), ('data', 3), ('ui', 4))]
        plan = self.plan(rows, [feature(name, [f'*/{name}*']) for name in 'abcdef'])
        team = assignment.team_of(rows, 3, 1, plan)
        self.assertEqual([one['position'] for one in team], ['own', 'own', 'own', 'view'])
        self.assertEqual(sorted(part['name'] for one in team[:3] for part in one['parts']), list('abcdef'))  # nobody shares one
        self.assertEqual(sorted(r['file'] for one in team[:3] for r in one['rows']), sorted(r['file'] for r in rows))
        large = self.plan(rows, [feature('Large', ['ui', 'core']), feature('Small', ['data'])])
        self.assertEqual(sum(part['name'] == 'Large' for one in assignment.team_of(rows, 4, 0, large) for part in one['parts']), 3)

    def test_shares_get_uneven_before_a_feature_is_taken_apart(self):
        lines = {'a': 3_300, 'b': 2_800, 'c': 1_900, 'd': 3_200, 'e': 4_900, 'f': 2_000, 'g': 5_900}  # the sizes in a real app that was cut badly at first
        rows = [row(f'{name}/{n}.py', size // 10) for name, size in lines.items() for n in range(10)]
        plan = self.plan(rows, [feature(name, [name], risk) for name, risk in zip(lines, ('high', 'high', 'high', 'high', 'normal', 'low', 'low'))])
        for seats in range(1, 7):
            team = assignment.team_of(rows, seats, 0, plan)
            self.assertEqual(sum('path' not in part for one in team for part in one['parts']), len(lines), seats)

    def test_views_without_a_reader_go_to_the_owner_of_most_of_their_code(self):
        rows = [row(f'{name}/{n}.py', 500) for name in 'abc' for n in range(6)]
        views = [view('One', ['a']), view('Two', ['b/0.py', 'b/1.py', 'c/0.py']), view('Three', ['b']), view('Four', ['b', 'a/0.py'])]
        team = assignment.team_of(rows, 3, 1, self.plan(rows, [feature(name, [name]) for name in 'abc'], views))
        self.assertEqual([assignment.label_of(one) for one in team], ['a; also follows: Four', 'b; also follows: Two, Three', 'c', 'another angle: One'])  # two for one owner at most
        given = assignment.assignment_of('w2', team[1])
        self.assertEqual((given['parts'][1]['path'], {one['part'] for one in given['files']}), (['b/0.py', 'b/1.py', 'c/0.py'], {0}))
        self.assertEqual(sum('path' in part for one in assignment.team_of(rows, 1, 0, self.plan(rows, [feature('all', ['.'])], views)) for part in one['parts']), assignment.MOST_PATHS)

    def test_owners_of_risky_code_get_fewer_lines_and_nobody_more_than_was_tested(self):
        rows = [row(f'{name}/{n}.py', 1_000) for name in ('pay', 'show', 'tool') for n in range(30)]
        plan = self.plan(rows, [feature('Pay', ['pay'], 'high'), feature('Show', ['show']), feature('Tool', ['tool'], 'low')])
        self.assertEqual(assignment.work_of(rows, plan), 45_000 + 30_000 + 12_000)
        size = assignment.effort(rows, 9, plan)
        self.assertEqual((size['pay/1.py'], size['show/1.py'], size['tool/1.py']), (1_500, 1_000, 400))
        tight = assignment.effort(rows, 2, plan)  # 90,000 lines for two: a reader of the tools may not get more than sizing.MOST either
        self.assertLessEqual(sum(tight.values()) / 2 / min(tight[f] / 1_000 for f in tight), sizing.MOST * 1.001)

    def test_no_size_and_no_seat_loses_a_file(self):
        rows = [row(f'{"abc"[n % 3]}/f{n}.py', (0, 40, 700, 5_000)[n % 4]) for n in range(37)]
        plan = self.plan(rows, [feature('A', ['a'], 'high'), feature('B', ['b', 'c/*1.py'], 'low'), feature('C', ['c'])])
        for seats in range(1, 13):
            shares = assignment.by_theme(rows, seats, plan)
            self.assertEqual(sorted(r['file'] for share in shares for r in share), sorted(r['file'] for r in rows))

    def test_the_headcount_follows_the_map(self):
        views = [6_000] * 4
        for size, work, cap, expected in ((28_000, 28_000, 20, (3, 1)), (80_000, 80_000, 20, (8, 3)), (80_000, 50_000, 20, (5, 2)), (80_000, 110_000, 20, (11, 4)), (50_000, 50_000, 5, (4, 1)), (5_000, 5_000, 5, (1, 1))):
            best = sizing.options(size, cap, work, views)['recommended']
            self.assertEqual((best['read_once'], best['read_again']), expected, (size, work))
        for size in range(5_000, 1_000_001, 14_983):
            for name, one in sizing.options(size, 20, size, views).items():
                if one['workers']:
                    self.assertEqual(sizing.seats(one['lines'], one['workers'], None if name == 'start small' else size, views), (one['read_once'], one['read_again']))  # start only hears the number
                    self.assertLessEqual(one['lines_per_worker'], sizing.MOST)
        self.assertEqual(sizing.seats(80_000, 6, 80_000, []), (6, 0))
        self.assertEqual(sizing.options(80_000, 20, 80_000, views)['saving']['read_again'], 0)


class ScoutCase(LeadCase):
    """The shop of the other tests, large enough for a scout."""

    def setUp(self):
        super().setUp()
        for name in ('cart', 'pay', 'save'):
            self.put(f'src/{name}.py', (self.root / f'src/{name}.py').read_text(encoding='utf-8') + PAD * 1_800)
        self.scope = (self.root, '--model', 'm', '--language', 'en', '--output-dir', self.out)

    def scouting(self, *more):
        self.said = self.lead('look', *self.scope, '--scout', *more)
        seen = self.first(self.said)
        self.folder = Path(seen['then_run'].split('--map ')[1].split()[0])
        return seen

    def desk_of_scout(self, *args):
        shown = run('scout.py', self.folder, *args)
        self.assertEqual(shown.returncode, 0, shown.stdout + shown.stderr)
        return shown.stdout

    def draw(self, **more):
        plan = drawing([feature('Paying', ['src/pay.py'], 'high'), feature('Cart', ['src/cart.py']), feature('Saving', ['src/save.py'])], [view('Pay, then save', ['src/pay.py', 'src/save.py'])])
        self.desk_of_scout()
        self.desk_of_scout('--show', 'src/pay.py:1-7', 'src/cart.py:1-7', 'src/save.py:1-3')
        (self.folder / 'map.json').write_text(json.dumps({**plan, **more}), encoding='utf-8', newline='\n')
        return self.desk_of_scout()

    def choices(self, *more):
        return self.lead('look', *self.scope, '--map', self.folder, '--seconds', 0, *more)


class ScoutTests(ScoutCase):
    def test_the_scout_is_explicit(self):
        seen = self.scouting('--focus', 'paying')
        self.assertEqual((seen['status'], seen['start_now']['name']), ('scouting', 'scout'))
        self.assertNotIn('options', seen)
        for words in ('approval', 'start_now', '--no-scout'):
            self.assertIn(words, self.said)
        self.assertEqual([p.name for p in self.root.iterdir() if p.name not in ('README.md', 'src', 'tests')], [])  # nothing in the project
        brief = (self.folder / 'brief-scout.md').read_text(encoding='utf-8')
        for words in ('3 files, 7,520 lines', 'cares most about this', 'paying', f'scout.py {self.folder.as_posix()}'):
            self.assertIn(words, brief)
        self.assertNotIn('{', brief)
        self.assertLess(len(brief), 2_500)
        waiting = self.choices()
        self.assertEqual(self.first(waiting)['scout'], 'working')
        self.assertIn('Run the line again', waiting)

    def test_the_desk_of_the_scout(self):
        self.scouting()
        shown = self.desk_of_scout()
        for words in ('src/: cart.py 2508', 'README.md', 'hot_files', 'can hurt them'):
            self.assertIn(words, shown)
        self.assertIn('def pay_now', self.desk_of_scout('--show', 'src/pay.py:1-8'))
        self.assertIn('src/cart.py:1: def add_item', self.desk_of_scout('--find', 'def add_item'))
        self.assertIn('1 files, 2,508 lines', self.desk_of_scout('--files', '*/pay*'))
        form = self.desk_of_scout()
        self.assertIn(str(self.folder / 'map.json'), form)
        self.assertNotIn('{{', form)
        (self.folder / 'map.json').write_text('{"about": ', encoding='utf-8', newline='\n')
        self.assertIn('not valid JSON', self.desk_of_scout())
        self.assertIn('to no feature', self.draw(features=[feature('Cart', ['src/cart.py'])]))
        self.assertIsNone(scout.Scout(self.folder).wait(0))
        done = self.first(self.draw())
        self.assertEqual((done['status'], done['features'], done['views']), ('done', 3, 1))

    def test_the_scout_reads_only_a_part(self):
        self.assertEqual([scout.budget(n) for n in (5_000, 28_000, 60_000, 1_000_000)], [1_000, 5_600, 12_000, 12_000])
        self.scouting()
        self.assertIn('about 1,504 lines', (self.folder / 'brief-scout.md').read_text(encoding='utf-8'))
        for start, said in ((1, '600 of about 1,504 lines read'), (1, '600 of'), (601, '1,200 of')):
            self.assertIn(said, self.desk_of_scout('--show', f'src/pay.py:{start}-{start + 599}'))
        self.assertIn('1,504 of about 1,504', self.desk_of_scout('--show', 'src/cart.py:1-1000'))
        self.desk_of_scout('--show', 'src/save.py:1-900')
        shut = self.desk_of_scout('--show', 'src/save.py:1200-1300')
        self.assertIn('That is all. Draw the map', shut)
        self.assertNotIn('=== src/save.py', shut)
        self.assertIn('src/cart.py:1: def add_item', self.desk_of_scout('--find', 'def add_item'))

    def test_a_scout_without_a_trace_is_noticed(self):
        self.scouting()
        import os
        old = time.time() - scout.LATE - 5
        os.utime(self.folder / 'assign-scout.json', (old, old))
        seen = self.choices()
        self.assertEqual(self.first(seen)['start_again']['name'], 'scout')
        self.assertIn('If it is gone', seen)

    def test_small_code_and_no_scout(self):
        self.assertIn('options', self.first(self.lead('look', *self.scope, '--no-scout')))
        self.assertIn('--no-scout --reviewers', self.first(self.lead('look', *self.scope, '--no-scout'))['start'])
        self.assertIn('options', self.first(self.lead('look', *self.scope, '--only', 'src/pay.py')))  # 2,508 lines
        self.assertFalse(self.out.exists())

    def test_the_choices_name_features_and_people(self):
        self.scouting()
        self.draw()
        said = self.choices()
        seen = self.first(said)
        self.assertEqual(seen['project_is'], 'A shop.')
        self.assertIn('Paying · risk high · 2,508 lines · a bug here costs: Paying is lost', seen['features'])
        self.assertEqual(seen['options'][0]['reviewers'], 3)
        self.assertIn('In addition 1 of them each follow a risky way across the features', seen['options'][0]['what'])
        self.assertEqual((len(seen['team_if_recommended']), seen['team_if_recommended'][-1]), (3, 'w3: another angle: Pay, then save · 5,012 lines'))
        self.assertIn(f'--map {self.folder.as_posix()} --reviewers', seen['start'])
        self.assertNotIn('--about', seen['start'])  # the scout has said it
        self.assertIn('not even a review of your own', said)
        self.assertIn('who would look at what', said)
        self.assertIn('about other code', self.lead('look', self.root, '--model', 'm', '--language', 'en', '--read-all', '--only', 'tests', '--map', self.folder, code=2))

    def test_start_needs_a_finished_map(self):
        self.scouting()
        self.assertIn('no finished map', self.lead('start', *self.scope, '--map', self.folder, '--reviewers', 3, '--approval', 'x', code=2))
        self.assertEqual(len(list(self.out.glob('*.work'))), 1)  # only the folder of the scout


class WordingTests(ProjectCase):
    def test_what_the_scout_is_told_is_complete_and_short(self):
        from texts import sections
        for name, limit in (('brief', 2_000), ('overview', 1_200), ('form', 3_500), ('repair', 300)):
            self.assertLess(len(sections('scout')[name]), limit, name)
        self.assertTrue(re.search(r'What already looks wrong to you belongs here', sections('scout')['form']))
        self.assertEqual(lead.MAP, 'map.json')
