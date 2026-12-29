"""What is shipped: it works alone, everybody can read it, its links and permissions fit, and the example report builds."""
import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from helpers import REPO, SKILL, ULTRA, ProjectCase
import texts

# Runs a script while the original skill folders cannot be opened
ALONE = """
import os, pathlib, runpy, sys
blocked = [pathlib.Path(p).resolve() for p in sys.argv[1].split(os.pathsep)]
def guard(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = pathlib.Path(os.fsdecode(args[0])).resolve()
        if any(path.is_relative_to(root) for root in blocked):
            raise PermissionError('the original skill folder is blocked in this test')
sys.addaudithook(guard)
sys.argv = sys.argv[2:]
sys.path.insert(0, str(pathlib.Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0], run_name='__main__')
"""


def shipped(skill=SKILL):
    return [p for p in skill.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.name != '.DS_Store']


class AloneTests(ProjectCase):
    def test_a_copied_skill_needs_nothing_else(self):
        for original in (SKILL, ULTRA):
            copy = self.base / 'elsewhere' / original.name
            shutil.copytree(original, copy, ignore=shutil.ignore_patterns('__pycache__'))
            self.put('app.py', 'def total(values):\n    return sum(values)\n')
            blocked = os.pathsep.join([str(REPO / 'skills'), str(Path.home() / '.claude/skills'), str(Path.home() / '.codex/skills')])

            def step(script, *args):
                done = subprocess.run([sys.executable, '-I', '-B', '-c', ALONE, blocked, copy / 'scripts' / script, *map(str, args)], cwd=self.base, capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                return done.stdout

            scope = (self.root, '--model', 'm', '--language', 'en', '--output-dir', self.out)
            self.assertIn('read_line_by_line', step('lead.py', 'look', *scope))
            draft = json.JSONDecoder().raw_decode(step('lead.py', 'start', *scope, '--reviewers', 'alone'))[0]['draft']
            work = Path(draft).with_suffix('.work')
            self.assertIn('return sum(values)', step('lead.py', 'next', draft))
            step('lead.py', 'next', draft)
            step('lead.py', 'next', draft)
            (work / 'result-lead.json').write_text(json.dumps({'flows': [{
                'expected': 'sum all values', 'basis': 'total function', 'condition': 'empty list',
                'result': 'sum returns zero', 'at': ['app.py:1-2']}]}))
            step('lead.py', 'next', draft)
            (work / 'summary.json').write_text('{"summary": "Fine."}', encoding='utf-8', newline='\n')
            self.assertIn('summary.json needs', step('lead.py', 'next', draft))
            (work / 'summary.json').write_text('{"summary": "An empty list adds up to zero as expected."}', encoding='utf-8', newline='\n')
            self.assertIn('"status": "unconfirmed"', step('lead.py', 'next', draft))

    def test_the_example_report_builds_in_every_language(self):
        said = json.loads((REPO / 'examples/save-cancel/review.json').read_text(encoding='utf-8'))
        self.assertEqual({frozenset(t) for t in said.values()}, {frozenset(said['en'])})
        for language, words in said.items():
            with self.subTest(language=language), tempfile.TemporaryDirectory() as folder:
                done = subprocess.run([sys.executable, '-B', REPO / 'tools/demo.py', '--language', language], env={**os.environ, 'TMPDIR': folder}, capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                for sentence in (words['title'], words['summary'], words['recommendation']):
                    self.assertIn(sentence, done.stdout)
                self.assertTrue(Path(done.stdout.splitlines()[-1]).is_relative_to(Path(folder).resolve()))


class ReadableTests(unittest.TestCase):
    def test_only_the_report_wording_is_not_english(self):
        # Users get answers in their language, but anybody has to be able to read the skill
        other = {p.relative_to(SKILL).as_posix() for p in shipped() if re.search('[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7a3]', p.read_text(encoding='utf-8'))}
        self.assertEqual(other, {'scripts/locales/ko.json', 'scripts/locales/ja.json', 'scripts/locales/zh-Hans.json', 'scripts/locales/zh-Hant.json',
                                 'scripts/survey.py', 'scripts/secret_forms.py', 'scripts/steering.py'})  # words to look for: "fix" in commit messages, "password", "ignore"

    def test_scripts_run_on_python_3_10(self):
        for path in (SKILL / 'scripts').glob('*.py'):
            ast.parse(path.read_text(encoding='utf-8'), path.name, feature_version=(3, 10))

    def test_links_stay_inside_and_lead_somewhere(self):
        for skill in (SKILL, ULTRA):
            for path in skill.rglob('*.md'):
                for target in re.findall(r'\]\(([^)\s]+)\)', path.read_text(encoding='utf-8')):
                    if '://' not in target and not target.startswith('#') and '{' not in target:
                        linked = (path.parent / target.split('#')[0]).resolve()
                        self.assertTrue(linked.is_file() and linked.is_relative_to(skill), f'{path.name}: {target}')

    def test_documents_have_a_date(self):
        for path in [*(SKILL / 'references').glob('*.md'), *(REPO / 'docs').glob('*.md')]:
            self.assertRegex(path.read_text(encoding='utf-8')[:400], r'> \*\*As of:\*\* 20\d\d-\d\d-\d\d', path.name)

    def test_every_section_is_used(self):
        code = '\n'.join(p.read_text(encoding='utf-8') for p in (SKILL / 'scripts').glob('*.py'))
        for document in ('lead', 'reviewer'):
            for name in texts.sections(document):
                fixed = name.split()[0] if name.split()[0] in ('position', 'stack') else name
                self.assertIn(f"'{fixed}" if fixed == name else f"'{fixed} ", code, f'{document}.md: {name}')


class PermissionTests(unittest.TestCase):
    def front(self, skill):
        return (skill / 'SKILL.md').read_text(encoding='utf-8').split('---\n', 2)[1]

    def test_only_the_tools_of_the_skill_and_the_report_folder_are_preapproved(self):
        for skill in (SKILL, ULTRA):
            rules = set(re.findall(r'^  - (.+)$', self.front(skill), re.M))
            self.assertEqual(rules, {'Read(/${CLAUDE_SKILL_DIR}/**)', 'Read(~/Documents/Code-Reviews/**)', 'Edit(~/Documents/Code-Reviews/**)',
                                     *(f'Bash(python3 ${{CLAUDE_SKILL_DIR}}/scripts/{name}.py *)' for name in ('lead', 'reviewer', 'scout', 'validate_report'))})

    def test_only_static_tools_are_preapproved(self):
        # The rules compare the letters of a command. A tool that is missing from the list asks for approval every time
        for skill in (SKILL, ULTRA):
            said = '\n'.join(p.read_text(encoding='utf-8') for p in skill.rglob('*.md'))
            named = set(re.findall(r'scripts/(\w+)\.py', said)) | set(re.findall(r"python3 \{[^}]*\}/(\w+)\.py", '\n'.join(p.read_text(encoding='utf-8') for p in (skill / 'scripts').glob('*.py'))))
            self.assertLessEqual(named, {'lead', 'reviewer', 'scout', 'validate_report'})
            self.assertTrue((skill / 'scripts/run_tests.py').is_file())
            self.assertNotIn('run_tests.py', self.front(skill))
            self.assertIn("command('run_tests.py'", (skill / 'scripts/lead.py').read_text(encoding='utf-8'))

    def test_the_skill_starts_only_when_called(self):
        for skill in (SKILL, ULTRA):
            self.assertIn('disable-model-invocation: true\n', self.front(skill))
            self.assertIn('allow_implicit_invocation: false', (skill / 'agents/openai.yaml').read_text(encoding='utf-8'))
            self.assertIn(f'name: {skill.name}\n', self.front(skill))

    def test_the_two_procedures_are_one(self):
        """The skill texts differ in name, description and limit, nothing else."""
        one, two = ((skill / 'SKILL.md').read_text(encoding='utf-8').split('---\n', 2)[2].splitlines() for skill in (SKILL, ULTRA))
        self.assertEqual(len(one), len(two))
        self.assertEqual([a.split('**')[1] if '**' in a else a[:2] for a, b in zip(one, two) if a != b], ['# ', 'Headcount.'])
