"""Search the whole project with secrets masked. A search is not a read: it leaves no receipt.

2026-12-02 T06 (F26·F20): in the field a plain grep for line numbers printed a key straight to the terminal. Shown is only what matches after masking, so key names and
code structure can be found and masked values cannot be probed.
2026-12-24: masking every file took 15 seconds per million lines. Now the plain text decides which files can hold a match at all, and only those are masked.
"""
import os
from pathlib import Path
import re
from _review_common import LARGE_SCAN_MAX_BYTES, UsageError, load_json, masked_text, one_newline, safe_source, source_lines
from build_manifest import build_from_scope
from review_state import save_atomic

DEFAULT_MAX = 200
LISTING = 'whole-project.json'  # in the .work folder
LOOKS_AROUND = re.compile(r'\(\?<?[=!]|\\[AZ]')  # these see the lines before and after, so the whole text says nothing about a single line


def whole_project(snapshot, work=None):
    """The files of the project that can be searched, also when the review covers only some of them. Listed once per review, because that takes long for a large project."""
    if not snapshot['scope']['files']:
        return snapshot['entries']
    kept = work and Path(work) / LISTING
    if kept and kept.is_file():
        return load_json(kept)
    listing = build_from_scope({**snapshot, 'scope': {**snapshot['scope'], 'files': []}})['entries']
    if kept:
        save_atomic(kept, [{key: entry[key] for key in ('file', 'lines', 'large') if key in entry} for entry in listing])
    return listing


def plain(root, rel):
    """The unmasked bytes, only to decide what is worth masking. Never shown."""
    with open(os.path.join(root, rel), 'rb') as stream:
        raw = stream.read(LARGE_SCAN_MAX_BYTES + 1)
    if len(raw) > LARGE_SCAN_MAX_BYTES:
        raise UsageError('over the search limit')
    return raw


def search(root, pattern, snapshot, work=None, max_hits=DEFAULT_MAX):
    root = Path(root).expanduser().resolve(strict=True)
    try:
        regex, whole = re.compile(pattern), re.compile(pattern, re.M)
    except re.error as error:
        raise UsageError(f'Invalid regular expression: {error.msg}') from None
    listed, line_by_line = {e['file'] for e in snapshot['entries']}, bool(LOOKS_AROUND.search(pattern))

    def worth_masking(text):
        return any(map(regex.search, source_lines(text))) if line_by_line else whole.search(one_newline(text))

    def report(truncated):
        return {'hits': hits, 'truncated': truncated, 'skipped': skipped, 'outside_scope': sorted({h['file'] for h in hits} - listed)}
    hits, skipped = [], [row for row in snapshot['errors'] if row['file'] not in listed]
    for entry in whole_project(snapshot, work):
        rel = entry['file']
        try:
            raw = plain(root, rel)
            if not worth_masking(raw.decode('utf-8', 'replace')):
                continue
            rows = masked_text(rel, raw) if entry.get('large') else safe_source(root, rel)[1]
        except (OSError, ValueError) as error:
            skipped.append({'file': rel, 'reason': str(error) if isinstance(error, UsageError) else type(error).__name__})
            continue
        for row in rows:
            if not regex.search(row['text']):
                continue
            hits.append({'file': rel, 'line': row['line'], 'text': row['text'], 'masked': bool(row['kinds'])})
            if len(hits) >= max_hits:
                return report(True)
    return report(False)
