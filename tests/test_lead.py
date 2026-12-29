"""A whole review with the real commands: look, start, reviewers, verdicts, summary, report."""
import json
from pathlib import Path
import re
import time

from helpers import ProjectCase, run
import lead
from decide import apply, groups, wrong_verdicts
from _review_common import load_json

PAD = '\n# note'


class LeadCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.put('README.md', 'A shop.\n')
        self.put('src/cart.py', 'def add_item(cart, item):\n    cart.append(item)\n    return len(cart)\n\n\ndef total_price(cart):\n    return sum(i.price for i in cart)\n' + PAD * 700)
        self.put('src/pay.py', 'from cart import total_price\n\n\ndef pay_now(cart, card):\n    amount = total_price(cart)\n    card.charge(amount)\n    cart.clear()\n' + PAD * 700)
        self.put('src/save.py', 'def save_cart(cart, path):\n    with open(path, "w") as out:\n        out.write(str(cart))\n' + PAD * 700)
        self.put('tests/test_cart.py', 'from cart import add_item\n' + PAD * 40)

    def lead(self, command, *args, code=0):
        shown = run('lead.py', command, *args)
        self.assertEqual(shown.returncode, code, shown.stdout + shown.stderr)
        return shown.stdout

    def first(self, out):
        return json.JSONDecoder().raw_decode(out)[0]

    def start(self, reviewers, *extra):
        out = self.lead('start', self.root, '--model', 'm', '--language', 'en', '--output-dir', self.out, '--reviewers', reviewers, *extra)
        self.draft = Path(self.first(out)['draft'])
        self.work = self.draft.with_suffix('.work')
        return out

    def next(self, *args, code=0):
        return self.lead('next', self.draft, '--seconds', 0, *args, code=code)

    def desk(self, worker):
        shown = run('reviewer.py', self.work, worker)
        self.assertEqual(shown.returncode, 0, shown.stdout + shown.stderr)
        return shown.stdout

    def review(self, worker, notes, findings, dropped=(), step=None, **extra):
        """What a reviewer does, with the real tool."""
        step = step or (lambda: self.desk(worker))
        while 'Every page is out' not in step():
            pass
        (self.work / f'notes-{worker}-01.txt').write_text('\n'.join(notes) + '\n', encoding='utf-8', newline='\n')
        while 'Write `' not in step():
            pass
        (self.work / f'result-{worker}.json').write_text(json.dumps({'findings': list(findings), 'dropped': list(dropped), 'limitations': [], **extra}), encoding='utf-8', newline='\n')
        return step()

    def finding(self, note, title, at, anchor, priority='P2', **extra):
        return {'notes': [note], 'title': title, 'priority': priority, 'at': [at], 'anchor': anchor, 'condition': 'The card is declined', 'impact': 'The order is lost', 'recommendation': 'Clear the cart last', 'why': 'The error skips the rest', 'against': 'none', **extra}

    def verdicts(self, *lines):
        (self.work / 'verdicts-01.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')

    def summary(self, **words):
        (self.work / 'summary.json').write_text(json.dumps({'summary': 'Fix the charge first.', 'scope_review': 'Tests were not read.', **words}), encoding='utf-8', newline='\n')

    flows = [{'expected': 'paying charges once', 'basis': 'README', 'condition': 'tap', 'result': 'charged', 'at': ['src/pay.py:4-7']}]


