"""The start logo in Codex: it comes with a review in a terminal, fits into the window, and never gets in the way."""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks' / 'codex_logo.py'
spec = importlib.util.spec_from_file_location('codex_logo', HOOK)
codex_logo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(codex_logo)


class CodexLogoTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def event(self, prompt, program='codex-tui'):
        session = Path(self.folder.name) / 'session.jsonl'
        session.write_text(json.dumps({'type': 'session_meta', 'payload': {'originator': program}}) + '\n{}\n', encoding='utf-8')
        return {'hook_event_name': 'UserPromptSubmit', 'prompt': prompt, 'transcript_path': str(session)}

    def logo(self, prompt, program='codex-tui', environment=None, width=100):
        return codex_logo.logo(self.event(prompt, program), environment or {}, lambda: width)

    def test_only_a_review_shows_it(self):
        for prompt in ('$hj-review', '$hj-review look at this', 'please $hj-reviews:hj-review  go', '$hj-review-ultra', '($hj-review)'):
            self.assertIn('HJ REVIEW v', self.logo(prompt) or '', prompt)
        for prompt in ('', 'hj-review', '$hj-review-notes', '$my-hj-review', '$other:hj-review', '$hj-review:x', 'x$hj-review'):
            self.assertIsNone(self.logo(prompt), prompt)

    def test_it_shows_the_whole_version(self):
        version = json.loads((ROOT / '.codex-plugin/plugin.json').read_text(encoding='utf-8'))['version']
        self.assertIn(f'HJ REVIEW v{version} ', re.sub(r'\x1b\[[\d;]*m', '', self.logo('$hj-review')))  # 2026-12-29: v10.6 was shown as v10

    def test_only_a_terminal_gets_colors(self):
        for program in ('codex_vscode', 'Codex Desktop', 'codex_exec'):
            self.assertIsNone(self.logo('$hj-review', program), program)
        apple = {'TERM_PROGRAM': 'Apple_Terminal'}
        for environment, lines in (({'NO_COLOR': '1'}, 1), (apple, 1), ({**apple, 'COLORTERM': 'truecolor'}, 13), ({'TERM_PROGRAM': 'ghostty'}, 13)):
            self.assertEqual(len(self.logo('$hj-review', environment=environment).splitlines()), lines, environment)

    def test_it_fits_into_the_window(self):
        for width, columns in ((200, 72), (76, 72), (75, 40), (44, 40), (0, 40), (43, 0)):
            for prompt in ('$hj-review', '$hj-review-ultra'):
                first, *picture = re.sub(r'\x1b\[[\d;]*m', '', self.logo(prompt, width=width)).splitlines()
                self.assertEqual({len(line) for line in picture}, {columns} if columns else set(), width)
                self.assertEqual(len(picture), 12 if columns else 0)
                self.assertEqual('ultra' in first, prompt.endswith('ultra'))

    def test_the_narrowest_codex_window_counts(self):
        listed = 'ttys001  codex\n??       /opt/bin/codex\nttys002  /opt/bin/codex\nttys003  /bin/zsh\nttys004  codex-notes\n'
        sizes = {'/dev/ttys001': 120, '/dev/ttys002': 90}
        with (mock.patch.object(codex_logo.subprocess, 'run', return_value=mock.Mock(stdout=listed)), mock.patch.object(codex_logo.os, 'O_NOCTTY', 0, create=True),
              mock.patch.object(codex_logo.os, 'open', side_effect=lambda path, flags: sizes[path]), mock.patch.object(codex_logo.os, 'close'),
              mock.patch.object(codex_logo.os, 'get_terminal_size', side_effect=lambda window: mock.Mock(columns=window))):
            self.assertEqual(codex_logo.columns(), 90)
        with mock.patch.object(codex_logo.subprocess, 'run', side_effect=FileNotFoundError):
            self.assertEqual(codex_logo.columns(), 0)

    def test_every_pixel_has_a_color(self):
        pictures = json.loads((ROOT / 'hooks' / 'codex_logo.json').read_text(encoding='utf-8'))
        self.assertEqual(list(pictures), ['hj-review', 'hj-review-ultra'])
        for rows in (rows for sizes in pictures.values() for rows in sizes):
            self.assertEqual(len(rows), 24)
            self.assertTrue(all(re.fullmatch(r'([0-9a-f]{6})+', row) and len(row) == len(rows[0]) for row in rows))
        self.assertEqual(codex_logo.draw(['0102030a0b0c', 'ffffff000000'])[0],
                         '\x1b[38;2;1;2;3;48;2;255;255;255m\u2580\x1b[38;2;10;11;12;48;2;0;0;0m\u2580\x1b[0m')

    def test_it_never_stops_a_review(self):
        def run(text):
            done = subprocess.run([sys.executable, '-B', str(HOOK)], input=text, capture_output=True, text=True, encoding='utf-8', timeout=30)
            self.assertEqual((done.returncode, done.stderr), (0, ''))
            return done.stdout

        for text in ('', 'no json', '{}', '{"prompt": "$hj-review"}', '{"prompt": "$hj-review", "transcript_path": null}', json.dumps(self.event('hello'))):
            self.assertEqual(run(text), '', text)
        message = json.loads(run(json.dumps(self.event('$hj-review \uc774 \ud504\ub85c\uc81d\ud2b8'))))
        self.assertEqual(list(message), ['systemMessage'])


if __name__ == '__main__':
    unittest.main()
