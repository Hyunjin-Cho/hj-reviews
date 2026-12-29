"""A whole review with a map: owners, other angles, questions, answers and the report. In a file of its own, because the files run side by side."""
import json
from pathlib import Path

from helpers import run
from _review_common import load_json
from test_scout import ScoutCase


def trace():
    return {'feature': 'Paying', 'expected': 'One charge per payment', 'basis': 'Cart checkout',
            'condition': 'Card accepts payment', 'result': 'Items are cleared after charging',
            'failure': 'Card raises an error', 'recovery': 'Cart stays intact for retry',
            'boundary': 'Total from cart is passed to the card', 'tests': 'Card error has no regression test',
            'at': ['src/pay.py:5-7', 'src/cart.py:6-7']}


class ScoutedCase(ScoutCase):
    def begin(self, reviewers=3):
        self.scouting()
        self.draw()
        return self.start(reviewers, '--approval', 'three', '--map', self.folder)

    def answers(self, worker='lead', bad=None):
        answers = []
        for part in load_json(self.work / f'assign-{worker}.json')['parts']:
            pair = {
                'Paying': [('pay.py:5', 'The amount is held only in a local variable'), ('pay.py:6', 'The card gets the amount with no UI callback')],
                'Saving': [('save.py:3', 'The file receives a string representation'), ('save.py:2', 'The path is opened for writing only')],
                'Cart': [('cart.py:2', 'Items are appended to the list in memory'), ('cart.py:3', 'Only the new size goes back to the caller')],
                'Pay, then save': [('pay.py:6', 'A raised charge error interrupts checkout'), ('pay.py:7', 'After success a second call finds an empty list')]
            }[part['name']]
            for file, text in pair:
                n = len(answers) + 1
                answers.append({'q': n, 'answer': text, 'at': 'src/' + file,
                                **({'finding': bad[n]} if bad and n in bad else {})})
        return answers