class LookTests(LeadCase):
    def test_lead_reopens_exact_text_and_never_folds_another_readers_lines(self):
        self.start('2', '--approval', 'two please')
        self.desk('w1')
        item = load_json(self.work / 'pages-w1.json')['pages'][0][0]
        place = f'{item[0]}:{item[1]}-{item[2]}'
        first = self.next('--show', place)
        self.assertNotIn('[seen]', first)
        self.assertIn('[seen]', self.next('--show', place))
        self.assertEqual(first, self.next('--expand', place))

    def test_look_creates_nothing_and_names_the_next_command(self):
        out = self.lead('look', self.root, '--model', 'Some Model 5.6', '--language', 'ko', '--output-dir', self.out)
        seen = self.first(out)
        self.assertFalse(self.out.exists())
        self.assertEqual((seen['read_line_by_line'], set(seen['not_read_line_by_line'])), ('3 files, 2,120 lines', {'test', 'text'}))
        self.assertIn('README.md', seen['read_first'])
        self.assertIn(f"lead.py start {self.root.as_posix()} --model some-model-5.6 --language ko --output-dir {self.out.as_posix()} --reviewers", seen['start'])
        self.assertIn('question tool', out)
        self.assertIn('request_user_input_async', out)  # 2026-12-27: Codex went on alone, because this tool does not wait
        self.assertIn('not even a review of your own', out)
        self.assertIn({'reviewers': 'alone', 'what': 'no agents: you read all 2,120 lines yourself', 'cost': '200k-380k tokens'}, seen['options'])

    def test_look_offers_to_leave_out_what_only_the_developers_run(self):
        self.put('scripts/release.py', 'print("release")\n' + PAD * 500)
        self.put('lib/scripts/kept.py', 'print("kept")\n' + PAD * 20)
        look = lambda *more: self.lead('look', self.root, '--model', 'm', '--language', 'en', *more)
        text = look()
        seen = self.first(text)['probably_not_the_product']
        self.assertEqual((seen['folders'], seen['add_to_start']), ('scripts', '--exclude ./scripts'))
        self.assertIn('offer leaving those folders out', text)
        after = look('--exclude', './scripts')
        self.assertNotIn('probably_not_the_product', after)
        self.assertIn('4 files', self.first(after)['read_line_by_line'])  # only that path: lib/scripts stays
        self.start('alone', '--exclude', './scripts')
        self.review('lead', [], [], step=self.next, flows=self.flows)
        self.next()
        self.summary()
        self.next()
        self.assertIn('- Not reviewed, as asked: `scripts`', self.draft.with_suffix('.md').read_text(encoding='utf-8'))

    def test_a_change(self):
        self.commit()
        self.put('src/save.py', 'def save_cart(cart, path):\n    pass\n')
        seen = self.first(self.lead('look', self.root, '--model', 'm', '--language', 'en', '--base', 'main'))
        self.assertEqual((seen['change']['files'], seen['read_line_by_line']), (1, '1 files, 2 lines'))
        out = self.start('alone', '--base', 'main')
        self.assertIn('pass', self.next())
        self.assertIn('1 files', self.first(out)['status'] and f"{self.first(out)['files']} files")


