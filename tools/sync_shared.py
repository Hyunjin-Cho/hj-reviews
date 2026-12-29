#!/usr/bin/env python3
"""Copy the shared files from skills/hj-review to skills/hj-review-ultra, and make the SKILL.md files of the Claude Code plugin. Lists only, unless --write is given.

SKILL.md, skill.json and agents/openai.yaml belong to each skill and are never touched. A file that only the copy has is reported, never deleted.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from siblings import COPY, PER_SKILL, ROOT, SOURCE, compare, files, outdated, plugin_skills, same  # noqa: E402


def sync(root=ROOT, write=False):
    source, copy = Path(root) / 'skills' / SOURCE, Path(root) / 'skills' / COPY
    if not (source.is_dir() and copy.is_dir()):
        raise SystemExit(f'Both skill folders have to exist: {source} and {copy}')
    shared, there = files(source) - PER_SKILL, files(copy)
    changes = sorted(f for f in shared if f not in there or not same(source / f, copy / f))
    result = {'source': SOURCE, 'copy': COPY, 'changes': changes, 'only_in_copy': sorted(there - shared - PER_SKILL),
              'plugin': [path.relative_to(root).as_posix() for path in outdated(root)], 'written': write}
    if write:
        for name in changes:
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(source / name, copy / name)  # content and mode
        made = plugin_skills(root)
        for path in outdated(root):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(made[path], encoding='utf-8', newline='\n')
        result['problems_after'] = compare(root)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--write', action='store_true', help='Really copy (default: list only)')
    ap.add_argument('--root', default=str(ROOT), help='Repository root (default: the repository of this file)')
    args = ap.parse_args()
    result = sync(Path(args.root), args.write)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result.get('problems_after') or (not args.write and (result['changes'] or result['only_in_copy'] or result['plugin'])) else 0


if __name__ == '__main__':
    sys.exit(main())
