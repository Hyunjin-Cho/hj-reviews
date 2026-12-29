#!/usr/bin/env python3
"""Build a sample report without any AI. A fixed review of examples/save-cancel runs through the same tools as a real one."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / 'examples/save-cancel'
LEAD = ROOT / 'skills/hj-review/scripts/lead.py'


def lead(*args):
    done = subprocess.run([sys.executable, '-B', LEAD, *map(str, args)], text=True, encoding='utf-8', capture_output=True)
    if done.returncode:
        raise SystemExit(done.stdout + done.stderr)
    return done.stdout


def first(output):
    return json.JSONDecoder().raw_decode(output)[0]


def main():
    texts = json.loads((EXAMPLE / 'review.json').read_text(encoding='utf-8'))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=sorted(texts), default='en')
    language = parser.parse_args().language
    say = texts[language]

    base = Path(tempfile.mkdtemp(prefix='hj-demo-')).resolve()
    try:
        report = build(base, language, say)
    except BaseException:
        shutil.rmtree(base, ignore_errors=True)
        raise
    print(report.read_text(encoding='utf-8'))
    print(report)


def build(base, language, say):
    source = base / 'save-cancel'
    source.mkdir()
    shutil.copyfile(EXAMPLE / 'save.py', source / 'save.py')
    seen = subprocess.run([sys.executable, '-I', '-B', 'save.py'], cwd=source, text=True, encoding='utf-8', capture_output=True).stdout.splitlines()
    if seen != ["saved 'new'", "after cancel ''"]:
        raise SystemExit('The example changed. Update examples/save-cancel/review.json')

    (source / 'test_save.py').write_text(
        "import unittest\nfrom save import save\n\n"
        "class SaveTests(unittest.TestCase):\n"
        "    def test_cancel_keeps_text(self):\n"
        "        doc = {'text': 'old'}\n"
        "        save(doc, 'new', cancelled=True)\n"
        "        self.assertEqual(doc['text'], 'old')\n", encoding='utf-8')
    draft = Path(first(lead('start', source, '--tests', '--model', 'example', '--model-source', 'tools/demo.py, no AI', '--language', language,
                            '--output-dir', base / 'reports', '--reviewers', 'alone'))['draft'])
    work = draft.with_suffix('.work')
    lead('next', draft)  # the only page
    (work / 'notes-lead-01.txt').write_text(f"save.py:5-7 | {say['title']}\nsave.py:8 | {say['settled']}\n", encoding='utf-8')
    for _ in range(3):   # look back, the other side of the notes, the form
        lead('next', draft)
    (work / 'result-lead.json').write_text(json.dumps({
        'findings': [{'notes': [1], 'priority': 'P1', 'at': ['save.py:5-8'], 'anchor': "document['text'] = ''", **{k: say[k] for k in ('title', 'condition', 'impact', 'recommendation', 'why', 'against')}}],
        'dropped': [{'note': 2, 'settled_at': 'save.py:8', 'because': say['because']}],
        'flows': [{'expected': say['expected'], 'basis': 'save.py:1', 'condition': say['condition'], 'result': say['result'], 'at': ['save.py:1-8']}],
        'limitations': [say['limitation']]}, ensure_ascii=False), encoding='utf-8')
    lead('next', draft)  # shows the finding next to its source once more
    (work / 'verdicts-01.txt').write_text('lead-1 keep\n', encoding='utf-8')
    lead('next', draft)
    check = subprocess.run([sys.executable, '-B', LEAD.with_name('run_tests.py'), draft, '--root', source,
                            '--', sys.executable, '-B', '-m', 'unittest', 'test_save'], capture_output=True, text=True, encoding='utf-8')
    if check.returncode != 1 or json.loads(check.stdout)['outcome'] != 'fail':
        raise SystemExit('The cancellation example must fail its test. ' + check.stderr)
    (work / 'summary.json').write_text(json.dumps({'summary': say['summary']}, ensure_ascii=False), encoding='utf-8')
    end = first(lead('next', draft))
    if end['status'] != 'partial' or end.get('tests') != ['fail']:
        raise SystemExit(json.dumps(end, ensure_ascii=False))
    return Path(end['report'])


if __name__ == '__main__':
    main()