class AloneTests(LeadCase):
    def test_the_whole_way(self):
        out = self.start('alone', '--about', 'a small shop', '--focus', 'paying')
        for words in ('lead.py next', 'Python: shared mutable defaults', 'cares most about this: paying'):
            self.assertIn(words, out)
        asked = self.review('lead', ['src/pay.py:6-7 | charge fails after the cart is gone', 'src/save.py:2 | half written file', 'src/cart.py:2 | twice'],
                           [self.finding(1, 'The cart is cleared even if the charge fails', 'src/pay.py:6-7', 'card.charge(amount)'), self.finding(2, 'A full disk leaves half a file', 'src/save.py:2-3', 'open(path, "w")', 'P3')],
                           [{'note': 3, 'settled_at': 'src/cart.py:1', 'because': 'that is what adding means'}], step=self.next, flows=self.flows)
        for words in ('Assume that each one is wrong', '=== candidate', '[lead-1] P2', '[lead-2] P3', '6\t    card.charge(amount)'):  # nobody else will look at them
            self.assertIn(words, asked)
        self.assertNotIn('You did not write these findings', asked)
        self.verdicts('lead-1 keep')
        self.assertIn('[lead-2] P3', self.next())  # every one needs a verdict, also a minor one
        self.verdicts('lead-1 keep', 'lead-2 keep')
        asked = self.next()
        self.assertIn('P2 lead-1 · The cart is cleared', asked)
        self.assertIn('Suspicions noted on the way: 3. Problems in this report: 2.', asked)
        self.assertIn('All 2,120 lines of code in 3 files were printed', asked)  # what the report says by itself, so that it is not said twice
        self.summary()
        end = self.first(self.next())
        self.assertEqual((end['status'], end['accepted'], end['read'], end['counted_only']), ('complete', {'P2': 1, 'P3': 1}, '2,120 of 2,120 lines in 3 files', {'text': 1, 'test': 1}))
        report = Path(end['report']).read_text(encoding='utf-8')
        for words in ('Fix the charge first.', '`src/pay.py:6-7`', 'Nobody else checked it', 'Suspicions noted on the way: 3', 'tests 1'):
            self.assertIn(words, report)
        self.assertIn('that is what adding means', Path(end['report'].replace('.md', '-evidence.md')).read_text(encoding='utf-8'))
        self.assertEqual(self.first(self.next())['report'], end['report'])  # the same report, not another copy
        self.assertEqual(run('validate_report.py', end['report'], '--root', self.root).returncode, 0)
        self.summary(summary='Changed.')
        self.assertIn('-r02', self.first(self.next())['report'])


    def test_an_own_finding_can_be_dropped_with_a_line(self):
        self.start('alone')
        self.review('lead', ['src/pay.py:6 | charge twice'], [self.finding(1, 'Double charge', 'src/pay.py:6', 'card.charge(amount)')], step=self.next, flows=self.flows)
        self.verdicts('lead-1 drop | I no longer believe it')
        self.assertIn('drop needs the line', self.next())
        self.verdicts('lead-1 drop | tests/test_cart.py:1 calls it once')  # in the project, but never printed
        self.assertIn('drop needs the line', self.next())
        self.verdicts('lead-1 drop | src/pay.py:7 empties the cart, so a second call charges nothing')
        self.assertIn('summary.json', self.next())
        self.summary()
        end = self.first(self.next())
        self.assertEqual((end['status'], end['accepted']), ('complete', {}))  # there was a suspicion, and a line settled it
        self.assertIn('Candidates that did not hold', Path(end['report'].replace('.md', '-details.md')).read_text(encoding='utf-8'))
        self.assertEqual(run('validate_report.py', end['report'], '--root', self.root).returncode, 0)
        data = load_json(end['data'])
        data['findings'][0]['reason'] = ''
        self.assertIn('needs a reason', str(lead.check_data(data, self.out, self.root)['errors']))

    def test_a_review_without_a_note_or_finding_is_not_called_complete(self):
        self.start('alone')
        self.assertIn('Suspicions noted on the way: 0. Problems in this report: 0.', self.review('lead', [], [], step=self.next, flows=self.flows))
        self.summary()
        out = self.next()
        end = self.first(out)
        self.assertEqual(end['status'], 'unconfirmed')
        self.assertIn('do not call the code free of problems', out)
        page = Path(end['report']).read_text(encoding='utf-8')
        self.assertIn('**Needs a second look** · No problems found', page)
        self.assertIn('cannot tell clean code from code that was not looked at closely', page)
        for words in ('**Complete', 'Complete means'):
            self.assertNotIn(words, page)
        checked = run('validate_report.py', end['report'], '--root', self.root)
        self.assertEqual((checked.returncode, self.first(checked.stdout)['unconfirmed']), (0, True))
        data = load_json(end['data'])
        data['team'][0]['notes'] = 'many'
        self.assertIn('do not match', str(lead.check_data(data, self.out, self.root)['errors']))

    def test_a_finding_without_content_is_refused(self):
        self.start('alone')
        fake = self.finding(1, 'Money is lost', 'src/pay.py:6', 'card.charge(amount)', 'P1', why='TODO', impact='x')
        said = self.review('lead', ['src/pay.py:6 | charge twice'], [fake], step=self.next, flows=self.flows)
        self.assertIn('lead finding 1: impact, why: write what happens in a sentence', said)
        self.assertFalse((self.work / 'worker-lead.json').exists())


