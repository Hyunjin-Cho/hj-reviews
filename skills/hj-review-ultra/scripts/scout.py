#!/usr/bin/env python3
"""The desk of the scout: one agent that looks at the project before anybody decides who reviews it, and draws a map of its features (feature_map.py).

2026-12-26: the user opts into a scout after previewing its token allowance. Its map suggests how many reviewers the user is
  offered and what each of them is asked. `lead.py look` creates its folder next to the future reports. Running the same line again and again shows what was measured, then
  the form, and then checks the map: every pattern has to fit a file, nearly all code has to belong to a feature, and no question may stand in two places.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import time
import uuid

from _review_common import SCHEMA, JsonArgumentParser, UsageError, error_reason, load_json, write_new
from evidence import PLACE
from feature_map import ASKS, MOST_FEATURES, MOST_VIEWS, VIEW_LINES, check, fits, home_of, lines_of, load
from init_review import new_stem, output_folder, start_list
from review_state import fingerprint, save_atomic
from reviewer import LANGUAGE_NAMES, PAGE_BYTES, Desk
from sizing import LEAST, SHARE
from texts import command, section

NAME = 'scout'
READ = (0.2, 12_000)
QUIET, LATE = 1_500, 300  # seconds without a trace. With the highest effort an agent may think for a long time between two commands


def begin(seen, model, output_dir, overview, focus=''):
    """Create the folder of the scout. seen: from init_review.gather. Returns the folder."""
    now, target = datetime.now().astimezone(), seen['target']
    out = output_folder(target, model, output_dir, now)
    stem = new_stem(out, model, now, NAME)
    work, (snapshot, _) = out / (stem + '.work'), start_list(seen, seen['scope'])
    snapshot.update(run_id=str(uuid.uuid4()), schema_version=SCHEMA, report_language=seen['scope']['language'], scope_type='scout')
    rows = [{key: row[key] for key in ('file', 'lines', 'score')} for row in seen['now']]
    write_new(work / '.run-id', snapshot['run_id'] + '\n', target)
    write_new(out / (stem + '.manifest.json'), json.dumps(snapshot, ensure_ascii=False) + '\n', target)
    write_new(work / f'assign-{NAME}.json', json.dumps({'worker': NAME, 'position': NAME, 'files': []}) + '\n', target)
    write_new(work / 'measured.json', json.dumps({'overview': overview, 'rows': rows}, ensure_ascii=False) + '\n', target)
    write_new(work / f'brief-{NAME}.md', section('scout', 'brief', root=target, files=f'{len(rows):,}', loc=f"{sum(r['lines'] for r in rows):,}", budget=f"{budget(sum(r['lines'] for r in rows)):,.0f}", line=command('scout.py', work),
                                                 focus=f'\n- The user cares most about this, so show it in risks, questions and views: {focus.strip()}' if focus.strip() else '') + '\n', target)
    return work


def budget(lines):
    return min(int(lines * READ[0]), READ[1])


def prompt(work):
    return {'name': NAME, 'prompt': f'Read {work}/brief-{NAME}.md completely and do exactly what it says.'}


class Scout(Desk):
    def __init__(self, work):
        super().__init__(work, NAME, command('scout.py', work))
        self.measured = load_json(self.path('measured.json'))
        self.map, self.accepted = self.path('map.json'), self.path('accepted.json')

    def read(self):
        """How many different lines it has seen."""
        seen = {}
        for line in (self.path(f'reads-{NAME}.jsonl').read_text(encoding='utf-8').splitlines() if self.path(f'reads-{NAME}.jsonl').is_file() else ()):
            one = json.loads(line)
            seen.setdefault(one['file'], set()).update(range(one['start'], one['end'] + 1))
        return sum(map(len, seen.values()))

    def show(self, places):
        most = budget(sum(r['lines'] for r in self.measured['rows']))
        left, limited = most - self.read(), []
        for place in places:
            match = PLACE.fullmatch(place)
            if left > 0 and match:
                first = max(1, int(match[2]))
                last = min(int(match[3] or first), first + left - 1)
                if last >= first:
                    limited.append(f'{match[1]}:{first}-{last}')
                    left -= last - first + 1
        if limited:
            super().show(limited)
        print(f'\n=== {self.read():,} of about {most:,.0f} lines read' + ('' if self.read() < most else '. That is all. Draw the map with what you know. --find and --files still work'))

    def files(self, patterns=(), limit=PAGE_BYTES):
        """Files with their lines and score, folder by folder."""
        folders, rows = {}, [r for r in self.measured['rows'] if not patterns or any(fits(pattern, r['file']) for pattern in patterns)]
        for row in rows:
            folder, _, name = row['file'].rpartition('/')
            folders.setdefault(folder, []).append(f"{name} {row['lines']}" + (f" (score {row['score']:.0f})" if row['score'] >= 1 else ''))
        out, size = [f"{len(rows):,} files, {sum(r['lines'] for r in rows):,} lines, the number behind each name"], 0
        for number, (folder, names) in enumerate(sorted(folders.items())):
            text = f"{folder or '.'}/: {' · '.join(names)}"
            size += len(text.encode()) + 1
            if size > limit:
                out.append(f'… {len(folders) - number} more folders. List them with --files FOLDER: ' + ', '.join(sorted(folders)[number:number + 40]))
                break
            out.append(text)
        return '\n'.join(out)

    def step(self):
        if self.claim('overview-1'):
            text = json.dumps(self.measured['overview'], ensure_ascii=False, indent=1)
            return print(section('scout', 'overview', overview=f"{text}\n\n{self.files(limit=max(4_000, PAGE_BYTES - len(text.encode())))}"))
        if not self.map.is_file():
            return print(section('scout', 'form', map=self.map, language=LANGUAGE_NAMES.get(self.snapshot['report_language'], 'the language of the user'), features=MOST_FEATURES,
                                 views=MOST_VIEWS, asks=f'{ASKS[0]} to {ASKS[1]}', least=f'{LEAST // 2:,}', most=f'{SHARE:,}', view_lines=f'{VIEW_LINES:,}'))
        try:
            plan, problems = check(load_json(self.map), self.measured['rows'])
        except ValueError as error:
            plan, problems = None, [f'It is not valid JSON: {str(error)[:200]}']
        if problems:
            return print(section('scout', 'repair', map=self.map, problems='\n- '.join(problems[:30])))
        from record import receipts_by_file
        shown = receipts_by_file([self.path(f'reads-{NAME}.jsonl')], self.entries) if self.read() else {}
        if not any(row['file'] in shown for row in self.measured['rows']):
            return print('Open core code with --show before submitting the map.')
        files = {r['file'] for r in self.measured['rows']}
        plan.update(target=str(self.root), hashes={file: self.entries[file]['sha256'] for file in files},
                    scout_lines=budget(sum(r['lines'] for r in self.measured['rows'])))
        save_atomic(self.accepted, plan)
        rest = [r for r in self.measured['rows'] if r['file'] not in home_of(plan)]
        return print(json.dumps({'status': 'done', 'features': len(plan['features']), 'views': len(plan['views']), **({'files_in_no_feature': len(rest), 'their_lines': lines_of(rest)} if rest else {}),
                                 'next': f'You are finished. Answer with this path: {self.accepted}'}, ensure_ascii=False))

    # ---- for the lead
    def wait(self, seconds):
        """The accepted map, or None while there is none yet."""
        end = time.monotonic() + seconds
        while not self.accepted.is_file():
            if time.monotonic() >= end:
                return None
            time.sleep(min(2, max(0.1, end - time.monotonic())))
        return load(self.accepted)

    def silent(self):
        """True when the scout has left no trace for so long that somebody should look."""
        traces = [p.stat().st_mtime for p in (self.map, self.path(f'reads-{NAME}.jsonl'), *self.claims.iterdir()) if p.exists()]
        return time.time() - max(traces, default=self.source.stat().st_mtime) > (QUIET if traces else LATE)


def main():
    ap = JsonArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('work', help='The folder of the scout, as in its brief')
    group = ap.add_mutually_exclusive_group()
    group.add_argument('--show', nargs='+', metavar='PATH:START-END', help='Read these places')
    group.add_argument('--find', metavar='REGEX', help='Search the whole project')
    group.add_argument('--files', nargs='+', metavar='FOLDER|PATTERN', help='List files with their lines')
    args = ap.parse_args()
    try:
        scout = Scout(args.work)
        if args.show:
            scout.show(args.show)
        elif args.find:
            scout.find(args.find)
        elif args.files:
            print(scout.files(args.files))
        else:
            scout.step()
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'error', 'note': error_reason(error)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