class WholeWayTests(ScoutedCase):
    def test_owners_views_answers_and_report(self):
        out = self.begin()
        self.assertIn('another angle: Pay, then save', out)
        given = {name: load_json(self.work / f'assign-{name}.json') for name in ('w1', 'w2', 'w3')}
        self.assertEqual([one['position'] for one in given.values()], ['own', 'own', 'view'])
        payer = next(name for name, one in given.items() if one['position'] == 'own' and any(part['name'] == 'Paying' for part in one['parts']))
        brief = (self.work / f'brief-{payer}.md').read_text(encoding='utf-8')
        for words in ('A shop.', '**Paying** (all of it, high risk)', 'What a bug here costs: Paying is lost'):
            self.assertIn(words, brief)
        self.assertNotIn('{', brief)
        self.assertLess(len(brief), 4_500)
        self.assertIn('come from another side: **Pay, then save**', (self.work / 'brief-w3.md').read_text(encoding='utf-8'))
        pages = [self.desk(payer) for _ in range(len(given[payer]['files']))]
        first = next(page for page in pages if '=== src/pay.py' in page)
        self.assertRegex(first, r'- q\d \(Paying\): Is Paying stored\?')
        if '=== src/cart.py' not in first:
            self.assertNotIn('(Cart)', first)  # only the questions about what is on the page
        answers = self.answers
        for name in given:
            bad = {1: 1} if name == payer else {}
            finding = [self.finding(1, 'The cart is cleared even if the charge fails', 'src/pay.py:6-7', 'card.charge(amount)')] if name == payer else []
            notes = ['src/pay.py:6-7 | charge fails'] if name == payer else []
            if name == payer:
                self.assertEqual(run('reviewer.py', self.work, name, '--show', 'src/cart.py:6-7').returncode, 0)
            missing = self.review(name, notes, finding, flows=[trace()] if name == payer else [], answers=answers(name, bad)[1:], limitations=['nothing'])
            self.assertIn('Questions without an answer: q1', missing)
            path = self.work / f'result-{name}.json'
            path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), 'answers': [{'q': 1, 'answer': 'x', 'at': 'nothing.py:1', 'finding': 9}]}))
            again = self.desk(name)
            self.assertIn('answer to q1: at must be a line', again)
            self.assertIn('there is no finding 9', again)
            path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), 'answers': answers(name, bad)}))
            self.assertIn('"status": "done"', self.desk(name))
        self.next()
        (self.work / 'verdicts-01.txt').write_text(f'{payer}-1 keep\n', encoding='utf-8', newline='\n')
        self.next()
        self.summary()
        end = self.first(self.next())
        self.assertEqual(end['status'], 'complete')
        data = load_json(end['data'])
        paying = next(one for one in data['features'] if one['name'] == 'Paying')
        self.assertEqual((paying['readers'], paying['findings'], paying['loc'], data['views'][0]['readers'], data['views'][0]['findings']), ([payer], [f'{payer}-1'], 2_508, ['w3'], []))
        self.assertEqual(len(data['answers']), sum(len(part['ask']) for one in given.values() for part in one['parts']))
        page, details = Path(end['report']).read_text(encoding='utf-8'), Path(end['report'].replace('.md', '-details.md')).read_text(encoding='utf-8')
        self.assertRegex(page, rf'\| \[Paying\]\(\S+#f1\) \(high risk\) \| 2,508 \| {payer} \| Major 1 \|')
        self.assertIn('From another angle: [Pay, then save]', page)
        self.assertIn('The amount is held only in a local variable (`src/pay.py:5`) → [Problem 1](#n1)' if given[payer]['parts'][0]['name'] == 'Paying' else 'Problem 1', details)
        self.assertEqual(details.count('A raised charge error interrupts checkout'), 1)
        self.assertEqual(run('validate_report.py', end['report'], '--root', self.root).returncode, 0)

    def test_alone_with_a_map(self):
        self.begin('alone')
        out = self.next()
        self.assertRegex(out, r'q\d \((Paying|Cart|Saving)\)')
        asked = load_json(self.work / 'assign-lead.json')
        self.assertEqual((asked['position'], len(asked['parts'])), ('all', 4))
        answers = self.answers(bad={8: 1})
        finding = self.finding(1, 'The cart is cleared even if the charge fails', 'src/pay.py:6-7', 'card.charge(amount)')
        said = []
        self.review('lead', ['src/pay.py:6-7 | charge fails'], [finding], step=lambda: said.append(self.next()) or said[-1], answers=answers, flows=[trace()])
        self.assertIn('Pay, then save: src/pay.py, src/save.py', '\n'.join(said))  # the way is named when the pages are done
        self.assertIn('=== candidate', said[-1])
        self.verdicts('lead-1 keep')
        self.next()
        self.summary()
        end = self.first(self.next())
        data = load_json(end['data'])
        self.assertEqual([one['readers'] for one in data['features']], [['lead']] * 3)
        self.assertEqual([(one['readers'], one['findings']) for one in data['views']], [(['lead'], ['lead-1'])])  # only what an answer about it names

    def test_the_next_review_of_a_series_uses_the_same_map(self):
        self.scouting()
        self.draw()
        self.start('alone', '--map', self.folder, '--lines', 2_600)
        self.review('lead', [], [], step=self.next, answers=self.answers())
        self.next()
        self.summary()
        report = self.first(self.next())['report']
        seen = self.first(self.lead('look', *self.scope, '--after', report))
        self.assertIn('--lines 2600', seen['start'])
        self.assertEqual(len(seen['features']), 1)
        seen = self.first(self.lead('look', *self.scope, '--after', report, '--lines', 6000))
        self.assertEqual((seen['status'], len(seen['features'])), ('preview', 2))
        self.start(2, '--after', report, '--lines', 6000, '--approval', 'x')
        self.assertTrue(load_json(self.work / 'assign-w1.json')['parts'])