class TeamTests(LeadCase):
    def parallel(self):
        out = self.start('2', '--approval', 'two please', '--concurrency', '1')
        seen = self.first(out)
        self.assertEqual([one['name'] for one in seen['start_now']], ['w1'])
        self.assertIn('/brief-w1.md', seen['start_now'][0]['prompt'])
        waiting = self.first(self.next())
        self.assertEqual((waiting['status'], waiting['working']['w1'], waiting['working']['w2']), ('waiting', 'handed out, not begun', 'waits for a free place'))

    def test_reviewers_verdicts_and_report(self):
        self.parallel()
        self.review('w1', ['src/pay.py:6-7 | charge fails', 'src/cart.py:2 | same item twice'],
                    [self.finding(1, 'The cart is cleared even if the charge fails', 'src/pay.py:6-7', 'card.charge(amount)'), self.finding(2, 'Items can be there twice', 'src/cart.py:2', 'cart.append(item)', 'P3')], flows=self.flows)
        self.assertEqual([one['name'] for one in self.first(self.next())['start_now']], ['w2'])  # the free place goes to the next one
        self.desk('w2')
        self.assertIn('pages', self.first(self.next())['working']['w2'])
        self.review('w2', ['src/save.py:2 | half', 'src/save.py:3 | text'], [self.finding(1, 'Half a file', 'src/save.py:2-3', 'open(path, "w")'), self.finding(2, 'Not readable again', 'src/save.py:3', 'str(cart)')], flows=self.flows)
        page = self.next()
        self.assertIn('read them as a doubter', page)
        self.assertEqual((page.count('=== candidate'), page.count('=== maybe one problem')), (2, 1))
        self.assertIn('6\t    card.charge(amount)', page)
        self.assertLess(page.index('The cart is cleared'), page.index('Items can be there twice'))  # minor ones come last, and with less source around them
        self.assertNotIn('6\tdef total_price', page)
        file = Path(re.search(r'`(\S+verdicts-01\.txt)`', page)[1])
        file.write_text('w1-1 keep\nw2-1 drop | I do not believe it\nw2-2 same w2-1\nw9-1 keep\n', encoding='utf-8', newline='\n')
        again = self.next()
        for words in ('w2-1: drop needs the line', 'there is no w9-1', 'verdicts-02.txt', 'Items can be there twice'):  # w1-2 has no verdict yet
            self.assertIn(words, again)
        self.assertNotIn('The cart is cleared', again)  # w1-1 has its verdict and is not asked again
        self.assertNotIn('there is no w9-1', self.next())  # said once
        file.write_text('- `w1-1` keep P1 | money\nw1-2 keep\nw2-1 check: fill the disk and save\nw2-2 same w2-1\n', encoding='utf-8', newline='\n')
        asked = self.next()
        for words in ('P1 w1-1', 'Open questions:', 'also found by w2', 'P3 w1-2 · Items can be there twice'):
            self.assertIn(words, asked)
        (self.work / 'summary.json').write_text('{"summary": ', encoding='utf-8', newline='\n')
        self.assertIn('not valid JSON', self.next())
        self.summary(limitations=['Not run.'])
        end = self.first(self.next())
        self.assertEqual((end['status'], end['accepted'], end['open_questions']), ('complete', {'P1': 1, 'P3': 1}, 1))
        data = load_json(end['data'])
        self.assertEqual((data['mode'], data['approval']['agents'], data['approval']['record'], [t['worker'] for t in data['team']]), ('fanout', 2, 'two please', ['w1', 'w2']))
        found = {f['id']: f for f in data['findings']}
        self.assertEqual(found['w1-1']['reason'], 'money')
        self.assertEqual((found['w2-1']['next_check'], found['w2-1']['also_found'][0]['id']), ('fill the disk and save', 'w2-2'))
        self.assertNotIn('w2-2', found)
        self.assertIn('The lead judged every finding next to its source code', Path(end['report']).read_text(encoding='utf-8'))

    def test_a_lost_reviewer(self):
        for name, more in (('cart', 9_000), ('pay', 4_000), ('save', 4_000)):  # the largest file goes to the first reviewer, the others stay together
            self.put(f'src/{name}.py', (self.root / f'src/{name}.py').read_text(encoding='utf-8') + PAD * more)
        self.parallel()
        state = load_json(self.work / 'lead.json')
        state['told']['w1'] = time.time() - lead.LATE - 5
        (self.work / 'lead.json').write_text(json.dumps(state), encoding='utf-8', newline='\n')
        out = self.next()
        self.assertEqual(self.first(out)['stalled'], ['w1'])
        self.assertIn('--again NAME', out)
        self.next('--without', 'nobody', code=2)
        self.assertEqual([one['name'] for one in self.first(self.next('--without', 'w1', '--why', 'The agent was gone.'))['start_now']], ['w2'])
        mine = [f['file'] for f in load_json(self.work / 'assign-w2.json')['files']]
        self.assertEqual(sorted(mine), ['src/pay.py', 'src/save.py'])
        self.review('w2', ['src/save.py:2 | half'], [self.finding(1, 'Half a file', 'src/save.py:2-3', 'open(path, "w")', 'P3')], flows=[{**self.flows[0], 'at': ['src/save.py:1-3']}])
        self.next()
        (self.work / 'verdicts-01.txt').write_text('w2-1 drop | the comment above says that a cart may be written in parts\n', encoding='utf-8', newline='\n')  # a minor one needs a reason, not a line
        self.next()
        self.summary()
        end = self.first(self.next())
        self.assertEqual((end['status'], len(end['not_read'])), ('partial', 1))
        self.assertIn('The agent was gone.', load_json(end['data'])['limitations'][0])

    def test_a_new_agent_takes_over(self):
        self.put('src/cart.py', (self.root / 'src/cart.py').read_text(encoding='utf-8') + PAD * 9_000)
        self.parallel()
        pages = len(load_json(self.work / 'assign-w1.json')['files']) and [self.desk('w1') for _ in range(3)]
        self.assertIn('=== end of page 3', pages[2])
        (self.work / 'notes-w1-01.txt').write_text('src/cart.py:2 | twice\n', encoding='utf-8', newline='\n')  # of the three pages that were printed, only one left a trace
        out = self.first(self.next('--again', 'w1'))
        self.assertEqual((out['open_again'], [one['name'] for one in out['start_now']]), ('2 pages', ['w1']))
        self.assertIn('=== end of page 2', self.desk('w1'))
        self.next('--again', 'w1', '--without', 'nobody', code=2)

    def test_a_verdict_is_only_good_for_the_text_the_lead_read(self):
        self.parallel()
        self.review('w1', ['src/pay.py:6-7 | charge fails'], [self.finding(1, 'The cart is cleared', 'src/pay.py:6-7', 'card.charge(amount)')], flows=self.flows)
        self.next()
        self.review('w2', ['src/save.py:2 | half'], [self.finding(1, 'Half a file', 'src/save.py:2-3', 'open(path, "w")', 'P3')], flows=self.flows)
        (self.work / 'verdicts-01.txt').write_text('w1-1 keep\nw2-1 keep\n', encoding='utf-8', newline='\n')
        self.assertIn('Accepted:', self.next())
        path = self.work / 'result-w1.json'
        path.write_text(path.read_text(encoding='utf-8').replace('The cart is cleared', 'Something else'))
        self.desk('w1')
        again = self.next()
        self.assertIn('w1-1: its reviewer changed this finding after your verdict', again)
        self.assertIn('Something else', again)
        (self.work / 'verdicts-02.txt').write_text('w1-1 keep P3 | small\n', encoding='utf-8', newline='\n')
        self.assertIn('P3 w1-1 · Something else', self.next())

    def test_a_reason_may_name_any_path(self):
        self.put('app/[id]/my page.py', 'x = 1\n' * 9)
        self.start('alone')
        while 'Every page is out' not in self.next():
            pass
        judge = lead.Lead(self.draft)
        for text, yes in (('app/[id]/my page.py:3 returns first', True), ('see (src/cart.py:2)', True), ('cart.py:2-3 returns', True), ('app/[id]/my page.py:10', False), ('nothing.py:1', False), ('no place', False)):
            self.assertEqual(judge.cites(text), yes, text)

    def test_serious_drop_needs_the_leads_own_read_and_is_rechecked(self):
        self.parallel()
        self.review('w1', ['src/pay.py:6 | charge twice'],
                    [self.finding(1, 'Double charge', 'src/pay.py:6', 'card.charge(amount)')], flows=self.flows)
        self.next()
        self.review('w2', [], [], flows=self.flows)
        self.assertIn('=== candidate', self.next())
        path = self.work / 'verdicts-01.txt'
        path.write_text('w1-1 drop | src/cart.py:1-3 updates the same cart\n', encoding='utf-8', newline='\n')
        self.assertIn('drop needs the line', self.next())
        self.next('--show', 'src/cart.py:1-2')
        self.assertIn('drop needs the line', self.next())
        self.next('--show', 'src/cart.py:3')
        self.assertIn('summary.json', self.next())
        self.summary()
        end = self.first(self.next())
        self.assertEqual(end['status'], 'complete')
        data = load_json(end['data'])
        data['findings'][0]['reason'] = 'src/cart.py:99 protects this path'
        self.assertIn('no line printed', str(lead.check_data(data, self.out, self.root)['errors']))

    def test_wrong_calls(self):
        common = ('start', self.root, '--model', 'm', '--language', 'en', '--output-dir', self.out)
        self.assertIn('up to 5', self.lead(*common, '--reviewers', 6, '--approval', 'x', code=2))
        self.assertIn('--approval', self.lead(*common, '--reviewers', 2, code=2))
        self.lead(*common, '--reviewers', 'some', code=2)
        self.assertFalse(self.out.exists())
        self.start('alone')
        self.lead('next', self.draft.with_suffix('.manifest.json'), code=2)
        self.next('--without', 'w1', code=2)
        self.next('--seconds', 9_999, code=2)
        self.lead(*common, '--reviewers', 2, '--approval', 'x', '--concurrency', 0, code=2)

    def test_only_a_folder(self):
        self.put('web/page.js', 'export function show() {}\n')
        out = self.start('alone', '--only', 'web')
        self.assertEqual(self.first(out)['files'], 1)
        self.assertIn('Only web', load_json(self.draft)['scope_note'])
        self.assertIn('src/cart.py (outside):1: def add_item', self.next('--find', 'def add_item'))


