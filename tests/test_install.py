#!/usr/bin/env python3
"""tools/install.py: explicit write step, backups, rollback, prune — ported from the old per-skill sync tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import install  # noqa: E402


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()
        self.source, self.target, self.backups = base / 'source', base / 'target', base / 'backups'
        self.source.mkdir()
        self.target.mkdir()
        self.name = install.SKILLS[0]
        for name in install.SKILLS:
            folder = self.source / name
            (folder / 'agents').mkdir(parents=True)
            (folder / 'SKILL.md').write_text(
                '---\nname: ' + name + '\ndescription: test\ndisable-model-invocation: true\n---\nBody\n', encoding='utf-8', newline='\n')
            (folder / 'agents/openai.yaml').write_text('policy:\n  allow_implicit_invocation: false\n', encoding='utf-8', newline='\n')

    def run_install(self, target='codex', **kwargs):
        return install.install(self.source, self.target, target, backup_root=self.backups, **kwargs)

    # --- ported from the old sync_skills tests, equally strict ---
    def test_default_check_does_not_write(self):
        before = install.inventory(self.target, install.SKILLS)
        result = self.run_install()
        self.assertTrue(result['changes'])
        self.assertFalse(result['written'])
        self.assertEqual(install.inventory(self.target, install.SKILLS), before)

    def test_write_backup_and_repeat_check(self):
        folder = self.target / self.name
        folder.mkdir()
        (folder / 'SKILL.md').write_text('old', encoding='utf-8', newline='\n')
        result = self.run_install(write=True)
        self.assertTrue(result['written'])
        self.assertEqual((Path(result['backup']) / self.name / 'SKILL.md').read_text(encoding='utf-8'), 'old')
        self.assertNotEqual((folder / 'SKILL.md').read_text(encoding='utf-8'), 'old')
        self.assertEqual(self.run_install()['changes'], [])

    def test_unexpected_file_not_deleted(self):
        folder = self.target / self.name
        folder.mkdir()
        extra = folder / 'personal.md'
        extra.write_text('keep', encoding='utf-8', newline='\n')
        with self.assertRaises(ValueError):
            self.run_install(write=True)
        self.assertEqual(extra.read_text(encoding='utf-8'), 'keep')

    def test_failed_write_restores_original(self):
        folder = self.target / self.name
        folder.mkdir()
        (folder / 'SKILL.md').write_text('old', encoding='utf-8', newline='\n')
        original = install.inventory(self.target, install.SKILLS)
        real_write, failed = install.atomic_write, [False]

        def failing_write(path, content, mode=0o644):
            if path.is_relative_to(self.target) and path.name == 'openai.yaml' and not failed[0]:
                failed[0] = True
                raise OSError('simulated')
            real_write(path, content)
        with patch.object(install, 'atomic_write', failing_write):
            with self.assertRaises(OSError):
                self.run_install(write=True)
        self.assertEqual(install.inventory(self.target, install.SKILLS), original)

    def test_persistent_failure_on_unchanged_file_does_not_block_rollback(self):
        for name in install.SKILLS:
            folder = self.target / name / 'agents'
            folder.mkdir(parents=True)
            (folder / 'openai.yaml').write_text('old metadata', encoding='utf-8', newline='\n')
            (folder.parent / 'SKILL.md').write_text('old skill', encoding='utf-8', newline='\n')
        original = install.inventory(self.target, install.SKILLS)
        real_write = install.atomic_write
        blocked = self.target / self.name / 'agents/openai.yaml'

        def failing_write(path, content, mode=0o644):
            if path == blocked:
                raise PermissionError('persistent fixture failure')
            real_write(path, content)
        with patch.object(install, 'atomic_write', failing_write):
            with self.assertRaises(PermissionError):
                self.run_install(write=True)
        self.assertEqual(install.inventory(self.target, install.SKILLS), original)

    def test_other_skill_folders_are_preserved(self):
        other = self.target / 'independently-maintained' / 'SKILL.md'
        other.parent.mkdir()
        other.write_text('preserve me', encoding='utf-8', newline='\n')
        self.run_install(write=True)
        self.assertEqual(other.read_text(encoding='utf-8'), 'preserve me')

    # --- new behavior ---
    def test_claude_target_keeps_explicit_invocation_flag(self):
        self.run_install(target='claude', write=True)
        self.assertIn('disable-model-invocation: true', (self.target / self.name / 'SKILL.md').read_text(encoding='utf-8'))

    def test_the_real_skills_installed_for_every_platform(self):
        for platform in install.TARGETS:
            with self.subTest(platform=platform):
                dest = self.target / platform
                install.install(ROOT / 'skills', dest, platform, write=True, backup_root=self.backups)
                for name in install.SKILLS:
                    folder = dest / name
                    text = (folder / 'SKILL.md').read_text(encoding='utf-8')
                    front = text.split('---', 2)[1]
                    self.assertEqual('${CLAUDE_SKILL_DIR}' in text, platform == 'claude')
                    self.assertEqual(f'python3 {folder.resolve().as_posix()}/scripts/lead.py look' in text, platform != 'claude')
                    for override in ('model:', 'effort:', 'context:'):
                        self.assertFalse(any(line.startswith(override) for line in front.splitlines()))
                    # 2026-12-23: preapproval covers only the tools and documents of both skills and the report folder
                    self.assertEqual('allowed-tools:' in front, platform == 'claude')
                    self.assertEqual('Bash(' in front, platform == 'claude')
                    # Claude Code follows the flag, Codex the policy file
                    self.assertEqual('disable-model-invocation: true' in front.splitlines(), platform == 'claude')
                    policy = (folder / 'agents/openai.yaml').read_text(encoding='utf-8')
                    self.assertIn('  allow_implicit_invocation: false', policy.splitlines())
                (self.target / 'project').mkdir(exist_ok=True)
                (self.target / 'project/app.py').write_text('x = 1\n', encoding='utf-8', newline='\n')
                shown = subprocess.run([sys.executable, '-B', dest / 'hj-review-ultra/scripts/lead.py', 'look', self.target / 'project', '--model', 'm', '--language', 'en'], capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(shown.returncode, 0, shown.stdout + shown.stderr)

    def test_only_the_two_supported_tools_and_their_documented_folders(self):
        self.assertEqual(install.TARGETS, {'claude': '~/.claude/skills', 'codex': '~/.agents/skills'})
        with self.assertRaises(ValueError):
            self.run_install(target='agents')

    def test_source_without_flag_or_policy_is_refused(self):
        (self.source / self.name / 'agents/openai.yaml').write_text('policy: {}\n', encoding='utf-8', newline='\n')
        with self.assertRaises(ValueError):
            self.run_install()

    def test_prune_backs_up_then_removes_files_the_release_no_longer_ships(self):
        old = self.target / self.name / 'scripts' / 'sync_skills.py'
        old.parent.mkdir(parents=True)
        old.write_text('old release tool', encoding='utf-8', newline='\n')
        result = self.run_install(write=True, prune=True)
        self.assertEqual(result['pruned'], [f'{self.name}/scripts/sync_skills.py'])
        self.assertFalse(old.exists())
        self.assertFalse(old.parent.exists())  # folders that became empty are removed too
        self.assertEqual((Path(result['backup']) / self.name / 'scripts' / 'sync_skills.py').read_text(encoding='utf-8'), 'old release tool')
        self.assertEqual(self.run_install()['unexpected_files'], [])

    def test_failure_after_prune_restores_removed_files(self):
        old = self.target / self.name / 'old.md'
        old.parent.mkdir(parents=True)
        old.write_text('old', encoding='utf-8', newline='\n')
        original = install.inventory(self.target, install.SKILLS)
        real_inventory, calls = install.inventory, [0]

        def failing_readback(root, names):
            if Path(root) == self.target.resolve():
                calls[0] += 1
                if calls[0] == 3:  # two preparations, then the read back after installing
                    raise ValueError('simulated readback failure')
            return real_inventory(root, names)
        with patch.object(install, 'inventory', failing_readback):
            with self.assertRaises(ValueError):
                self.run_install(write=True, prune=True)
        self.assertEqual(install.inventory(self.target, install.SKILLS), original)

    def test_an_interruption_while_removing_restores_file_and_mode(self):
        old = self.target / self.name / 'old.sh'
        old.parent.mkdir(parents=True)
        old.write_text('old', encoding='utf-8', newline='\n')
        old.chmod(0o755)
        real_unlink = Path.unlink

        def interrupted(path, *args, **kwargs):
            real_unlink(path, *args, **kwargs)
            if path.name == 'old.sh':
                raise KeyboardInterrupt
        with patch.object(Path, 'unlink', interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.run_install(write=True, prune=True)
        self.assertEqual((old.read_text(encoding='utf-8'), old.stat().st_mode & 0o777), ('old', 0o755 if os.name == 'posix' else 0o666))  # Windows only knows read-only

    def test_an_old_file_where_a_new_folder_goes(self):
        for old in (self.target / self.name / 'agents', self.target / install.SKILLS[1] / 'SKILL.md' / 'old.md'):
            old.parent.mkdir(parents=True)
            old.write_text('old', encoding='utf-8', newline='\n')
        self.assertTrue(self.run_install(write=True, prune=True)['written'])
        self.assertEqual(self.run_install()['changes'], [])

    def test_dry_run_from_this_repository_lists_both_skills(self):
        proc = subprocess.run([sys.executable, '-B', str(ROOT / 'tools' / 'install.py'), '--target', 'codex',
                               '--dest', str(self.target)], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(proc.returncode, 1, proc.stdout)  # something to change, so 1 (nothing written yet)
        result = json.loads(proc.stdout)
        self.assertFalse(result['written'])
        self.assertTrue(any(p.startswith('hj-review/') for p in result['changes']))
        self.assertTrue(any(p.startswith('hj-review-ultra/') for p in result['changes']))
        self.assertEqual(list(self.target.iterdir()), [])


    def test_folder_that_cannot_be_removed_is_reported_after_a_good_install(self):
        self.run_install(write=True)
        old = self.target / self.name / 'old' / 'gone.py'
        old.parent.mkdir()
        old.write_text('x', encoding='utf-8')
        with patch.object(Path, 'rmdir', side_effect=PermissionError):
            result = self.run_install(write=True, prune=True)
        self.assertTrue(result['written'] and result['backup'])
        self.assertEqual(result['empty_folders_left'], [str(old.parent)])


if __name__ == '__main__':
    unittest.main()
