"""Headcount, moving between the two limits, and who reads what."""
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys

from helpers import REPO, SCRIPTS, ProjectCase, run
import assignment
import sizing
import texts
from init_review import initialize
from _review_common import skill_config


def rows(count, lines=1_000, score=lambda n: float(n % 11)):
    names = [f'src/{"abcd"[n % 4]}/f{n:03d}.py' for n in range(count)]
    return [{'file': f, 'lines': lines, 'score': score(n), 'kind': 'code', 'uses': {names[(n + 1) % count]: 1}, 'together': {}} for n, f in enumerate(names)]


class HeadcountTests(ProjectCase):
    def test_choices_grow_with_the_code(self):
        for size, cap, expected in ((1_000, 5, {'alone': 0}), (3_000, 5, {'recommended': 1, 'alone': 0}), (9_600, 5, {'recommended': 2, 'saving': 1, 'alone': 0}),
                                    (24_000, 5, {'recommended': 3, 'saving': 1, 'thorough': 5, 'alone': 0}), (50_000, 5, {'recommended': 5, 'saving': 1, 'start small': 2}),
                                    (80_000, 20, {'recommended': 8, 'saving': 2, 'thorough': 16, 'start small': 2}), (1_000_000, 20, {'recommended': 20, 'start small': 20})):
            offers = sizing.options(size, cap)
            self.assertEqual({name: one['workers'] for name, one in offers.items()}, expected, size)
            self.assertLessEqual(len(offers), 4)  # a question tool shows four
            cost = [offers[name]['tokens'][1] for name in ('start small', 'saving', 'recommended', 'thorough') if name in offers]
            self.assertEqual(cost, sorted(cost), size)

    def test_a_small_start_is_a_number_the_tool_accepts(self):
        for size in range(31_000, 1_000_001, 30_001):
            self.assertRegex(str(sizing.bite(size, 20)), r'^[1-9]\d*0000$')

    def test_no_share_is_larger_than_what_was_tested(self):
        for cap in sizing.CAPS.values():
            for size in range(1_500, sizing.one_review(cap) + 1, 7_919):
                for name, one in sizing.options(size, cap).items():
                    if one['workers']:
                        self.assertLessEqual(one['lines_per_worker'], sizing.MOST, (name, size))
                        self.assertLessEqual(one['workers'], cap)

    def test_a_larger_headcount_first_makes_the_shares_smaller(self):
        self.assertEqual(sizing.seats(25_000, 3), (3, 0))
        self.assertEqual(sizing.seats(25_000, 9), (5, 4))  # 5,000 lines each are little enough: the other four read the riskiest code again

    def test_the_measured_reviews_lie_inside_the_estimate(self):
        """New tokens of one reviewer in the test of 2026-12-23/24 (references/method.md)."""
        for lines, used in ((5_212, 378), (5_212, 381), (15_301, 901), (15_301, 943), (29_916, 1_348), (29_916, 1_525), (50_229, 2_258)):
            low, high = sizing.tokens(1, lines)
            self.assertTrue(low <= used * 1000 <= high, (lines, used, low, high))

    def test_the_limit_follows_the_size_unless_asked_to_stay(self):
        for name, size, skill in (('hj-review', 20_000, 'hj-review'), ('hj-review', 50_000, 'hj-review'), ('hj-review', 51_000, 'hj-review-ultra'),
                                  ('hj-review-ultra', 25_000, 'hj-review'), ('hj-review-ultra', 26_000, 'hj-review-ultra')):
            config = {'name': name, 'max_workers': sizing.CAPS[name]}
            seen = sizing.route(config, size)
            self.assertEqual((seen['skill'], seen['max_workers'], 'note' in seen), (skill, sizing.CAPS[skill], skill != name), (name, size))
            stay = sizing.route(config, size, stay=True)
            self.assertEqual((stay['skill'], stay['max_workers'], 'note' in stay), (name, sizing.CAPS[name], skill != name))

    def test_more_than_the_limit_is_refused(self):
        self.put('app.py', 'x = 1\n')
        with self.assertRaisesRegex(ValueError, 'up to 5'):
            initialize(self.root, 'm', 's', self.out, reviewers=6)
        self.assertFalse(self.out.exists())