class VerdictTests(ProjectCase):
    def candidates(self):
        def one(name, line, priority='P2'):
            return {'id': name, 'worker': name[:2], 'title': name, 'priority': priority, 'status': 'accepted', 'evidence': [{'file': 'a.py', 'start': line, 'end': line}]}
        return [one('w1-1', 10), one('w2-1', 12, 'P3'), one('w3-1', 80, 'P1')]

    def test_findings_at_the_same_place_are_shown_together(self):
        self.assertEqual([[f['id'] for f in g] for g in groups(self.candidates())], [['w3-1'], ['w1-1', 'w2-1']])

    def test_wrong_verdicts_are_named(self):
        for bad, names in (({'w1-1': {'verdict': 'drop'}}, {'w1-1'}), ({'w1-1': {'verdict': 'same', 'as': 'w1-1'}}, {'w1-1'}), ({'w1-1': {'verdict': 'same', 'as': 'nope'}}, {'w1-1'}),
                           ({'w1-1': {'verdict': 'keep', 'priority': 'P1'}}, {'w1-1'}), ({'w1-1': {'verdict': 'keep'}, 'w2-1': {'verdict': 'check'}}, {'w2-1'}),
                           ({'w2-1': {'verdict': 'same', 'as': 'w1-1'}, 'w1-1': {'verdict': 'drop', 'reason': 'x'}}, {'w2-1'})):
            self.assertEqual(set(wrong_verdicts(self.candidates(), bad)), names, bad)

    def test_verdicts_are_applied(self):
        good = {'w1-1': {'verdict': 'keep', 'priority': 'P3', 'reason': 'small effect'}, 'w2-1': {'verdict': 'same', 'as': 'w1-1'}, 'w3-1': {'verdict': 'drop', 'reason': 'guarded'}}
        self.assertEqual(wrong_verdicts(self.candidates(), good), {})
        after = apply(self.candidates(), good)
        found = {f['id']: f for f in after}
        self.assertEqual((set(found), found['w1-1']['priority'], found['w1-1']['also_found'][0]['id'], len(found['w1-1']['evidence'])), ({'w1-1', 'w3-1'}, 'P3', 'w2-1', 2))
        self.assertEqual((found['w3-1']['status'], found['w3-1']['reason']), ('rejected', 'guarded'))
