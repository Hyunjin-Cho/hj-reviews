"""Checks that distinguish reading, tracing a feature and actually running tests."""
import json
from pathlib import Path
import shutil
import sys

from helpers import run
from test_lead import LeadCase
from test_scouted_review import ScoutedCase, trace
from _review_common import load_json


class QualityTests(LeadCase):
    def test_placeholders_in_every_report_language(self):
        from quality import thin
        for answer in ('ok', 'Q1: OK', 'ＦＩＮＥ', '문제 없습니다.', '問題なし', '没问题', '沒問題'):
            self.assertTrue(thin(answer), answer)
        self.assertFalse(thin('If charging raises, the next line never clears the cart.'))

    def test_preview_can_skip_allocating_scout(self):
        self.put('src/large.py', 'print(1)\n' * 5000)
        seen = self.first(self.lead('look', self.root, '--model', 'm', '--language', 'ko', '--output-dir', self.out))
        self.assertEqual(seen['status'], 'preview')
        self.assertFalse(self.out.exists())
        self.assertIn('--scout', seen['scout_option']['command'])
        self.assertIn('tokens', seen['scout_option']['cost'])

    def test_no_early_scout_for_short_files(self):
        for f in range(100):
            self.put(f'lib/module{f}.py', f'print({f})\n' * 10)
        seen = self.first(self.lead('look', self.root, '--model', 'm', '--language', 'ko', '--output-dir', self.out))
        self.assertEqual(seen['status'], 'preview')
        self.assertNotIn('scout_option', seen)


class AnswerTests(ScoutedCase):
    def test_placeholder_answers_are_refused(self):
        self.begin('alone')
        answers = [dict(q=n, answer='OK', at='src/cart.py:17') for n in range(1, 9)]
        said = self.review('lead', [], [], step=self.next, answers=answers, flows=[trace()])
        self.assertIn('not accepted', said)
        self.assertIn('repeated', said)
        self.assertIn('comment', said)
        self.assertFalse((self.work / 'worker-lead.json').exists())

    def test_scout_requires_source_and_refuses_stale_projects(self):
        self.scouting()
        self.desk_of_scout()
        self.draw()
        other = self.base / 'second'
        shutil.copytree(self.root, other)
        self.assertIn('other code', self.lead('look', other, *self.scope[1:], '--map', self.folder, code=2))
        self.put('src/cart.py', 'def new_function():\n    return 0\n')
        self.assertIn('other code', self.lead('look', *self.scope, '--map', self.folder, code=2))
        self.assertIn('other code', self.lead('start', *self.scope, '--map', self.folder, '--reviewers', 'alone', code=2))

    def test_high_risk_needs_recovery_and_evidence_from_the_reader(self):
        self.begin('alone')
        answers = self.answers()
        self.assertIn('Missing feature trace: Paying', self.review('lead', [], [], step=self.next, answers=answers))
        path = self.work / 'result-lead.json'
        data = load_json(path)
        data.update(flows=[{**trace(), 'recovery': 'OK'}])
        data['answers'][0].update(at='tests/test_cart.py:1', via='The test calls the cart code')
        path.write_text(json.dumps(data), encoding='utf-8', newline='\n')
        said = self.next()
        self.assertIn('describe recovery', said)
        self.assertIn('not printed for this reviewer', said)
        data['answers'][0] = answers[0]
        data['flows'] = [trace()]
        path.write_text(json.dumps(data), encoding='utf-8', newline='\n')
        self.assertIn('summary.json', self.next())
        self.summary()
        end = self.first(self.next())
        self.assertEqual(end['status'], 'unconfirmed')  # answers and a trace, but not one suspicion
        saved = load_json(end['data'])
        self.assertIn('Cart stays intact', Path(end['report']).with_name(Path(end['report']).stem + '-details.md').read_text(encoding='utf-8'))
        from validate_report import check_data
        saved['answers'].pop()
        self.assertIn('unanswered', str(check_data(saved, self.out, self.root)['errors']))

    def test_scout_allowance_and_resume(self):
        self.scouting('--budget', 2_000_000, '--deep', '--tests')
        self.assertIn('--deep --tests --budget 2000000', self.said)
        self.draw()
        with_map = self.first(self.choices('--budget', 2_000_000, '--deep', '--tests'))
        self.assertIsNotNone(with_map['estimates']['scout_included'])
        self.assertIn('--deep --tests --budget 2000000', with_map['start'])
        self.assertIn('exceeds', self.lead('start', *self.scope, '--reviewers', 'alone', '--map', self.folder,
                                          '--budget', 700000, code=2))
        self.start('alone', '--budget', 700000, '--no-scout')


