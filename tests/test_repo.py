#!/usr/bin/env python3
"""The repository around the skills: the two copies agree, the test runner cannot be fooled, nothing personal is published, documents match the tools."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path[:0] = [str(TOOLS), str(ROOT / 'skills/hj-review/scripts')]
import scout  # noqa: E402
import siblings  # noqa: E402
import sizing  # noqa: E402
import sync_shared  # noqa: E402

# 2026-12-24: the headcount table of the README is made from the tool, so the two cannot disagree. Print one: python3 -B tests/test_repo.py table 한국어
# 2026-12-27: only the recommended headcount, with everything the choice screen adds up: the reviewers, the lead and the scout.
VIEWS = [6_000] * 6  # what a scout named in a real app: 6 ways of 5,000 to 7,000 lines. The table is for features of normal risk
SIZES = (10_000, 80_000, 300_000, 1_000_000)
HEADCOUNT_WORDS = {
    '한국어': {'head': ('코드 양', '추천 인원', '예상 토큰'), 'unit': '{:,.0f}만', 'row': ('{} 줄', '{}명', '약 {}')},
    'English': {'head': ('Code', 'Recommended reviewers', 'Estimated tokens'), 'unit': None, 'row': ('{} lines', '{}', 'about {}')},
    '日本語': {'head': ('コードの量', 'おすすめの人数', '予想トークン'), 'unit': '{:,.0f}万', 'row': ('{}行', '{}人', '約{}')},
    '简体中文': {'head': ('代码量', '推荐人数', '预计 token'), 'unit': '{:,.0f} 万', 'row': ('{}行', '{} 人', '约 {}')},
    '繁體中文': {'head': ('程式碼量', '建議人數', '預估 token'), 'unit': '{:,.0f} 萬', 'row': ('{}行', '{} 人', '約 {}')}}


def number(value, words):
    """A rounded amount as people of that language write it: 4.6M, 460만."""
    value = float(f'{value:.2g}')
    if words['unit'] is None:
        return f'{value / 1e6:g}M' if value >= 1e6 else f'{value / 1e3:g}k'
    return words['unit'].format(value / 1e4)


def headcount_table(language):
    words, cap = HEADCOUNT_WORDS[language], sizing.CAPS[sizing.ULTRA]
    table = ['| ' + ' | '.join(words['head']) + ' |', '|' + '---|' * len(words['head'])]
    for size in SIZES:
        one = sizing.options(size, cap, None, VIEWS)['recommended']
        total = sum(sizing.estimate(one['tokens'], one['workers'], scout.budget(size))) / 2
        cells = (f'{size:,}' if words['unit'] is None else number(size, words), one['workers'], number(total, words))
        table.append('| ' + ' | '.join(form.format(cell) for form, cell in zip(words['row'], cells)) + ' |')
    return '\n'.join(table)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip('\n'), encoding='utf-8')


class SiblingTests(unittest.TestCase):
    """The two skills are installed one by one, so the shared files exist twice. Any difference has to be noticed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        shutil.copytree(ROOT / 'skills', self.root / 'skills', ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store'))
        self.source, self.copy = self.root / 'skills/hj-review', self.root / 'skills/hj-review-ultra'

    def test_the_repository_agrees(self):
        self.assertEqual(siblings.compare(ROOT), [])
        self.assertNotEqual((self.source / 'skill.json').read_bytes(), (self.copy / 'skill.json').read_bytes())

    def test_every_difference_is_named(self):
        for path in (self.copy / 'scripts/ranges.py', self.copy / 'references/lead.md', self.copy / 'SKILL.md'):  # the last one may differ
            path.write_text(path.read_text(encoding='utf-8') + '\nmore\n', encoding='utf-8')
        write(self.source / 'references/extra.md', 'x\n')
        (self.source / 'scripts/evidence.py').unlink()
        self.assertEqual(siblings.compare(self.root), ['Only in hj-review: references/extra.md', 'Only in hj-review-ultra: scripts/evidence.py', 'Different: references/lead.md', 'Different: scripts/ranges.py'])

    def test_shared_files_are_copied_and_nothing_else_is_touched(self):
        shared, own = self.source / 'scripts/ranges.py', {name: (self.copy / name).read_bytes() for name in siblings.PER_SKILL}
        shared.write_text(shared.read_text(encoding='utf-8') + '\n# changed\n', encoding='utf-8')
        write(self.copy / 'references/stray.md', 'keep\n')
        self.assertEqual(sync_shared.sync(self.root)['changes'], ['scripts/ranges.py'])
        self.assertNotIn('# changed', (self.copy / 'scripts/ranges.py').read_text(encoding='utf-8'))  # without --write nothing happens
        done = sync_shared.sync(self.root, write=True)
        self.assertEqual((done['only_in_copy'], done['problems_after']), (['references/stray.md'], ['Only in hj-review-ultra: references/stray.md']))
        self.assertEqual(shared.read_bytes(), (self.copy / 'scripts/ranges.py').read_bytes())
        self.assertEqual({name: (self.copy / name).read_bytes() for name in own}, own)

    def test_the_claude_plugin_has_the_same_skills_under_the_long_name(self):
        shutil.copytree(ROOT / '.claude-plugin/skills', self.root / '.claude-plugin/skills')
        self.assertEqual(siblings.compare(self.root), [])
        for path, text in siblings.plugin_skills(self.root).items():
            name = path.parent.name
            self.assertIn(f'\nname: hj-reviews:{name}\nmetadata:\n  internal: true\n', text)  # internal: npx skills would install it a second time
            self.assertNotIn('CLAUDE_SKILL_DIR', text)
            for used in re.findall(r'\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+\.\w+)', text):
                self.assertTrue((ROOT / used).is_file(), used)
        skill = self.source / 'SKILL.md'
        skill.write_text(skill.read_text(encoding='utf-8') + '\nmore\n', encoding='utf-8', newline='\n')
        self.assertEqual(siblings.compare(self.root), ['Outdated: .claude-plugin/skills/hj-review/SKILL.md'])
        self.assertEqual(sync_shared.sync(self.root)['plugin'], ['.claude-plugin/skills/hj-review/SKILL.md'])
        self.assertEqual(sync_shared.sync(self.root, write=True)['problems_after'], [])


class CheckRunnerTests(unittest.TestCase):
    CASE = 'import unittest\nclass T(unittest.TestCase):\n    {}def test_one(self):\n        {}\n'

    skills = True

    def check(self, **files):
        with tempfile.TemporaryDirectory() as folder:
            for name in siblings.SKILLS if self.skills else ():
                (Path(folder) / 'skills' / name).mkdir(parents=True)
            for name, (mark, body) in files.items():
                write(Path(folder) / 'tests' / (f'test_{name}.py' if name != 'deep' else 'sub/test_deep.py'), self.CASE.format(mark, body))
            done = subprocess.run([sys.executable, '-B', str(TOOLS / 'check.py'), '--root', folder], capture_output=True, text=True, encoding='utf-8')
            return done.returncode, done.stdout

    def test_only_tests_that_ran_and_passed_count(self):
        good = ('', 'pass')
        self.assertEqual(self.check(a=good, b=good)[0], 0)
        self.assertIn('2 tests in 2 files · 0 failed', self.check(a=good, b=good)[1])
        for bad, words in ((('', 'self.fail("no")'), 'FAIL tests/test_b.py'), (("@unittest.skip('x')\n    ", 'pass'), '(0 tests)')):
            code, shown = self.check(a=good, b=bad)
            self.assertEqual(code, 1)
            self.assertIn(words, shown)
        self.assertEqual(self.check()[0], 1)
        self.assertEqual(self.check(a=good, deep=('', 'self.fail("no")'))[0], 1)  # also in a folder below
        self.assertIn('4 tests', self.check(a=good, b=good, c=good, d=('', 'print("Ran 9 tests in 0s")'))[1])  # not the number a test prints
        self.skills = False
        code, shown = self.check(a=good)
        self.assertEqual(code, 1)
        self.assertIn('Missing skill folder', shown)


class PublicReleaseTests(unittest.TestCase):
    """2026-12-02 T09: keeps the public version public: personal traces, manifests, versions, documents that match the tools."""
    # Personal names, projects, paths and rule documents. This file is left out because it holds the patterns.
    PERSONAL = re.compile('|'.join(['현' + '진', '오' + '너', '헌' + '법', 'dot' + 'chill', 'vis' + 'mo', 'hane' + 'ul',
                                    'dorun' + 'dorun', 'pomo' + 'light', 'one' + 'percent', 'claude' + '-plate', 'dd' + 'ak',
                                    'ec71' + '19c', '/Us' + 'ers/']), re.I)

    def public_files(self):
        roots = [ROOT / 'skills', ROOT / 'tools', ROOT / 'tests', ROOT / 'examples', ROOT / 'hooks', ROOT / '.claude-plugin', ROOT / '.codex-plugin']
        files = [*ROOT.glob('README*.md'), ROOT / 'CHANGELOG.md', ROOT / 'LICENSE', ROOT / '.gitignore', ROOT / 'package.json']
        for root in roots:
            files += [p for p in root.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.name != '.DS_Store']
        return [p for p in files if p.resolve() != Path(__file__).resolve()]

    def test_no_personal_traces_in_public_files(self):
        hits = []
        for path in self.public_files():
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if self.PERSONAL.search(line):
                    hits.append(f'{path.relative_to(ROOT)}:{number}')
        self.assertEqual(hits, [])

    def test_plugin_marketplace_and_versions_agree(self):
        plugin = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
        market = json.loads((ROOT / '.claude-plugin' / 'marketplace.json').read_text(encoding='utf-8'))
        entry = market['plugins'][0]
        self.assertEqual((plugin['name'], entry['name'], entry['source']), ('hj-reviews', 'hj-reviews', './'))
        self.assertEqual(market['owner']['name'], plugin['author']['name'])
        self.assertEqual(sorted(ROOT / folder / 'SKILL.md' for folder in entry['skills']), sorted(siblings.plugin_skills(ROOT)))  # v10.9: the short names
        for folder in ('.codex-plugin',):
            other = json.loads((ROOT / folder / 'plugin.json').read_text(encoding='utf-8'))
            self.assertEqual({key: other.get(key) for key in plugin}, plugin, folder)
            for name in [other.get('logo'), other.get('hooks'), *(value for key, value in other.get('interface', {}).items() if key in ('logo', 'composerIcon'))]:
                self.assertTrue(name is None or (ROOT / name).is_file(), name)
        opencode = json.loads((ROOT / 'package.json').read_text(encoding='utf-8'))
        self.assertEqual(opencode['name'], plugin['name'])
        self.assertNotIn('version', opencode)  # npm wants three numbers. OpenCode reads the one of plugin.json
        self.assertTrue(all((ROOT / name).is_file() for name in opencode['exports'].values()), opencode['exports'])
        version = plugin['version']
        self.assertRegex(version, r'^\d+\.\d+$')  # 2026-12-27: two numbers, the same everywhere
        display_version = 'v' + version
        releases = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8').splitlines()
        latest = next(line for line in releases if line.startswith('## v'))
        self.assertTrue(latest.startswith(f'## v{version} — '), latest)
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        self.assertIn(f'\n{display_version} · ', readme)
        for skill in ['hj-review', 'hj-review-ultra']:
            title = next(l for l in (ROOT / 'skills' / skill / 'SKILL.md').read_text(encoding='utf-8').splitlines()
                         if l.startswith('# '))
            self.assertTrue(title.startswith(f'# {skill} {display_version} · '), title)
            text = (ROOT / 'skills' / skill / 'SKILL.md').read_text(encoding='utf-8')
            self.assertRegex(text, r'\A---\n(?:.*\n)*?description: >\n(?:  .*\n)+(?:.*\n)*?---\n')  # the form hooks/opencode/skills.ts reads
            metadata = (ROOT / 'skills' / skill / 'agents' / 'openai.yaml').read_text(encoding='utf-8')
            self.assertIn(f'${skill} ({display_version})', metadata)
        self.assertIn('MIT License', (ROOT / 'LICENSE').read_text(encoding='utf-8'))
        self.assertIn(market['owner']['name'], (ROOT / 'LICENSE').read_text(encoding='utf-8'))

    # 2026-12-23: all five languages are folded sections of one README.md. Changing one language and forgetting another fails here.
    README_SECTIONS = {'korean': '한국어', 'english': 'English', 'japanese': '日本語',
                       'simplified-chinese': '简体中文', 'traditional-chinese': '繁體中文'}

    def test_readme_has_five_matching_language_sections(self):
        text = (ROOT / 'README.md').read_text(encoding='utf-8')
        sections = dict(re.findall(r'<details>\n<summary><b>(.+?)</b>(.*?)</details>', text, re.S))
        self.assertEqual(list(sections), list(self.README_SECTIONS.values()))
        self.assertEqual(text.count('</details>'), len(sections))
        shapes = {}
        for anchor, label in self.README_SECTIONS.items():
            self.assertEqual(text.count(f'<a id="{anchor}"></a>'), 1)
            self.assertIn(f'[{label}](#{anchor})', text)
            body = sections[label]
            commands = [line.split('#')[0].strip() for line in body.splitlines()
                        if line.startswith(('git ', 'cd ', 'python3 ', 'npx ', '/plugin '))]
            commands = [re.sub(r'(--language) \S+', r'\1 X', line) for line in commands]
            shapes[label] = (len(re.findall(r'^## ', body, re.M)), len(re.findall(r'^\|', body, re.M)),
                             len(re.findall(r'^- ', body, re.M)), commands)
        self.assertEqual({k: v for k, v in shapes.items() if v != shapes['한국어']}, {})

    def test_the_headcount_tables_come_from_the_tool(self):
        text = (ROOT / 'README.md').read_text(encoding='utf-8')
        for language in self.README_SECTIONS.values():
            self.assertIn(headcount_table(language), text, f'paste the output of: python3 -B tests/test_repo.py table {language}')

    def test_readmes_link_real_files_and_mention_real_options(self):
        sources = '\n'.join(p.read_text(encoding='utf-8') for p in
                            [*(ROOT / 'tools').glob('*.py'), *(ROOT / 'skills').glob('*/scripts/*.py')])
        for path in ROOT.glob('README*.md'):
            text = path.read_text(encoding='utf-8')
            for label in ('한국어', 'English', '日本語', '简体中文', '繁體中文'):
                self.assertIn(label, text.partition('<details>')[0])
            for target in re.findall(r'(?:\]\(|src=")([^\s)"]+)', text):
                if '://' in target:
                    continue
                name, _, anchor = target.partition('#')
                linked = ROOT / name if name else path
                self.assertTrue(linked.is_file(), (path.name, target))
                if anchor:
                    self.assertIn(f'id="{anchor}"', linked.read_text(encoding='utf-8'))
            for option in sorted(set(re.findall(r'(?<![\w-])(--[a-z][a-z-]+)', text))):
                self.assertIn(f"'{option}'", sources, f'no tool accepts {option} from the README')
            for tool in re.findall(r'tools/([a-z_]+\.py)', text):
                self.assertTrue((ROOT / 'tools' / tool).is_file(), tool)


class ProveTests(unittest.TestCase):
    """A tiny repository: base clamps nothing, the current tree clamps negatives."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / 'repo'
        module = self.repo / 'skills' / 's' / 'scripts' / 'm.py'
        tests = self.repo / 'skills' / 's' / 'tests' / 'test_m.py'
        write(module, '''
            def f(x):
                return x
            ''')
        write(tests, '''
            from pathlib import Path
            import sys
            import unittest
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
            from m import f
            class M(unittest.TestCase):
                def test_identity(self):
                    self.assertEqual(f(3), 3)
            ''')
        self.git('init', '-q', '-b', 'main')
        self.git('add', '.')
        self.git('commit', '-q', '-m', 'base')
        self.base = self.git('rev-parse', 'HEAD').strip()
        write(module, '''
            def f(x):
                return max(x, 0)
            ''')
        tests.write_text(tests.read_text(encoding='utf-8') + textwrap.indent(textwrap.dedent('''
            def test_negative_is_clamped(self):
                self.assertEqual(f(-1), 0)
            '''), '    '), encoding='utf-8')

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), '-c', 'user.email=t@t', '-c', 'user.name=t', *args],
                              capture_output=True, text=True, encoding='utf-8', check=True).stdout

    def prove(self, *args):
        proc = subprocess.run([sys.executable, '-B', str(TOOLS / 'prove.py'), '--repo', str(self.repo),
                               '--base', self.base, 'skills/s/tests/test_m.py', *args],
                              capture_output=True, text=True, encoding='utf-8')
        return proc.returncode, json.loads(proc.stdout)

    def test_new_test_failing_on_base_and_passing_now_is_improved(self):
        code, result = self.prove('-k', 'negative')
        self.assertEqual(code, 0, result)
        row = result['results'][0]
        self.assertEqual(row['verdict'], 'improved')
        self.assertEqual(row['base']['kind'], 'assertion')
        self.assertEqual(row['current']['tests'], 1)
        self.assertNotIn('note', row)

    def test_test_that_already_passed_on_base_is_not_proven(self):
        code, result = self.prove('-k', 'identity')
        self.assertEqual(code, 1)
        self.assertEqual(result['results'][0]['verdict'], 'not-proven')

    def test_nothing_ran_on_base_is_not_proven(self):
        tests = self.repo / 'skills' / 's' / 'tests' / 'test_m.py'
        text = tests.read_text(encoding='utf-8')
        tests.write_text(text.replace('    def test_negative', "    @unittest.skipUnless(f(-1) == 0, 'old version')\n    def test_negative"), encoding='utf-8')
        code, result = self.prove('-k', 'negative')
        self.assertEqual((code, result['results'][0]['verdict'], result['results'][0]['base']['tests']), (1, 'not-proven', 0), result)

    def test_a_test_that_is_skipped_now_proves_nothing(self):
        tests = self.repo / 'skills' / 's' / 'tests' / 'test_m.py'
        text = tests.read_text(encoding='utf-8')
        tests.write_text(text.replace('    def test_negative', "    @unittest.skipIf(f(-1) == 0, 'not today')\n    def test_negative"), encoding='utf-8')
        code, result = self.prove()
        self.assertEqual((code, result['results'][0]['verdict']), (1, 'not-proven'), result)

    def test_a_second_file_with_this_name_is_refused(self):
        write(self.repo / 'skills' / 's' / 'tests' / 'deep' / 'test_m.py', 'x = 1')
        code, result = self.prove()
        self.assertEqual(code, 2)
        self.assertIn('has the same name', result['error'])

    def test_currently_failing_test_is_reported(self):
        module = self.repo / 'skills' / 's' / 'scripts' / 'm.py'
        write(module, '''
            def f(x):
                return -1
            ''')
        code, result = self.prove('-k', 'negative')
        self.assertEqual(code, 1)
        self.assertEqual(result['results'][0]['verdict'], 'failing')

    def test_whole_existing_file_gets_a_note(self):
        code, result = self.prove()
        self.assertEqual(result['results'][0]['verdict'], 'improved')
        self.assertIn('note', result['results'][0])

    def test_repository_is_not_modified(self):
        before = self.git('status', '--porcelain')
        self.prove('-k', 'negative')
        self.assertEqual(self.git('status', '--porcelain'), before)


if __name__ == '__main__':
    if sys.argv[1:2] == ['table']:
        print(headcount_table(sys.argv[2]))
    else:
        unittest.main()
