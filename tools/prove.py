#!/usr/bin/env python3
"""Prove an improvement: the given tests must FAIL on the base commit and PASS on the current tree.

The base commit is exported to a temporary folder (git archive), the current test files are copied
on top of it, and the same unittest command runs in both places. Nothing in the repository changes.
Verdicts: improved (base fails, current passes) · not-proven (base already passes, no test ran there, or more tests are skipped now) · failing (current fails).
Exit 0 only when every requested test file is `improved`.
"""
import argparse
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RAN = re.compile(r'^Ran (\d+) tests? in', re.M)
SUMMARY = re.compile(r'^(OK.*|FAILED \(.*\))$', re.M)


def git(repo, *args, binary=False):
    proc = subprocess.run(['git', '-C', str(repo), *args], capture_output=True)
    if proc.returncode != 0:
        raise ValueError(f"git {' '.join(args)} failed: {proc.stderr.decode('utf-8', 'replace').strip()}")
    return proc.stdout if binary else proc.stdout.decode('utf-8').strip()


def export(repo, commit, destination):
    data = git(repo, 'archive', '--format=tar', commit, binary=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        if hasattr(tarfile, 'data_filter'):
            archive.extractall(destination, filter='data')
        else:  # Python < 3.12
            archive.extractall(destination)


def run(tree, test, patterns):
    file = tree / test
    twins = [p for p in file.parent.rglob(file.name) if p != file]
    if twins:  # unittest discovers by name, also in the folders below
        raise ValueError(f'{twins[0].relative_to(tree)} has the same name and would run with {test}')
    top = file.parent
    while (top / '__init__.py').is_file() and top != tree:  # a test inside a package may import relatively
        top = top.parent
    command = [sys.executable, '-B', '-m', 'unittest', 'discover', '-s', str(file.parent), '-t', str(top), '-p', file.name]
    for pattern in patterns:
        command += ['-k', pattern]
    proc = subprocess.run(command, cwd=tree, capture_output=True, text=True, encoding='utf-8')
    # unittest writes its own result last, to stderr. A test may print the result of another run before that
    ran, summary = RAN.findall(proc.stderr)[-1:], ''.join(SUMMARY.findall(proc.stderr)[-1:])
    skipped = sum(map(int, re.findall(r'skipped=(\d+)', summary)))
    return {'returncode': proc.returncode, 'tests': sum(map(int, ran)) - skipped, 'skipped': skipped, 'summary': summary, 'output': proc.stdout + proc.stderr}


def failure_kind(output):
    if 'ModuleNotFoundError' in output or 'ImportError' in output:
        return 'feature-absent(import)'
    if 'AssertionError' in output:
        return 'assertion'
    if re.search(r'\b(TypeError|AttributeError|KeyError|FileNotFoundError|ValueError)\b', output):
        return 'error'
    return 'other'


def prove(repo, base, tests, patterns=(), extra=()):
    repo = Path(repo).resolve()
    commit = git(repo, 'rev-parse', '--verify', f'{base}^{{commit}}')
    results = []
    with tempfile.TemporaryDirectory(prefix='prove-') as tmp:
        tree = Path(tmp) / 'base'
        tree.mkdir()
        export(repo, commit, tree)
        for rel in [*tests, *extra]:
            source = repo / rel
            if not source.is_file():
                raise ValueError(f'File missing from the current tree: {rel}')
            target = tree / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        for rel in tests:
            existed = _exists(repo, commit, rel)
            before = run(tree, rel, patterns)
            after = run(repo, rel, patterns)
            if after['returncode'] != 0 or after['tests'] == 0:
                verdict = 'failing'
            elif before['returncode'] == 0 or before['tests'] == 0 or after['skipped'] > before['skipped']:  # passing or running nothing at the base proves nothing, and a skipped test is no pass
                verdict = 'not-proven'
            else:
                verdict = 'improved'
            row = {'test': rel, 'patterns': list(patterns), 'verdict': verdict,
                   'base': {'tests': before['tests'], 'summary': before['summary'],
                            'kind': failure_kind(before['output']) if before['returncode'] != 0 else 'pass'},
                   'current': {'tests': after['tests'], 'summary': after['summary']}}
            if existed and not patterns:
                row['note'] = 'Ran a whole file that already existed at the base. Name only the new tests with -k for a clear proof'
            if verdict != 'improved':
                row['detail'] = '\n'.join((after if verdict == 'failing' else before)['output'].splitlines()[-25:])
            results.append(row)
    return {'base': commit, 'results': results, 'ok': all(r['verdict'] == 'improved' for r in results)}


def _exists(repo, commit, rel):
    return subprocess.run(['git', '-C', str(repo), 'cat-file', '-e', f'{commit}:{rel}'],
                          capture_output=True).returncode == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('tests', nargs='+', help='Test files, relative to the repository root')
    ap.add_argument('--base', required=True, help='Base commit to compare with (for example, the commit before the fix)')
    ap.add_argument('-k', dest='patterns', action='append', default=[], help='unittest -k pattern (names of new tests)')
    ap.add_argument('--with', dest='extra', action='append', default=[], help='Fixture files to copy into the base tree as well')
    ap.add_argument('--repo', default=str(ROOT), help='Repository root (default: the repository of this file)')
    args = ap.parse_args()
    try:
        result = prove(args.repo, args.base, args.tests, args.patterns, args.extra)
    except (OSError, ValueError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