class BudgetTests(LeadCase):
    def test_budget_blocks_creation_and_flags_are_carried_forward(self):
        scope = (self.root, '--model', 'm', '--language', 'en', '--output-dir', self.out, '--tests', '--deep')
        said = self.first(self.lead('look', *scope, '--budget', 380000))
        self.assertIn('--deep --tests --budget 380000', said['start'])
        self.assertEqual([x['reviewers'] for x in said['options'] if x['within_budget']], ['alone'])
        self.assertIn('exceeds', self.lead('start', *scope, '--budget', 1000, '--reviewers', 'alone', code=2))
        self.assertFalse(self.out.exists())
        self.start('alone', '--budget', 380000)

    def test_deep_without_a_scout(self):
        self.start('alone', '--deep')
        self.assertIn('Missing feature trace', self.review('lead', [], [], step=self.next, flows=self.flows))
        path = self.work / 'result-lead.json'
        path.write_text(json.dumps({'flows': [{**trace(), 'at': ['src/pay.py:5-7']}]}), encoding='utf-8', newline='\n')
        self.assertIn('both sides', self.next())
        path.write_text(json.dumps({'flows': [trace()]}), encoding='utf-8', newline='\n')
        self.assertIn('summary.json', self.next())
        self.summary()
        self.assertEqual(self.first(self.next())['status'], 'unconfirmed')

    def test_solo_requires_all_named_features(self):
        self.start('alone', '--feature', 'Paying', '--feature', 'Cart')
        missing = self.review('lead', [], [], step=self.next, flows=[trace()])
        self.assertIn('Missing feature trace: Cart', missing)
        path = self.work / 'result-lead.json'
        cart = {**trace(), 'feature': 'Cart'}
        path.write_text(json.dumps({'flows': [trace(), cart]}), encoding='utf-8', newline='\n')
        self.assertIn('repeated trace', self.next())
        cart.update(expected='Cart size changes', condition='Add one item', result='Length increases',
                    failure='Append throws', recovery='No new count is returned', tests='No test of a failed append',
                    boundary='The cart crosses by reference', at=['src/cart.py:1-3'], local='One list operation returns its length')
        path.write_text(json.dumps({'flows': [trace(), cart]}), encoding='utf-8', newline='\n')
        self.assertIn('summary.json', self.next())
        self.summary()
        self.assertEqual(self.first(self.next())['status'], 'unconfirmed')


class ExecutionTests(LeadCase):
    def prepare(self, statement='self.assertTrue(True)', *flags):
        self.put('test_checkout.py', 'import unittest\nclass TestCheckout(unittest.TestCase):\n    def test_payment(self):\n        ' + statement + '\n')
        self.start('alone', *flags)
        settled = {'note': 1, 'settled_at': 'src/cart.py:3', 'because': 'The caller gets the new length'}
        return self.review('lead', ['src/cart.py:2 | nothing comes back'], [], [settled], step=self.next, flows=self.flows)

    def execute(self, *command, timeout=10, root=None):
        return run('run_tests.py', self.draft, '--root', root or self.root, '--timeout', timeout, '--',
                   sys.executable, '-B', *(command or ('-m', 'unittest', 'test_checkout')))

    def test_opt_in_required_and_no_free_text_success(self):
        self.prepare()
        marker = self.base / 'not-run'
        result = self.execute('-c', f'open({str(marker)!r}, "w")')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(marker.exists())
        self.summary(checks=[dict(command='true', outcome='pass', result='ok')])
        self.assertIn('Remove checks', self.next())

    def test_count_requires_real_cases(self):
        from run_tests import test_count
        for report, expected in [('Ran 3 tests in 0.1s\nOK (skipped=3)', 0), ('OK', 0), ('2 passed in 5.0s', 2),
                                 ('Executed 5 tests, with 0 failures (0 unexpected)', 5), ('# pass 4', 4),
                                 ('Test run with 12 tests passed after 0.004 seconds.', 12)]:
            self.assertEqual(test_count(report), expected, report)

    def test_changed_code_refuses_execution_before_it_can_touch_anything(self):
        self.prepare('self.assertTrue(True)', '--tests')
        self.put('src/pay.py', 'print("changed")\n')
        marker = self.base / 'unexpected'
        attempt = self.execute('-c', f'open({str(marker)!r}, "w")')
        self.assertIn('differs', attempt.stderr)
        self.assertFalse(marker.exists())

    def test_run_is_bound_to_target_and_report(self):
        self.assertIn('run_tests.py', self.prepare('self.assertTrue(True)', '--tests'))
        self.assertNotEqual(self.execute(root=self.base).returncode, 0)
        self.summary()
        partial = self.first(self.next())
        self.assertEqual(partial['status'], 'partial')
        result = self.execute()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        end = self.first(self.next())
        self.assertEqual((end['status'], end['tests']), ('complete', ['pass']))
        self.assertEqual(run('validate_report.py', end['report'], '--root', self.root).returncode, 0)
        self.assertEqual(run('validate_report.py', partial['report'], '--root', self.root).returncode, 0)
        saved = load_json(end['data'])
        saved['checks'][0]['outcome'] = 'fail'
        from validate_report import check_data
        self.assertIn('execution receipts', str(check_data(saved, self.out, self.root)['errors']))

    def test_failure_no_tests_and_timeout_are_visible(self):
        self.prepare('self.fail("this text must stay out of the report")', '--tests')
        self.assertEqual(self.execute().returncode, 1)
        self.assertEqual(self.execute('-m', 'unittest', 'discover', '-p', 'nothing*.py').returncode, 2)
        self.assertEqual(self.execute('-c', 'import time; time.sleep(10)', timeout=1).returncode, 2)
        self.summary()
        end = self.first(self.next())
        self.assertEqual((end['status'], end['tests']), ('partial', ['fail', 'blocked', 'blocked']))
        self.assertNotIn('this text must stay out', Path(end['data']).read_text(encoding='utf-8'))
        self.assertIn('Failed', Path(end['report']).read_text(encoding='utf-8'))
