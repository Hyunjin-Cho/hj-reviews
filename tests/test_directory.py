"""The edition for Anthropic's plugin directory: the same skills, no code that starts by itself, and a README that is true for it."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import directory_branch as edition  # noqa: E402

README = (ROOT / 'README.md').read_text(encoding='utf-8')


class DirectoryEditionTests(unittest.TestCase):
    def test_the_readme_says_nothing_about_the_logo(self):
        self.assertEqual((README.count('<!-- logo -->'), README.count('<!-- /logo -->')), (10, 10))
        text = edition.readme(README, 'someone/project')
        self.assertIsNone(re.search(r'<!--|lighthouse|\ub4f1\ub300|\u706f\u53f0|\u706f\u5854|\u71c8\u5854|Trust all', text))
        self.assertIn('](https://github.com/someone/project/blob/main/CHANGELOG.md)', text)
        self.assertEqual(re.findall(r'\]\((?!https://|#)[^)]*\)', text), [])

    def test_the_branch_holds_the_skills_and_no_mod(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)

            def git(*args):
                return subprocess.run(['git', '-C', folder, '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], check=True, capture_output=True, text=True, encoding='utf-8').stdout

            for path in [*edition.PARTS[:-1], 'hooks/hooks.json', '.gitattributes', 'tests/test_x.py', 'skills/hj-review/SKILL.md', 'skills/hj-review/scripts/lead.py']:
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes((ROOT / path).read_bytes() if (ROOT / path).is_file() else b'x\n')
            git('init', '-q', '-b', 'main')
            git('config', 'user.name', 't')
            git('config', 'user.email', 't@example.invalid')
            git('add', '-A')
            git('commit', '-q', '-m', 'one')
            files = edition.edition(root)
            self.assertEqual(sorted(files), ['.claude-plugin/plugin.json', 'LICENSE', 'README.md', 'assets/icon.png', 'skills/hj-review/SKILL.md', 'skills/hj-review/scripts/lead.py'])
            first = edition.commit(root, files, 'first\n')
            self.assertEqual(git('ls-tree', '-r', '--name-only', 'directory').split(), sorted(files))
            self.assertEqual((git('status', '--porcelain'), git('branch', '--show-current').strip()), ('', 'main'))
            self.assertIsNone(edition.commit(root, files, 'again\n'))
            files['LICENSE'] = ('100644', b'new\n')
            self.assertNotEqual(edition.commit(root, files, 'second\n'), first)
            self.assertEqual(git('rev-list', '--count', 'directory').strip(), '2')

    def test_the_manifest_starts_nothing(self):
        plugin = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
        self.assertEqual(set(plugin) & {'hooks', 'mcpServers', 'lspServers', 'commands', 'agents', 'experimental'}, set())


if __name__ == '__main__':
    unittest.main()
