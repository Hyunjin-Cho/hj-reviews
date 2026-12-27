#!/usr/bin/env python3
"""Make the edition for Anthropic's plugin directory on the branch `directory`. Lists its files only, unless --write is given. Pushing is up to you.

2026-12-27: the directory takes a plugin with a mod only from Verified organizations, and the start logo is a mod. So this edition holds the two skills and what the listing
shows, taken from the commit that is checked out. It also leaves out .gitattributes, because the directory refuses attributes that change files.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BRANCH = 'directory'
PARTS = ['.claude-plugin/plugin.json', 'LICENSE', 'README.md', 'assets/icon.png', 'skills']
LOGO = re.compile(r' ?<!-- logo -->.*?<!-- /logo -->', re.S)  # sentences about the logo, marked in the README
RELATIVE = re.compile(r'\]\((?!https?://|#)([^)]+)\)')


def git(root, *args, data=None, env=None):
    return subprocess.run(['git', '-C', str(root), *args], input=data, capture_output=True, check=True, env={**os.environ, **(env or {})}).stdout


def readme(text, home):
    """Without the logo, and with links that work outside of the repository."""
    return RELATIVE.sub(lambda link: f'](https://github.com/{home}/blob/main/{link[1]})', LOGO.sub('', text))


def edition(root=ROOT, home='Hyunjin-Cho/hj-reviews'):
    """Path -> (mode, content) of every file, from the last commit."""
    files = {}
    for row in git(root, 'ls-tree', '-r', '-z', 'HEAD', '--', *PARTS).decode().split('\0')[:-1]:
        (mode, _, blob), path = row.split('\t')[0].split(), row.split('\t')[1]
        files[path] = (mode, git(root, 'cat-file', 'blob', blob))
    files['README.md'] = (files['README.md'][0], readme(files['README.md'][1].decode(), home).encode())
    return files


def commit(root, files, message):
    """Writes the branch without touching the files that are checked out. Returns None when nothing changed."""
    with tempfile.TemporaryDirectory() as folder:
        index = {'GIT_INDEX_FILE': str(Path(folder) / 'index')}
        rows = [f"{mode} {git(root, 'hash-object', '-w', '--stdin', data=content).decode().strip()}\t{path}" for path, (mode, content) in files.items()]
        git(root, 'update-index', '--add', '--index-info', data='\n'.join(rows).encode() + b'\n', env=index)
        tree = git(root, 'write-tree', env=index).decode().strip()
    found = [ref for ref in (f'refs/heads/{BRANCH}', f'refs/remotes/origin/{BRANCH}') if subprocess.run(['git', '-C', str(root), 'rev-parse', '-q', '--verify', ref], capture_output=True).returncode == 0]
    if found and git(root, 'rev-parse', found[0] + '^{tree}').decode().strip() == tree:
        return None
    parent = ['-p', git(root, 'rev-parse', found[0]).decode().strip()] if found else []
    new = git(root, 'commit-tree', tree, *parent, data=message.encode()).decode().strip()
    git(root, 'update-ref', f'refs/heads/{BRANCH}', new)
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--write', action='store_true', help='Really write the branch (default: list the files)')
    args = ap.parse_args()
    files = edition()
    if not args.write:
        print('\n'.join(files))
        return 0
    source = git(ROOT, 'rev-parse', '--short', 'HEAD').decode().strip()
    new = commit(ROOT, files, f'Edition for the plugin directory, from {source}\n')
    print(f'{BRANCH}: {new[:7]}, {len(files)} files. Next: git push origin {BRANCH}' if new else f'{BRANCH} is up to date')
    return 0


if __name__ == '__main__':
    sys.exit(main())
