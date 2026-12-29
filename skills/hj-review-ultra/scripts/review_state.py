"""The work folder of one review: find it safely, write its small state files and reading receipts safely."""
from datetime import datetime
import json
from pathlib import Path
import os
import stat
import tempfile

from _review_common import UsageError, append_receipt, digest, load_json, load_receipts, receipt_name, receipt_run
from ranges import ranges_valid


def recorded_tests(work, run_id):
    """Test results for this review, in the order in which the commands finished."""
    results = []
    for path in sorted(work.glob('run-*.json')):
        if path.is_symlink():
            raise UsageError('Test receipt links are not read')
        receipt = load_json(path)
        if receipt['run_id'] != run_id:
            raise UsageError('Test receipt from a different review')
        results.append(receipt['check'])
    return results


def fingerprint(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())


def workdir(base, data):
    """Only the adjacent, run-specific work directory may receive sidecars."""
    base = Path(base).resolve()
    name = data['snapshot']
    stem = name.removesuffix('.manifest.json')
    if not stem or stem == name or Path(name).name != name:
        raise UsageError('Invalid review file layout')
    folder = base / (stem + '.work')
    if (folder.is_symlink() or not folder.is_dir() or
            folder.resolve().is_relative_to(Path(data['target']).resolve())):
        raise UsageError('Invalid review work folder')
    if receipt_run(folder) != data['run_id']:
        raise UsageError('Review run mismatch')
    return folder


def save_atomic(path, obj):
    """Same-directory replace. Do not follow an existing link or truncate a hard link."""
    if path.is_symlink():
        raise UsageError('Invalid checkpoint link')
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.hj-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(obj, stream, ensure_ascii=False, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def lead_receipts(work, alone):
    """What the lead has seen: the source next to the findings and its own lookups. Who reviews alone has also read the pages."""
    return [work / receipt_name(reader) for reader in ((None, 'lead') if alone else (None,))]


def record_read(work, worker, result):
    """A receipt for lines that were printed: only these count as read."""
    fields = {key: result[key] for key in ('file', 'start', 'end', 'sha256', 'bytes')}
    append_receipt(work, {**fields, 'worker': worker, 'at': datetime.now().astimezone().isoformat(timespec='seconds')}, result['receipt'])


def context_name(reader):
    """Explicit lookups outside the review. Never part of reads*.jsonl or evidence."""
    return 'context-' + receipt_name(reader)


def context_ranges(work, reader, include_checks=False):
    """Complete outside lines. Automatic excerpts may settle a note but never fold the first explicit lookup."""
    path = work / context_name(reader)
    if path.is_symlink():
        raise UsageError('Context links are not read')
    run_id, seen = receipt_run(work), {}
    for row in load_receipts(path):
        if not isinstance(row, dict) or row.get('run_id') != run_id or row.get('worker') != reader:
            continue
        if row.get('check') and not include_checks:
            continue
        file, sha, ranges, lines = row.get('file'), row.get('sha256'), row.get('ranges'), row.get('lines')
        if isinstance(file, str) and isinstance(sha, str) and type(lines) is int and ranges_valid(ranges, lines):
            seen.setdefault((file, sha), []).extend(ranges)
    return seen


def record_context(work, reader, file, sha, lines, ranges, check=False):
    append_receipt(work, {'worker': reader, 'file': file, 'sha256': sha, 'lines': lines, 'ranges': ranges, 'check': check}, context_name(reader))


def discarded(stream):
    """With stdout on /dev/null nobody received the source, so it does not count as read (2026-12-23)."""
    try:
        here = os.fstat(stream.fileno())
        if os.name == 'nt':  # NUL is a character device like the console, but it has no console mode (2026-12-27)
            import ctypes
            import msvcrt
            console = ctypes.windll.kernel32.GetConsoleMode(ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno())), ctypes.byref(ctypes.c_uint32()))
            return stat.S_ISCHR(here.st_mode) and not console
        null = os.stat(os.devnull)
    except (OSError, ValueError, AttributeError):
        return False
    return (here.st_rdev, here.st_ino, here.st_dev) == (null.st_rdev, null.st_ino, null.st_dev)