class AssignmentTests(ProjectCase):
    def test_the_first_pass_reads_every_file_once(self):
        code = rows(40, 300)
        for seats in (1, 2, 3, 7):
            plan = assignment.workers(code, seats, 0, 0)
            self.assertEqual(len(plan), seats)
            self.assertEqual(sorted(r['file'] for w in plan for r in w['rows']), sorted(r['file'] for r in code))
            sizes = [sum(r['lines'] for r in w['rows']) for w in plan]
            self.assertGreaterEqual(min(sizes), 12_000 / seats * assignment.FLOOR - 300)
            self.assertLessEqual(max(sizes), 12_000 / seats * assignment.SLACK)
            self.assertEqual({w['position'] for w in plan}, {'all'})  # the only reader of a file takes every view

    def test_the_second_pass_takes_the_highest_scores_from_other_positions(self):
        plan = assignment.workers(rows(40, 300), 2, 2, 6_000)
        again = [r for w in plan if w['position'] != 'break' for r in w['rows']]
        self.assertEqual({w['position'] for w in plan}, {'break', 'follow', 'connect'})
        self.assertLessEqual(sum(r['lines'] for r in again), 6_000)
        self.assertGreaterEqual(min(r['score'] for r in again), 5)
        self.assertEqual([w['worker'] for w in plan], ['w1', 'w2', 'w3', 'w4'])

    def test_no_size_and_no_seat_loses_a_file(self):
        chance = random.Random(7)
        for _ in range(300):
            names = [f'{chance.choice("abc")}/f{n}.py' for n in range(chance.randint(1, 30))]
            code = [{'file': f, 'lines': chance.choice((0, 3, 200, 2_000, 9_000)), 'score': chance.random() * 10,
                     **{sign: {other: 1 for other in chance.sample(names, min(2, len(names))) if other != f} for sign in ('uses', 'together')}} for f in names]
            for seats in (1, 2, 5, 12):
                shares, size = assignment.by_theme(code, seats), assignment.effort(code, seats)
                self.assertEqual(sorted(r['file'] for share in shares for r in share), sorted(names))
                self.assertLessEqual(len(shares), seats)
                filled = [sum(size[r['file']] for r in share) for share in shares]
                self.assertLessEqual(max(filled), sum(filled) / seats * assignment.SLACK + max(size.values()))

    def test_files_that_use_each_other_go_to_the_same_reader(self):
        pairs = [(f'left/{n}.py', f'right/{n}.py') for n in range(10)]
        for sign in ('uses', 'together'):
            code = [{'file': f, 'lines': 300, 'score': 1.0, 'uses': {}, 'together': {}, sign: {other: 1}} for one, two in pairs for f, other in ((one, two), (two, one))]
            shares = [{r['file'] for r in share} for share in assignment.by_theme(code, 5)]
            self.assertEqual(len(shares), 5)
            for pair in pairs:
                self.assertTrue(any(set(pair) <= share for share in shares), (sign, pair, shares))

    def test_a_feature_stays_together_across_folders(self):
        """What stores a photo, shows it and defines it lies in three folders."""
        parts = ('Store', 'View', 'Model')
        features = ('Album', 'Border', 'Calendar', 'Date', 'Export', 'Filter', 'Gallery', 'Histogram', 'Intent', 'Journal', 'Keyboard', 'Lens')
        code = [{'file': f'App/{part}s/{name}{part}.swift', 'lines': 400, 'score': 1.0, 'uses': {}, 'together': {}} for name in features for part in parts]
        shares = [{re.sub('Store|View|Model', '', Path(r['file']).stem) for r in share} for share in assignment.by_theme(code, 6)]
        self.assertEqual(sorted(name for share in shares for name in share), sorted(features))

    def test_readers_of_the_product_get_fewer_lines_than_readers_of_tools(self):
        code = [{'file': f'{folder}/{n}.py', 'lines': 500, 'score': 1.0, 'uses': {}, 'together': {}} for folder, count in (('app', 60), ('scripts', 30)) for n in range(count)]
        lines = {}
        for share in assignment.by_theme(code, 6):
            folders = {r['file'].split('/')[0] for r in share}
            if len(folders) == 1:
                lines.setdefault(folders.pop(), []).append(sum(r['lines'] for r in share))
        self.assertGreater(min(lines['scripts']), 1.5 * max(lines['app']))
        for row in code:
            row['lines'] = 2_000  # 180,000 lines for four readers: now the readers of the tools may not take more either
        for share in assignment.by_theme(code, 4):
            self.assertLessEqual(sum(r['lines'] for r in share), sizing.MOST * assignment.SLACK + 2_000)

    def test_the_same_code_is_always_shared_out_the_same_way(self):
        for n in range(40):
            self.put(f'{"abcd"[n % 4]}/part_{n}.py', f'def shared_name_{n}():\n    return shared_name_{(n * 7) % 40}() + other_name_{(n * 3) % 40}\n\n\ndef other_name_{n}():\n    return 1\n' * 9)
        script = ('import sys; sys.path[:0] = [sys.argv[1]]\nfrom assignment import by_theme, rows_of\nfrom build_manifest import build\n'
                  'print([[r["file"] for r in share] for share in by_theme(rows_of(build(sys.argv[2])), 5)])')
        seen = {subprocess.run([sys.executable, '-B', '-c', script, str(SCRIPTS), str(self.root)], capture_output=True, text=True, encoding='utf-8', check=True, env={**os.environ, 'PYTHONHASHSEED': seed}).stdout
                for seed in ('0', '1', '2')}
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen.pop().count('.py'), 40)

    def test_a_brief_is_complete_short_and_names_a_command_that_works(self):
        self.put('a.py', 'x = 1\n' * 300)
        draft = initialize(self.root, 'm', 's', self.out)
        work = draft.with_suffix('.work')
        plan = assignment.workers([{'file': 'a.py', 'lines': 300, 'score': 1.0, 'uses': {}, 'together': {}}], 1, 0, 0)
        listing = assignment.write_files(plan, self.root, work, 'a list of numbers', 'the numbers')
        brief = (work / 'brief-w1.md').read_text(encoding='utf-8')
        for words in ('a list of numbers', 'cares most about this', 'Python: shared mutable defaults', str(self.root)):
            self.assertIn(words, brief)
        self.assertNotIn('{', brief)
        self.assertLess(len(brief), 3_500)
        self.assertEqual((listing[0]['worker'], listing[0]['loc']), ('w1', 300))
        command = next(line for line in brief.splitlines() if line.startswith('    python3 ')).split()
        self.assertIn('=== end of page 1', run('reviewer.py', *command[2:]).stdout)

    def test_every_instruction_exists_and_stays_short(self):
        for position in ('follow', 'break', 'connect', 'all'):
            self.assertLess(len(texts.section('reviewer', f'position {position}')), 600)
        for stack in set(assignment.STACKS.values()):
            self.assertLess(len(texts.section('reviewer', f'stack {stack}')), 420)
        lead = texts.sections('lead')
        self.assertLess(sum(len(lead[name]) for name in ('look', 'started', 'waiting', 'verdicts', 'summary', 'done')), 6_500)
        with self.assertRaisesRegex(ValueError, 'Reinstall'):
            texts.section('reviewer', 'nothing like this')


class ConfigTests(ProjectCase):
    def test_the_two_skills_differ_only_in_name_and_limit(self):
        for name, limit in sizing.CAPS.items():
            self.assertEqual(skill_config(REPO / 'skills' / name), {'name': name, 'max_workers': limit})

    def test_a_broken_install_is_explained(self):
        copy = self.base / 'hj-review'
        shutil.copytree(REPO / 'skills/hj-review', copy, ignore=shutil.ignore_patterns('__pycache__'))
        (copy / 'skill.json').unlink()
        shown = run('lead.py', 'look', self.root, '--model', 'm', '--language', 'en', skill=copy)
        self.assertEqual(shown.returncode, 2)
        self.assertIn('skill.json', shown.stdout)
