"""The start logo in the Antigravity IDE: one picture for each skill, nothing in the CLI, and it never gets in the way."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'agy_logo.py'
spec = importlib.util.spec_from_file_location('agy_logo', HOOK)
agy_logo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agy_logo)


class AntigravityLogoTests(unittest.TestCase):
    def event(self, said, **changed):
        return {'invocationNum': 0, 'lastUserInput': said, 'conversationId': 'c1', 'transcriptPath': '/home/me/.gemini/antigravity/brain/c1/transcript.jsonl', **changed}

    def test_each_skill_shows_its_own_picture(self):
        version = json.loads((ROOT / '.antigravity-plugin/plugin.json').read_text(encoding='utf-8'))['version']
        for said, name in (('/hj-review', 'hj-review'), ('hj-review look at this', 'hj-review'), ('please /hj-review-ultra', 'hj-review-ultra')):
            shown = agy_logo.logo(self.event(said))
            self.assertTrue(shown.startswith(f'**HJ REVIEW v{version}** · '), shown)
            self.assertEqual('ultra · ' in shown, name.endswith('ultra'))
            self.assertEqual(shown.count('!['), 1)
            address = urlparse(shown.rpartition('(')[2].rstrip(')'))
            self.assertEqual((address.scheme, unquote(address.path).rpartition('/')[2]), ('file', f'{name}.gif'))  # never hj-reviews.gif, which shows both
            self.assertEqual((ROOT / 'assets' / f'{name}.gif').read_bytes()[:6], b'GIF89a')

    def test_nothing_else_shows_it(self):
        for said in ('', 'review this', '/hj-review-notes', '/my-hj-review', 'read skills/hj-review/SKILL.md', '~/hj-review'):
            self.assertIsNone(agy_logo.logo(self.event(said)), said)
        for changed in ({'invocationNum': 1}, {'rootConversationId': 'c0'}):  # a later call of the model, a reviewer
            self.assertIsNone(agy_logo.logo(self.event('/hj-review', **changed)), changed)
        self.assertIsNotNone(agy_logo.logo(self.event('/hj-review', rootConversationId='c1')))

    def test_the_cli_shows_nothing(self):
        for path in ('/home/me/.gemini/antigravity-cli/brain/c1/transcript.jsonl', r'C:\Users\me\.gemini\antigravity-cli\brain\c1\transcript.jsonl'):
            self.assertIsNone(agy_logo.logo(self.event('/hj-review', transcriptPath=path)), path)
        self.assertIsNotNone(agy_logo.logo(self.event('/hj-review', transcriptPath='/home/me/.gemini/antigravity-ide/brain/c1/transcript.jsonl')))

    def test_it_never_stops_a_review(self):
        def run(text):
            done = subprocess.run([sys.executable, '-B', str(HOOK)], input=text, capture_output=True, text=True, encoding='utf-8', timeout=30)
            self.assertEqual((done.returncode, done.stderr), (0, ''))
            return json.loads(done.stdout)

        for text in ('', 'no json', '{}', '[]', '{"lastUserInput": "/hj-review"}', json.dumps(self.event(None)), json.dumps(self.event('hello'))):
            self.assertEqual(run(text), {}, text)
        step, = run(json.dumps(self.event('/hj-review \uc774 \ud504\ub85c\uc81d\ud2b8')))['injectSteps']
        self.assertEqual(step['systemMessage']['systemMessage'], '')  # the AI reads nothing of it
        self.assertIn('hj-review.gif', step['systemMessage']['metadata']['user_markdown'])

    def test_the_hook_file_starts_it(self):
        hook, = json.loads((ROOT / 'hooks.json').read_text(encoding='utf-8'))['hj-reviews-logo']['PreInvocation']
        self.assertEqual(hook['command'], 'python3 ./hooks/agy_logo.py')


if __name__ == '__main__':
    unittest.main()
