#!/usr/bin/env python3
"""Keep the two skill folders from drifting apart silently.

Each skill folder is installed on its own, so the tools exist twice. Only the files in PER_SKILL may differ; anything else is a problem.
Edit shared files in skills/hj-review and copy them with tools/sync_shared.py.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SKILLS = SOURCE, COPY = 'hj-review', 'hj-review-ultra'
PER_SKILL = {'SKILL.md', 'agents/openai.yaml', 'skill.json'}
IGNORED = {'__pycache__', '.DS_Store'}


def files(folder):
    return {p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and not IGNORED & set(p.relative_to(folder).parts)}


def same(one, other):
    """Content, and whether the file can be run."""
    return one.read_bytes() == other.read_bytes() and not (one.stat().st_mode ^ other.stat().st_mode) & 0o100


def compare(root=ROOT):
    """Readable problems. Empty means the skills agree."""
    folders = {name: Path(root) / 'skills' / name for name in SKILLS}
    missing = [name for name, folder in folders.items() if not folder.is_dir()]
    if missing:
        return [f'Missing skill folder: {", ".join(missing)}']
    source, copy = (files(folders[name]) for name in SKILLS)
    return [*(f'Only in {SOURCE}: {f}' for f in sorted(source - copy)), *(f'Only in {COPY}: {f}' for f in sorted(copy - source)),
            *(f'Different: {f}' for f in sorted(source & copy - PER_SKILL) if not same(folders[SOURCE] / f, folders[COPY] / f))]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', default=str(ROOT), help='Repository root (default: the repository of this file)')
    problems = compare(Path(ap.parse_args().root))
    print(json.dumps({'ok': not problems, 'problems': problems}, ensure_ascii=False, indent=2))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
