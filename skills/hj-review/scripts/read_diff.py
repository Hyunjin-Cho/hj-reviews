"""What changed since a base commit: changed and removed lines, in the line numbers of the reading tools and with secrets masked."""
import re

from _review_common import UsageError, confined, git, git_bytes, masked_text, read_bytes, source_lines

HUNK = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@', re.M)


def commit(root, base):
    if not base or base.startswith('-'):
        raise UsageError('--base must be a commit or branch name')
    sha = git(root, 'rev-parse', '--verify', '--quiet', f'{base}^{{commit}}')
    if not sha:
        raise UsageError(f'--base {base} is not a commit of this repository')
    base_commit = git(root, 'merge-base', sha.strip(), 'HEAD')
    if not base_commit:  # comparing with the tip of the base would show its own later commits as if they had been undone here (2026-12-24)
        raise UsageError(f'--base {base} and HEAD have no common commit here. In a shallow clone, run git fetch --unshallow first')
    return base_commit.strip()


def hunks(root, merge_base, rel):
    """(old start, old count, new start, new count) per change. Line contents are not read here."""
    # --text: .gitattributes may call a source file binary, and then its changes would silently disappear
    out = git(root, 'diff', '-U0', '--text', '--no-color', '--no-ext-diff', '--no-textconv', '--no-renames', merge_base, '--', rel)
    if out is None:
        raise UsageError('Cannot read the Git changes. Check that the target is a Git work tree')
    return [tuple(int(n) if n else 1 for n in m.groups()) for m in HUNK.finditer(out)]


def reader_range(data, first, count):
    """Git counts lines by LF only. The reading tools also split on a lone CR, so convert to their numbers (2026-12-23, v9.5)."""
    if not data or not re.search(rb'\r(?!\n)', data):
        return first, count
    starts = [1]
    for part in data.split(b'\n'):
        starts.append(starts[-1] + part.removesuffix(b'\r').count(b'\r') + 1)
    if not count:
        return starts[min(first, len(starts) - 1)] - 1, 0
    begin = starts[first - 1]
    return begin, starts[min(first - 1 + count, len(starts) - 1)] - begin


def changed_spots(root, merge_base, rel):
    """(old start, old count, new start, new count) per change, the new ones in reader line numbers (reader_range converts the old ones).
    A new file Git does not track yet has no diff, so all of it counts as added."""
    try:
        after = read_bytes(confined(root, rel))
    except (OSError, ValueError):
        return hunks(root, merge_base, rel)  # binary, too large or gone: the listing reports it
    spots = hunks(root, merge_base, rel)
    if not spots and old_blob(root, merge_base, rel) is None:
        total = len(source_lines(after.decode('utf-8')))
        return [(0, 0, 1, total)] if total else []
    return [(a, b, *reader_range(after, c, d)) for a, b, c, d in spots]


def old_blob(root, merge_base, rel):
    return git_bytes(root, 'cat-file', 'blob', f'{merge_base}:./{rel}')


def rows_of(rel, data):
    if b'\0' in data:
        raise UsageError('Binary file. Check it separately')
    try:
        return masked_text(rel, data)
    except UnicodeDecodeError:
        raise UsageError('Not a UTF-8 file. Record it in limitations') from None
