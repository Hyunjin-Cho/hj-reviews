"""2026-12-27. Scope, cost, receipts and honest completion across CLI calls."""
import json
import shlex
import sys
from pathlib import Path

from helpers import run
from test_lead import LeadCase
from test_scouted_review import trace
from _review_common import load_json
from run_tests import test_count as count_cases


class EdgeTests(LeadCase):
    def test_drop_needs_the_same_readers_full_current_range(self):
        other = self.put('tests/example.py', 'before = 0\nallow = False\nafter = 2\n')
        self.start('alone', '--only', 'src')
        drop = dict(note=1, settled_at='tests/example.py:1-2', because='The switch stays off for this call')
        said = self.review('lead', ['src/pay.py:6 | duplicate charge'], [], [drop], step=self.next, flows=self.flows)
        self.assertIn('not printed', said)
        self.next('--find', 'allow = False')
        self.next('--show', 'tests/example.py:1')
        self.assertIn('not printed', self.next())
        self.next('--show', 'tests/example.py:2')
        other.write_text('before = 0\nallow = True\nafter = 2\n', encoding='utf-8', newline='\n')
        self.assertIn('not printed', self.next())
        self.next('--expand', 'tests/example.py:1-2')
        self.assertIn('summary.json', self.next())
        self.summary()
        end = self.first(self.next())
        self.assertEqual(end['status'], 'complete')
        saved = load_json(end['data'])
        from validate_report import check_data
        saved['settled'][0]['settled_at'] = 'tests/example.py:3'
        self.assertIn('not printed', str(check_data(saved, self.out, self.root)['errors']))

    def test_reviewer_cannot_bypass_drop_with_a_rejected_finding(self):
        self.start('alone')
        item = self.finding(1, 'Unexplained rejection', 'src/pay.py:6', 'card.charge', status='rejected')
        said = self.review('lead', ['src/pay.py:6 | duplicate charge'], [item], step=self.next, flows=self.flows)
        self.assertIn('rejected', said)
        self.assertFalse((self.work / 'worker-lead.json').exists())

    def test_numbered_placeholder_cannot_stand_for_a_flow_result(self):
        self.start('alone')
        self.assertIn('placeholder', self.review('lead', [], [], step=self.next,
                      flows=[{**self.flows[0], 'result': 'Answer 1: OK'}]))

    def look(self, *args):
        return self.first(self.lead('look', self.root, '--model', 'm', '--language', 'en', '--output-dir', self.out, *args))

    def test_huge_file_never_slips_into_a_small_review(self):
        self.put('large.py', 'print(0)\n' * 40000)
        scope = ('--only', 'large.py')
        seen = self.look(*scope)
        self.assertFalse(any('add_to_start' in o for o in seen['options']))
        self.assertIn('large.py', self.lead('start', self.root, '--model', 'm', '--language', 'en', '--output-dir',
                      self.out, '--reviewers', 'alone', '--lines', 100, *scope, code=2))
        self.assertFalse(self.out.exists())
        self.put('small.py', 'print(1)\n')
        self.assertNotIn('more_than_one_review', self.look('--only', 'small.py', '--lines', 1))

    def test_start_small_uses_actual_split(self):
        for i in range(3):
            self.put(f'lib/lib{i}.py', f'print({i})\n' * 13500)
        seen = self.look('--only', 'lib', '--budget', 1600000)
        small = next(o for o in seen['options'] if 'add_to_start' in o)
        self.assertIn('13,500', small['what'])
        after = self.look('--only', 'lib', '--budget', 1600000, *shlex.split(small['add_to_start']))
        self.assertEqual(small['cost'], after['options'][0]['cost'])
        self.assertTrue(small['within_budget'])

    def test_read_all_applies_inside_only(self):
        self.put('src/tests/test_cart.py', 'def test_cart(): pass\n')
        self.assertEqual(self.look('--only', 'src', '--read-all')['read_line_by_line'], '4 files, 2,121 lines')
        self.start('alone', '--only', 'src', '--read-all')
        self.assertEqual(len(load_json(self.work / 'assign-lead.json')['files']), 4)

    def test_no_empty_or_comment_only_review(self):
        self.start('alone')
        self.assertIn('not accepted', self.review('lead', [], [], step=self.next, limitations=['OK']))
        path = self.work / 'result-lead.json'
        path.write_text(json.dumps(dict(flows=[{**self.flows[0], 'at': ['src/cart.py:17']}])), encoding='utf-8', newline='\n')
        self.assertIn('not accepted', self.next())
        path.write_text(json.dumps(dict(limitations=['No behavior can be established from this source alone.'])), encoding='utf-8', newline='\n')
        self.assertIn('summary.json', self.next())
        self.summary()
        self.assertEqual(self.first(self.next())['status'], 'partial')

    def test_resume_respects_scope_and_does_not_skip_an_unverified_part(self):
        self.put('outside/big.py', 'print(1)\n' * 3000)
        self.put('test_simple.py', 'import unittest\nclass TestCart(unittest.TestCase):\n    def test_empty(self): self.assertEqual(len([]), 0)\n')
        self.start('alone', '--only', 'src', '--lines', 800, '--budget', 500000, '--no-scout',
                   '--tests', '--feature', 'Checkout', '--focus', 'pay once')
        mine = load_json(self.work / 'assign-lead.json')['files'][0]['file']
        flow = {**trace(), 'feature': 'Checkout', 'local': 'This operation uses only its inputs', 'at': [f'{mine}:1']}
        self.assertIn('summary.json', self.review('lead', [], [], step=self.next, flows=[flow]))
        self.summary()
        partial = self.first(self.next())
        self.assertEqual(partial['status'], 'partial')
        retry = self.look('--after', partial['report'])
        self.assertNotIn('read_in_earlier_reviews', retry)
        self.assertIn('retry', retry)
        self.assertEqual(retry['read_line_by_line'], '3 files, 2,120 lines')
        trial = run('run_tests.py', self.draft, '--root', self.root, '--', sys.executable, '-B', '-m', 'unittest', 'test_simple')
        self.assertEqual(trial.returncode, 0, trial.stderr)
        complete = self.first(self.next())
        self.assertEqual(complete['status'], 'unconfirmed')  # no note, but the part was printed: the series goes on
        seen = self.look('--after', complete['report'])
        self.assertIn('2 files', seen['read_line_by_line'])
        self.assertIn('1 files', seen['read_in_earlier_reviews'])
        for flag in ('--only src', '--lines 800', '--no-scout', '--budget 500000', '--deep', '--tests', "--focus 'pay once'"):
            self.assertIn(flag, seen['start'])
        self.assertIn('--deep', complete['left_for_later']['to_go_on'])
        self.assertEqual(seen['more_than_one_review']['reviews_for_all_of_it'], 2)
        self.assertNotIn('more_than_one_review', self.look('--after', complete['report'], '--lines', 2000))
        saved = load_json(complete['data'])
        saved['coverage'] = []
        Path(complete['data']).write_text(json.dumps(saved), encoding='utf-8', newline='\n')
        self.assertIn('report', self.lead('look', self.root, '--model', 'm', '--language', 'en', '--after', complete['report'], code=2))
        repaired = self.first(self.next())
        self.assertNotEqual(complete['report'], repaired['report'])
        self.assertEqual(self.look('--after', repaired['report'])['read_line_by_line'], seen['read_line_by_line'])
        Path(repaired['report']).unlink()
        self.assertEqual(self.first(self.next())['status'], 'unconfirmed')

    def test_directives_recovery_and_numbered_placeholders(self):
        from quality import has_code, thin, trace_errors
        for file, text in [('v.swift', '#if DEBUG'), ('v.rs', '#[derive(Clone)]'), ('v.h', '#define MAX 9'), ('v.js', '/* note */ return item;')]:
            self.assertTrue(has_code(text, file), text)
        for text in ('Answer 2: OK', '답변 1: 정상입니다', '回答２：問題なし', '答案 4: 没问题', '問題 5: 沒問題'):
            self.assertTrue(thin(text), text)
        flow = {**trace(), 'recovery': trace()['result'], 'local': 'Retry uses this same operation',
                'evidence': [{'file': 'p.py', 'quote': 'charge(card)'}]}
        self.assertEqual(trace_errors({'position': 'all', 'files': [{'file': 'p.py'}]}, [flow], {'deep': True}), [])

    def test_test_summaries_do_not_believe_unrelated_or_failing_counts(self):
        for log in ['backup: 12 passed through queue', '1 failed, 2 passed in 0.50s',
                    'Ran 2 tests in 0.3s\nFAILED (failures=1)', 'TAP version 13\n# pass 2\n# fail 1',
                    'Snapshots: 3 passed, 3 total', 'Ran 0 tests in 0.0s\nOK']:
            with self.subTest(log=log):
                self.assertEqual(count_cases(log), 0)

    def test_failure_before_a_long_successful_log_is_not_lost(self):
        from run_tests import execute
        for log in ['1 failed, 2 passed in 0.01s', 'FAILED (errors=1)', '# fail 2']:
            script = f'print({log!r}); print("x" * 80000); print("2 passed in 0.12s")'
            self.assertNotEqual(execute(self.root, [sys.executable, '-B', '-c', script], 5)[0], 'pass')

    def test_no_scout_with_explicit_large_limit_shows_an_affordable_solo_choice(self):
        for i in range(4):
            self.put(f'big/f{i}.py', f'print({i})\n' * 8000)
        options = self.look('--only', 'big', '--no-scout', '--lines', 32000, '--budget', 2100000)['options']
        self.assertEqual([o['reviewers'] for o in options if o['within_budget']], ['alone'])
        self.assertTrue(all(o['within_budget'] == (o['upper_tokens'] <= 2100000) for o in options))
        self.assertFalse(any('add_to_start' in o for o in options))

    def test_series_total_does_not_charge_for_delegation_on_solo_parts(self):
        seen = self.look('--only', 'src', '--lines', 800, '--budget', 320000)
        self.assertEqual(len(seen['options']), 1)
        self.assertEqual(seen['options'][0]['reviewers'], 'alone')
        self.assertIn('480k-900k tokens', seen['more_than_one_review']['all_together'])
        self.assertTrue(all('solo' in row for row in seen['more_than_one_review']['in_this_order']))

    def test_secret_options_are_refused_before_running(self):
        self.start('alone', '--tests')
        marker = self.base / 'unexpected'
        for args in [('--api-key', 'dummyvalue'), ('--password=dummyvalue',), ('--github-token', 'dummyvalue')]:
            trial = run('run_tests.py', self.draft, '--root', self.root, '--', sys.executable, '-c',
                        f'open({str(marker)!r}, "w")', *args)
            self.assertNotIn('dummyvalue', trial.stdout + trial.stderr)
            self.assertFalse(marker.exists())
        self.assertFalse(list(self.work.glob('run-*.json')))
