#!/usr/bin/env python3
"""Does the first look put the real trouble first, and does it give files that belong together to one reader? Checks both on the history of a repository, without any AI.

The files are ranked with what was known on a past day. Then the bug fixes of the time after that day are the answer key: how many of the places they touched lie in the
first 5, 10, 20, 30 and 50% of the lines? Reading in a random order would give 5, 10, 20, 30 and 50%.

The same fixes show how well the work is shared out. When a fix changed 2 to 10 files, whoever reads them together has a chance to see the mistake between them. So: of the
pairs of files that one fix changed, how many percent would have gone to the same reader? For comparison, the same number when the folder order is cut into equal pieces.

  python3 tools/risk_check.py ../some-repository --at 2025-12-20

A fix is a commit whose subject says so (survey.FIX) and that touches at most 30 files. That is a rough answer key: it misses fixes with other words and counts files that
were only touched along the way. The repository is not changed: the old state is exported to a temporary folder.
"""
import argparse
from collections import Counter
import io
import json
import math
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/hj-review/scripts'))
import survey  # noqa: E402
from assignment import by_theme  # noqa: E402
from build_manifest import build  # noqa: E402
from sizing import SHARE, size_of, weight  # noqa: E402

SHARES = (5, 10, 20, 30, 50)
MANY = 30  # a commit that touches more files is a clean-up, not one fix


def git(repo, *args, binary=False):
    done = subprocess.run(['git', '-C', str(repo), '-c', 'core.hooksPath=/dev/null', *args], capture_output=True, check=True).stdout
    return done if binary else done.decode('utf-8', 'replace')


def later_fixes(repo, base):
    """The files of every bug fix after `base`."""
    fixes = []
    for block in git(repo, 'log', f'{base}..HEAD', '--no-merges', '--no-renames', '--name-only', '--format=%x01%s', '-z').split('\x01')[1:]:
        subject, _, names = block.partition('\0')
        files = [name.strip('\n') for name in names.split('\0') if name.strip('\n')]
        if survey.FIX.search(subject) and 0 < len(files) <= MANY:
            fixes.append(files)
    return fixes


def caught(rows, touched, shares=SHARES):
    """Percent of the touched places inside the first percent of the lines, in the given order."""
    total, hits = sum(r['lines'] for r in rows), sum(touched[r['file']] for r in rows)
    out = []
    for share in shares:
        left, got = total * share / 100, 0.0
        for row in rows:
            part = min(1, left / max(1, row['lines']))
            got += touched[row['file']] * part
            left -= row['lines'] * part
            if left <= 0:
                break
        out.append(round(100 * got / hits) if hits else None)
    return out


def by_folder(rows, seats):
    """The simple way, for comparison: the folder order cut into equal pieces."""
    total, shares, filled = size_of(rows), [[] for _ in range(seats)], 0
    for row in sorted(rows, key=lambda r: (r['file'].rpartition('/')[0], r['file'])):
        shares[min(seats - 1, int((filled + weight(row) / 2) * seats / total))].append(row)
        filled += weight(row)
    return shares


def together(shares, fixes):
    """Percent of the pairs of files changed by one small fix that went to the same reader, as the mean over the fixes."""
    reader, found = {r['file']: n for n, share in enumerate(shares) for r in share}, []
    for files in fixes:
        readers = Counter(reader[file] for file in files if file in reader) if len(files) <= survey.SMALL_COMMIT else Counter()
        count = readers.total()
        if count > 1:
            found.append(sum(n * (n - 1) for n in readers.values()) / (count * (count - 1)))
    return round(100 * sum(found) / len(found)) if found else None


def check(repo, day, lines=SHARE):
    base = git(repo, 'rev-list', '-1', f'--before={day}', 'HEAD').strip()
    if not base:
        raise SystemExit(f'No commit before {day}')
    known = survey.history(repo, base, f'{int(day[:4]) - 1}{day[4:]}')
    with tempfile.TemporaryDirectory(prefix='risk-') as folder:
        with tarfile.open(fileobj=io.BytesIO(git(repo, 'archive', '--format=tar', base, binary=True))) as archive:
            archive.extractall(folder, **({'filter': 'data'} if hasattr(tarfile, 'data_filter') else {}))
        rows = survey.look(folder, build(folder)['entries'], known)
    code = sorted((r for r in rows if r['kind'] == 'code' and r['lines']), key=lambda r: (-r['score'], r['file']))
    fixes, seats = later_fixes(repo, base), max(2, math.ceil(size_of(code) / lines))
    touched = Counter(file for files in fixes for file in files)
    return {'repository': Path(repo).resolve().name, 'ranked_as_of': day, 'code_files': len(code), 'code_lines': sum(r['lines'] for r in code), 'fixes_after': len(fixes),
            'first_percent_of_lines': list(SHARES), 'percent_of_fixed_places': caught(code, touched), 'readers': seats,
            'percent_of_a_fix_with_one_reader': together(by_theme(code, seats), fixes), 'same_when_cut_by_folder': together(by_folder(code, seats), fixes)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('repository', nargs='+', help='Local Git repositories with a history longer than one year')
    parser.add_argument('--at', required=True, metavar='YYYY-MM-DD', help='Rank with what was known on this day')
    parser.add_argument('--lines', type=int, default=SHARE, help='Lines for one reviewer (default: %(default)s)')
    args = parser.parse_args()
    for repo in args.repository:
        print(json.dumps(check(repo, args.at, args.lines), ensure_ascii=False))


if __name__ == '__main__':
    main()
