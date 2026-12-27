#!/usr/bin/env python3
"""Run one explicitly authorized test command in a trusted working tree. Never preapprove this tool.

No command is loaded from a project, map, draft or report. The test process runs with the caller's permissions.
Only the argument list, counts and outcome are recorded. The raw output is not part of a review.
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time

from _review_common import KEY_WORD, UsageError, error_reason, load_json, redact_lines, write_new
from build_manifest import changed
from review_state import workdir


SENSITIVE_ARG = re.compile(KEY_WORD + r'$', re.I)
FAILURE = re.compile(r'^(?:FAILED\b|# fail [1-9]|not ok \d+|\*\* TEST FAILED \*\*)|\b[1-9]\d* (?:failed|failures?|errors?)\b'
                     r'|^.{0,4}Test run with \d+ tests?.*? failed\b|^Tests run: \d+, .*?(?:Failures|Errors): [1-9]', re.I | re.M)


def plain_log(text):
    return re.sub(r'\x1b\[[0-9;]*m', '', text).replace('\r', '')


def test_count(log):
    """Recognize runner summaries, never a stray 'N passed' or a snapshot count."""
    text = plain_log(log)
    # A wrapper can exit zero even after one of its suites failed.
    if FAILURE.search(text):
        return 0
    counts = []
    for n, detail in re.findall(r'^Ran (\d+) tests? in [\d.]+s\s*\nOK(?: \(([^\n]*)\))?$', text, re.M):
        skipped = re.search(r'skipped=(\d+)', detail)
        counts.append(int(n) - (int(skipped[1]) if skipped else 0))
    suites = re.findall(r'Executed (\d+) tests?, (?:with (\d+) tests? skipped and |with )0 failures?', text)
    if suites:
        n, skipped = suites[-1]  # last XCTest row is the aggregate
        counts.append(int(n) - int(skipped or 0))
    for pattern in (r'^(?:=+ )?(\d+) passed(?:, \d+ (?:warnings?|skipped|deselected|xfailed|xpassed|rerun))* in [\d.]+s\b',
                    r'^# pass (\d+)\s*$', r'^Test[s]?:\s+(\d+) passed,\s*\d+ total\b',
                    r'^.{0,4}Test run with (\d+) tests?.*? passed\b', r'^Tests run: (\d+), Failures: 0, Errors: 0, Skipped: 0\b'):
        counts.extend(int(n) for n in re.findall(pattern, text, re.M))
    return max(counts, default=0)


def execute(root, argv, timeout):
    with tempfile.TemporaryFile() as log:
        try:
            process = subprocess.Popen(argv, cwd=root, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                       shell=False, start_new_session=True)
        except OSError as error:
            return 'blocked', f'Cannot launch ({type(error).__name__})'
        try:
            code = process.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
            with contextlib.suppress(ProcessLookupError):
                if os.name == 'posix':
                    os.killpg(process.pid, signal.SIGKILL)
                else:  # with everything it started, as above
                    subprocess.run(['taskkill', '/F', '/T', '/PID', str(process.pid)], capture_output=True)
                    process.kill()
            process.wait()
            if isinstance(error, KeyboardInterrupt):
                raise
            return 'blocked', f'Timeout ({timeout}s)'
        if code:
            return ('blocked' if code == 5 and any(Path(arg).name in ('pytest', 'unittest') for arg in argv) else 'fail'), f'exit {code}'
        # Check the entire output for failure, keeping just a bounded tail for the final count.
        remaining = log.tell()
        log.seek(0)
        tail = b''
        while remaining:
            block = log.read(min(remaining, 65536))
            if not block:
                break
            remaining -= len(block)
            if FAILURE.search(plain_log((tail[-512:] + block).decode('utf-8', errors='replace'))):
                return 'fail', 'exit 0, failure reported by test runner'
            tail = (tail + block)[-65536:]
        count = test_count(tail.decode('utf-8', errors='replace'))
        if not count:
            return 'blocked', 'exit 0, no supported positive test count'
        return 'pass', f'exit 0, tests reported: {count}'


def main():
    from validate_report import start_list, drift
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('draft', type=Path)
    parser.add_argument('--root', required=True, type=Path, help='Trusted project whose tests were authorized')
    parser.add_argument('--timeout', type=int, default=300)
    supplied = sys.argv[1:]
    split = supplied.index('--') if '--' in supplied else len(supplied)
    args, argv = parser.parse_args(supplied[:split]), supplied[split + 1:]
    if not argv or not 1 <= args.timeout <= 3600:
        parser.error('Provide -- followed by the approved test command. Timeout must be 1 to 3600 seconds.')
    root = args.root.expanduser().resolve(strict=True)
    draft = args.draft.expanduser().resolve(strict=True)
    data = load_json(draft)
    snapshot = start_list(data, draft.parent, root)
    work = workdir(draft.parent, data)
    if not snapshot.get('contract', {}).get('tests') or draft.with_suffix('.work') != work:
        raise UsageError('Pass the original draft of a review started with --tests')
    command = shlex.join(argv)
    if (any((arg.startswith('-') or '=' in arg) and SENSITIVE_ARG.search(arg.partition('=')[0]) for arg in argv)
            or any(row['kinds'] for row in redact_lines(command))
            or '\n' in command or '\r' in command):
        raise UsageError('Use a single command without secrets. Its arguments will appear in the report.')

    def unchanged():
        moved, now = changed(snapshot)
        errors, _ = drift(snapshot, now, moved)
        if errors:
            raise UsageError('Code differs from the review. Start again. ' + errors[0])

    unchanged()
    outcome, result = execute(root, argv, args.timeout)
    unchanged()
    item = dict(command=command, outcome=outcome, result=result)
    write_new(work / f'run-{time.time_ns()}.json', json.dumps({'run_id': snapshot['run_id'], 'check': item}) + '\n', root)
    print(json.dumps(item))
    return {'pass': 0, 'fail': 1, 'blocked': 2}[outcome]


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError) as error:
        sys.exit(f'Cannot record test run: {error_reason(error)}')
