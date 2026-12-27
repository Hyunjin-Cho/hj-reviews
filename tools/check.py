#!/usr/bin/env python3
"""Run every test, one process per test file, and compare the two skills. Exit 0 only when every file really ran at least one test and passed.

A skipped test proves nothing and does not count. Python runs with -B, so no cache files are written.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import siblings  # noqa: E402

RAN = re.compile(r'^Ran (\d+) tests? in', re.M)
SKIPPED = re.compile(r'^(?:OK|FAILED) \(.*?skipped=(\d+)', re.M)


def run(root, file):
    done = subprocess.run([sys.executable, '-B', '-m', 'unittest', file.stem], cwd=file.parent, capture_output=True, text=True, encoding='utf-8', env={**os.environ, 'PYTHONUTF8': '1'})
    # unittest writes its own result last, to stderr. A test may print the result of another run before that
    ran, skipped = RAN.findall(done.stderr)[-1:], SKIPPED.findall(done.stderr)[-1:]
    count = sum(map(int, ran)) - sum(map(int, skipped))
    return {'file': file.relative_to(root).as_posix(), 'tests': count, 'ok': done.returncode == 0 and count > 0, 'output': done.stdout + done.stderr}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', default=str(ROOT), help='Repository root (default: the repository of this file)')
    root = Path(ap.parse_args().root).resolve()
    sys.stdout.reconfigure(encoding='utf-8')
    files = sorted((root / 'tests').rglob('test_*.py'))
    if not files:
        print('failed: no tests found')
        return 1
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        results = list(pool.map(lambda file: run(root, file), files))
    for r in results:
        print(f"{'OK  ' if r['ok'] else 'FAIL'} {r['file']:<30} {r['tests']:>4} tests")
    failed = [r for r in results if not r['ok']]
    for r in failed:
        print(f"\n--- {r['file']}{'' if r['tests'] else ' (0 tests)'} ---")
        print('\n'.join(r['output'].splitlines()[-300:]))
    different = siblings.compare(root)
    for line in different:
        print(line)
    print(f"\n{sum(r['tests'] for r in results)} tests in {len(results)} files · {len(failed)} failed · {len(different)} differences between the skills")
    return 1 if failed or different else 0


if __name__ == '__main__':
    sys.exit(main())
