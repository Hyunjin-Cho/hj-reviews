#!/usr/bin/env python3
"""Install the skills of this repository into an agent's skills folder.

Default is a dry run that lists what would change. --write backs up the current copy, writes, and reads back.
Targets:
  claude  ~/.claude/skills  as it is
  codex   ~/.agents/skills  without the Claude permission rules and with the real path of the tools filled in
Files in the destination that this repository does not ship are never deleted unless --prune is given,
and even then they are backed up first. Symlinks are refused. On any failure the destination is restored.
"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ('hj-review', 'hj-review-ultra')
# 2026-12-24: only Claude Code and Codex. ~/.agents/skills is the folder for a user's skills in the documentation of Codex
TARGETS = {'claude': '~/.claude/skills', 'codex': '~/.agents/skills'}
FLAG = 'disable-model-invocation: true\n'
CLAUDE_PATH = '${CLAUDE_SKILL_DIR}'  # Claude Code fills it in when the skill is called. Codex does not
POLICY = 'allow_implicit_invocation: false'
IGNORED = {'__pycache__', '.DS_Store'}
DEFAULT_BACKUPS = '~/.hj-reviews/backups'


def inventory(root, names):
    result = {}
    for name in names:
        folder = root / name
        if folder.is_symlink():
            raise ValueError(f'A linked skill folder is not supported: {name}')
        if not folder.exists():
            continue
        for path in sorted(folder.rglob('*')):
            if IGNORED & set(path.relative_to(root).parts):
                continue
            if path.is_symlink():
                raise ValueError(f'Symbolic link inside a managed folder: {path.relative_to(root)}')
            if path.is_file():
                result[path.relative_to(root).as_posix()] = path.read_bytes()
    return result


def desired(source_root, names, target, dest_root):
    files = inventory(source_root, names)
    for name in names:
        skill, metadata = f'{name}/SKILL.md', f'{name}/agents/openai.yaml'
        if skill not in files or metadata not in files:
            raise ValueError(f'{name}: SKILL.md and agents/openai.yaml are required')
        text = files[skill].decode('utf-8')
        if not text.startswith('---\n') or FLAG not in text.split('---', 2)[1] + '\n':
            raise ValueError(f'{name}: the source SKILL.md has no explicit-invocation flag')
        if POLICY not in files[metadata].decode('utf-8'):
            raise ValueError(f'{name}: agents/openai.yaml has no explicit-invocation policy')
        if target != 'claude':
            # Codex uses the explicit-only policy above. Keep Claude-only fields out of the Codex package.
            text = text.replace(FLAG, '', 1)
            text = re.sub(r'^allowed-tools:.*\n(?:[ \t]+.*\n)*', '', text, count=1, flags=re.M)
            files[skill] = text.replace(CLAUDE_PATH, (dest_root / name).as_posix().replace(' ', '\\ ')).encode()
    return files


def atomic_write(path, content, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.hj-install-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
        os.chmod(temp, mode)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def mode_of(path):
    return path.stat().st_mode & 0o777


def remove_empty(folder, stop):
    """Remove empty folders from here up. Returns the one that could not be removed."""
    while folder != stop and folder.is_dir():
        try:
            if any(folder.iterdir()):
                return None
            folder.rmdir()
        except OSError:
            return str(folder)
        folder = folder.parent
    return None


def install(source_root, dest_root, target, names=SKILLS, write=False, prune=False, backup_root=None):
    if target not in TARGETS:
        raise ValueError(f'The target must be one of {"/".join(TARGETS)}')
    source_root = Path(source_root).expanduser().resolve(strict=True)
    dest_root = Path(dest_root).expanduser().resolve()
    if source_root == dest_root or source_root.is_relative_to(dest_root) or dest_root.is_relative_to(source_root):
        raise ValueError('The source and the destination must be separate folders')
    names = tuple(names)
    expected, before = desired(source_root, names, target, dest_root), inventory(dest_root, names)
    extras = sorted(before.keys() - expected.keys())
    changes = sorted(p for p in expected if before.get(p) != expected[p])
    result = {'target': target, 'destination': str(dest_root), 'skills': list(names),
              'changes': changes, 'unexpected_files': extras, 'pruned': [], 'written': False}
    if not write or not (changes or (prune and extras)):
        return result
    if extras and not prune:
        raise ValueError('The destination has files this repository does not ship. Check the list and clean up only with --prune')
    parent = Path(backup_root or DEFAULT_BACKUPS).expanduser().resolve()
    if parent.is_relative_to(source_root) or parent.is_relative_to(dest_root):
        raise ValueError('The backup must be outside the source and the destination')
    backup = parent / (datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:8])
    backup.mkdir(parents=True, exist_ok=False)
    modes = {rel: mode_of(dest_root / rel) for rel in before}
    for rel, content in before.items():
        atomic_write(backup / rel, content, modes[rel])
    if inventory(backup, names) != before:
        raise ValueError('The backup does not match after reading back')
    if inventory(dest_root, names) != before or desired(source_root, names, target, dest_root) != expected:
        raise ValueError('The source or the destination changed during preparation')
    touched, removed, left = [], [], set()  # noted before it happens, so that an interruption at any moment can be undone
    try:
        for rel in extras:  # first, because an old file may stand where a new folder goes, or the other way round
            removed.append(rel)
            (dest_root / rel).unlink()
            left.add(remove_empty((dest_root / rel).parent, dest_root))
        for rel in changes:
            touched.append(rel)
            atomic_write(dest_root / rel, expected[rel], mode_of(source_root / rel))
        after = inventory(dest_root, names)
        if after != expected:
            raise ValueError('The installed files do not match after reading back')
    except BaseException as failure:
        rollback_errors = []
        for rel in reversed(touched):
            path = dest_root / rel
            try:
                current = path.read_bytes() if path.exists() else None
                if current == before.get(rel):
                    continue
                if rel in before:
                    atomic_write(path, before[rel], modes[rel])
                else:
                    path.unlink(missing_ok=True)
                    remove_empty(path.parent, dest_root)
            except OSError:
                rollback_errors.append(rel)
        for rel in reversed(removed):
            try:
                atomic_write(dest_root / rel, before[rel], modes[rel])
            except OSError:
                rollback_errors.append(rel)
        if rollback_errors:
            raise OSError(f'Rollback incomplete. Keep the backup {backup} and check the destination') from failure
        raise
    left = sorted(name for name in left if name and Path(name).is_dir())  # the files are installed and checked. An old folder that stays is reported, not an error
    return {**result, 'pruned': removed, 'written': True, 'backup': str(backup), **({'empty_folders_left': left} if left else {})}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--target', choices=sorted(TARGETS), required=True)
    ap.add_argument('--dest', help='Destination (default: the standard folder of the target)')
    ap.add_argument('--skill', dest='skills', action='append', choices=SKILLS, help='Only this skill (default: all)')
    ap.add_argument('--write', action='store_true', help='Really write (default: show the differences only)')
    ap.add_argument('--prune', action='store_true', help='Delete old files that are not in the repository, after a backup (for upgrades)')
    ap.add_argument('--backup-root', help=f'Backup location (default {DEFAULT_BACKUPS})')
    ap.add_argument('--source-root', default=str(ROOT / 'skills'), help='Source skill folder (default: skills of this repository)')
    args = ap.parse_args()
    try:
        result = install(args.source_root, args.dest or TARGETS[args.target], args.target,
                         tuple(args.skills or SKILLS), args.write, args.prune, args.backup_root)
    except (OSError, ValueError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    pending = (result['changes'] or (result['unexpected_files'] and not result['pruned'])) and not result['written']
    return 1 if pending else 0


if __name__ == '__main__':
    sys.exit(main())
