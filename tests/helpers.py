"""Shared by the tests: where the tools are, small projects, a finished review to break in one place at a time, and short ways to run the tools."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SKILL, ULTRA = REPO / 'skills' / 'hj-review', REPO / 'skills' / 'hj-review-ultra'
SCRIPTS = SKILL / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from _review_common import digest, receipt_name, safe_source  # noqa: E402
from build_manifest import build  # noqa: E402
from init_review import initialize  # noqa: E402
from report_pages import documents  # noqa: E402
from review_state import record_read  # noqa: E402
from validate_report import check_data  # noqa: E402


def excerpt(root, file, start, end, work=None, worker=None):
    """Lines as evidence, with the receipt that a tool leaves after printing them."""
    data, rows = safe_source(root, file)
    result = {'file': file, 'start': start, 'end': end, 'quote': '\n'.join(r['text'] for r in rows[start - 1:end]), 'sha256': digest(data)}
    if work:
        record_read(work, worker, {**result, 'bytes': len(result['quote'].encode()), 'receipt': receipt_name(worker)})
    return result


def run(script, *args, skill=SKILL, **more):
    """Run a tool as a user would. -B keeps the tests from leaving __pycache__ in the skill folder. The tools have to choose UTF-8 themselves, so the tests do not."""
    more['env'] = {**(more.get('env') or os.environ), 'PYTHONUTF8': '0'}
    return subprocess.run([sys.executable, '-B', str(skill / 'scripts' / script), *map(str, args)], capture_output=True, text=True, encoding='utf-8', **more)


class ProjectCase(unittest.TestCase):
    """An empty project folder to fill."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.root, self.out = self.base / 'source', self.base / 'reports'
        self.root.mkdir()

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode('utf-8'))  # the same line ends on every system
        return path

    def git(self, *args, day=None):
        return subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false', '-c', 'core.autocrlf=false', *args],
                              check=True, capture_output=True, text=True, encoding='utf-8', env={**os.environ, **({'GIT_AUTHOR_DATE': day, 'GIT_COMMITTER_DATE': day} if day else {})}).stdout

    def commit(self, message='base', day=None):
        """Commit everything, and make a repository first if there is none."""
        if not (self.root / '.git').exists():
            self.git('init', '-q', '-b', 'main')
        self.git('add', '-A')
        self.git('commit', '-q', '--allow-empty', '-m', message, day=day)

    def build(self, **scope):
        return build(self.root, **scope)


class ReviewCase(ProjectCase):
    """One small file and a finished review of it: everything read, one promise followed."""

    def setUp(self):
        super().setUp()
        self.put('app.py', 'def total(items):\n    return sum(items)\n')
        self.begin()

    def begin(self, **scope):
        """Start (again) and fill in what a reviewer would have found."""
        self.path = initialize(self.root, 'test-model', 'test fixture', self.out, **scope)
        self.work = self.path.with_suffix('.work')
        self.data = json.loads(self.path.read_text(encoding='utf-8'))
        self.data.update(summary='Checked input and output of the sum function by reading.', limitations=['The real product was not run.'])
        for row in self.data['coverage']:
            total = next((e['lines'] for e in self.snapshot()['entries'] if e['file'] == row['file'] and not e.get('large')), 0)
            if total:
                excerpt(self.root, row['file'], 1, total, self.work)
                row['ranges'] = [[1, total]]
        first = next(row['file'] for row in self.data['coverage'] if row['ranges'])
        self.data['flows'] = [{'id': 'FLOW-1', 'expected': 'Adds up the items', 'basis': 'Name of the function', 'condition': 'List of numbers', 'result': 'The sum comes back',
                               'evidence': [excerpt(self.root, first, 1, 1, self.work)]}]
        if scope.get('base'):
            self.data['impact'] = {'api': 'Same input', 'config': 'Same settings', 'deploy': 'Same deployment'}
        return self.data

    def snapshot(self):
        return json.loads(self.path.with_suffix('.manifest.json').read_text(encoding='utf-8'))

    def validate(self, **changes):
        return check_data({**self.data, **changes}, self.out, self.root)

    def refused(self, needle, **changes):
        errors = self.validate(**changes)['errors']
        self.assertTrue(any(needle in e for e in errors), errors)

    def finding(self, **fields):
        return {'id': 'w1-1', 'worker': 'w1', 'title': 'Example', 'priority': 'P2', 'status': 'accepted', 'condition': 'When it happens', 'impact': 'What the user sees',
                'recommendation': 'What to change', 'why': 'The way there', 'against': 'Nothing stops it',
                'evidence': [{**excerpt(self.root, 'app.py', 1, 1, self.work), 'anchor': 'def total'}], **fields}

    def pages(self, **changes):
        """The three pages as texts."""
        data = {**self.data, **changes}
        result = check_data(data, self.out, self.root)
        self.assertEqual(result['errors'], [])
        return list(documents(data, result, self.path.with_suffix('.md')).values())
