#!/usr/bin/env python3
"""Compare versions of the skill on code with planted bugs, without letting anybody see which finding came from where. Calls no AI.

  pool   <folder> old-1=claude-review-0915-data.json new-1=claude-review-1010-data.json ...
         Shuffles the findings of all runs into <folder>/pool.json under new numbers. Where each one came from is only in <folder>/key.json: keep that from the judges.
         A run is the -data.json of a report, or a list like [{"at": ["src/a.py:10-12"], "text": "what goes wrong"}] for a review in another form.
  count  <folder> judged.json [--bugs answers.json]
         Joins the verdicts of a judge with the key and prints one line per run.

A judge gets the pool, the code and the planted bugs, and returns [{"id": "C001", "verdict": "real", "bug": "B03", "issue": "short name", "severity": "P2"}, ...]:
  verdict real, trivial (true, but nobody would notice), false or undecided; bug is the number of a planted bug, or null for another real problem; the same problem gets the same
  issue name everywhere.
How a fair test is set up: docs/evaluation.md
"""
import argparse
import json
from pathlib import Path
import random
import re

REVIEWER = re.compile(r'\b(?:w\d{1,2}|lead)-\d+\b')  # a name of the skill in a text would tell the judge where it came from


def findings_of(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if isinstance(data, list):
        return [{'at': list(row['at']), 'text': row['text'], 'open': bool(row.get('open'))} for row in data]
    rows = []
    for f in data['findings']:
        if f['status'] != 'rejected':
            rows.append({'at': [f"{e['file']}:{e['start']}-{e['end']}" for e in f['evidence']], 'text': ' '.join((f['title'], f['condition'], f['impact'], f['why'])), 'open': f['status'] == 'needs_check'})
    return rows


def pool(folder, runs):
    names = [name for name, _ in runs]
    if len(set(names)) != len(names):
        raise SystemExit('Every run needs a name of its own')
    rows = [(name, number, row) for name, path in runs for number, row in enumerate(findings_of(path), 1)]
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    random.SystemRandom().shuffle(rows)
    key, listing = {}, []
    for n, (name, number, row) in enumerate(rows, 1):
        key[f'C{n:03}'] = {'run': name, 'number': number, 'open': row['open']}
        listing.append({'id': f'C{n:03}', 'at': row['at'][:4], 'claim': REVIEWER.sub('', row['text'])[:1200]})
    for name, content in (('pool.json', listing), ('key.json', {'runs': names, 'findings': key})):
        (folder / name).write_text(json.dumps(content, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return {'findings': len(rows), 'runs': {name: sum(k['run'] == name for k in key.values()) for name in names}}


VERDICTS = ('real', 'trivial', 'undecided', 'false')


def count(folder, judged, bugs=None):
    key = json.loads((Path(folder) / 'key.json').read_text(encoding='utf-8'))
    rows = {row['id']: row for row in judged}
    missing = sorted(key['findings'].keys() ^ rows.keys())
    if missing or len(rows) != len(judged):
        raise SystemExit(f'Every finding needs exactly one verdict. Check: {", ".join(missing[:20]) or "an id that is there twice"}')
    wrong = [i for i, r in rows.items() if r['verdict'] not in VERDICTS or r.get('bug') and r['verdict'] != 'real']
    if wrong:
        raise SystemExit(f'verdict is {", ".join(VERDICTS)}, and only a real finding can be a planted bug. Check: {", ".join(wrong[:20])}')
    if bugs is None and any(r.get('bug') for r in judged):
        raise SystemExit('Pass the planted bugs with --bugs. Without them, nobody would notice a bug that every run missed')
    planted = [b['id'] for b in bugs or []]
    table = []
    for run in key['runs']:
        mine = [rows[i] for i, k in key['findings'].items() if k['run'] == run]
        found = {r['bug'] for r in mine if r.get('bug')}
        unknown = found - set(planted)
        if unknown:
            raise SystemExit(f'Unknown bug: {", ".join(sorted(unknown))}')

        def issues(verdict, *severity):
            return {r['issue'] for r in mine if r['verdict'] == verdict and not r.get('bug') and (not severity or r.get('severity') in severity)}
        table.append({'run': run, 'findings': len(mine), 'planted': len(found), 'of': len(planted), 'missed': [b for b in planted if b not in found], 'other_real': len(issues('real')),
                      'other_real_P1_P2': len(issues('real', 'P1', 'P2')), **{verdict: len(issues(verdict)) for verdict in VERDICTS[1:]}, 'said_twice': len(mine) - len({r.get('bug') or r['issue'] for r in mine})})
    return table


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = ap.add_subparsers(dest='command', required=True)
    first = commands.add_parser('pool', help='Shuffle the findings of all runs into one list')
    first.add_argument('folder', help='A new folder')
    first.add_argument('runs', nargs='+', metavar='NAME=FILE')
    second = commands.add_parser('count', help='Join the verdicts of a judge with the runs')
    second.add_argument('folder')
    second.add_argument('judged')
    second.add_argument('--bugs', help='The planted bugs: a list with id, or {"bugs": [...]}')
    args = ap.parse_args()
    if args.command == 'pool':
        print(json.dumps(pool(args.folder, [run.split('=', 1) for run in args.runs])))
        return
    bugs = json.loads(Path(args.bugs).read_text(encoding='utf-8')) if args.bugs else None
    for row in count(args.folder, json.loads(Path(args.judged).read_text(encoding='utf-8')), bugs['bugs'] if isinstance(bugs, dict) else bugs):
        print(json.dumps(row, ensure_ascii=False))


if __name__ == '__main__':
    main()
