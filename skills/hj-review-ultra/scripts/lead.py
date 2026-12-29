#!/usr/bin/env python3
"""The desk of the lead: three commands for a whole review. Every output ends with what to do next, so there is no procedure to remember.

  lead.py look  <target> --model M --language L [scope]      measures the project. From 5,000 lines on it offers --scout, and `look ... --map FOLDER` waits for its map and
                                                             shows the choices. Writes nothing into the project
  lead.py start <target> ...the same... --reviewers N|alone --approval "their words"  creates the record and one brief per reviewer
  lead.py next  <draft>                                                              again and again: wait, judge the findings, write the summary, get the report

2026-12-23 (v10): before, the lead read 60,000 characters of rules, ran about 15 different tools and edited JSON by hand. Now the tools keep the state. Everything a
  reviewer or the lead decides is a small file in the .work folder, and the report is computed from those files each time. So a review survives a summarized context,
  a lost agent and a closed session: run `next` again.
"""
import argparse
from collections import Counter
import contextlib
from functools import cached_property
import io
import json
import math
from pathlib import Path
import re
import shlex
import sys
import time

from _review_common import JsonArgumentParser, UsageError, error_reason, load_json, skill_config, valid_receipts, write_new
from assignment import assignment_of, by_theme, follow_paths, label_of, rows_of, stacks, team_of, work_of, workers as make_team, write_files
from decide import apply, candidate_text, groups, wrong_verdicts
from feature_map import covers, home_of, lines_of, load, within, worth_a_scout
from i18n import msg
from init_review import initialize, preview, record_of, scope_arguments, scope_of, scope_words
from quality import cites_line, thin
from record import filled, join, receipts_by_file
from report_pages import ReviewPages, free_revision, publish
from review_state import discarded, fingerprint, lead_receipts, record_read, recorded_tests, save_atomic
from reviewer import LANGUAGE_NAMES, PAGE_BYTES, Desk, lookup_options
from scout import Scout, begin, budget as scout_budget, prompt as scout_prompt
from sizing import LEAST, SHARE, choice, estimate, one_review, options, route, seats, size_of, split_parts, tokens
from steering import notice
from texts import arguments, command, section
from validate_report import check_data, check_pages, start_list

WAIT, LONGEST = 100, 540         # seconds. Claude Code stops a command after 120 by default and 600 at most
QUIET = 900                      # a reviewer that wrote nothing for this long needs a look
LATE = 300                       # and one that never began, this long after it was handed out
VERDICT = re.compile(r'^[\W_]*(?P<id>[a-z0-9][a-z0-9-]*-\d+)\W*?\s+(?P<verdict>keep|drop|same|check)\b[\s:]*(?P<priority>P[123]\b)?[\s:]*(?P<rest>.*)$', re.I)


def millions(pair):
    return '-'.join(f'{n / 1_000_000:.1f}M' if n >= 950_000 else f'{n // 1000}k' for n in pair) + ' tokens'


# What a choice means for the result, as measured (references/method.md)
CHOICES = {'recommended': 'recommended', 'saving': 'fewer tokens, and it finds a little less', 'thorough': 'finds the most, above all more minor problems', 'start small': 'start small'}


MAP = 'map.json'  # in the .work folder of a review: the map it was shared out with


def choice_text(name, one, lines, mapped=False, scout_lines=0, budget=None):
    total = estimate(one['tokens'], one['workers'], scout_lines)
    cost = {'cost': millions(total)}
    if budget:
        cost.update(within_budget=total[1] <= budget, upper_tokens=total[1])
    if not one['workers'] and name != 'start small':
        return {'reviewers': 'alone', 'what': f'no agents: you read all {lines:,} lines yourself', **cost}
    others = f". In addition {one['read_again']} of them each follow a risky way across the features, from another angle" if mapped and one['read_again'] else ''
    if name == 'start small':
        return {'reviewers': one['workers'] or 'alone', 'what': f"{CHOICES[name]}: only the riskiest {one['actual']:,} of {lines:,} lines now{others}. The rest waits for later reviews", **cost, 'add_to_start': f"--lines {one['limit']}"}
    return {'reviewers': one['workers'], 'what': f"{CHOICES[name]}: every line is read once, about {one['lines_per_worker']:,} lines each{others}", **cost}


def workload(rows, plan):
    if not plan:
        return None, None
    inside, lines = within(plan, [r['file'] for r in rows]), {r['file']: r for r in rows}
    return work_of(rows, inside), [lines_of(lines[file] for file in view['files']) for view in inside['views']]


def offers(rows, limit, plan, without=(), scout_lines=0, budget=None, stay=False):
    """The choices for this code as the user should see them."""
    size = size_of(rows)
    found = options(size, limit, *workload(rows, plan))
    lines = sum(r['lines'] for r in rows)
    # Price the actual whole files and views that start would assign, not a hypothetical slice.
    if 'start small' in found and 'start small' not in without:
        requested = found.pop('start small')['lines']
        parts = split_parts(rows, requested)
        if parts and parts[0][0]['lines'] <= requested:
            first = parts[0]
            cap = route(skill_config(), requested, stay)['max_workers']
            choices = options(size_of(first), cap, *workload(first, plan))
            selected = choices.get('recommended') or choices['alone']
            found['start small'] = dict(selected, actual=sum(r['lines'] for r in first), limit=requested)
        else:
            found['alone'] = choice(size, 0)
    if 'alone' not in found and 'alone' not in without:
        # Keep the solo option when the full part would be unaffordable with any team.
        solo_fits = budget and estimate(tokens(1, size), False, scout_lines)[1] <= budget
        if 'start small' in without or (solo_fits and all(estimate(one['tokens'], one['workers'], scout_lines)[1] > budget
                                                         for name, one in found.items() if name != 'start small')):
            found['alone'] = choice(size, 0)
            if len(found) > 4 and 'start small' not in without:
                found.pop('thorough', None)
    return [choice_text(name, one, lines, bool(plan), scout_lines, budget) for name, one in found.items() if name not in without], found


def map_of_series(report, rows, snapshot):
    """The map of the review before this one, when it also knows the code that is left."""
    path = record_of(report)[1] / MAP if report else None
    if path is None or not path.is_file():
        return None
    plan = load(path)
    return plan if covers(plan, rows, snapshot) else None


def review_flags(args):
    return (['--deep'] if args.deep else []) + (['--tests'] if args.tests else []) + (['--budget', str(args.budget)] if args.budget else [])


# Only planning settings. Never replay approval, an executable, a reviewer count or an output path.
SERIES_OPTIONS = ('only', 'lines', 'read_all', 'add_ext', 'add_file', 'exclude', 'include_hidden', 'no_gitignore',
                  'stay', 'budget', 'deep', 'tests', 'no_scout', 'focus')


def restore_series(args):
    data, work = record_of(args.after)
    snapshot = start_list(data, work.parent, Path(args.root).expanduser().resolve(strict=True))
    saved = snapshot.get('contract', {}).get('series')
    if saved is None:
        return  # reports from before the series settings were recorded
    latest = load_json(work / 'lead.json').get('report') or {}
    if latest.get('mark') != fingerprint(data):
        raise UsageError('This report was edited or superseded. Use the latest unedited report for this draft.')
    for key in SERIES_OPTIONS:
        if key == 'no_scout' and (args.map or getattr(args, 'scout', False)):
            continue
        value = getattr(args, key)
        if key in saved and (value is None or value is False or value == ''):
            setattr(args, key, saved[key])
    if data.get('part_status') == 'partial':
        args.retry = {'draft': str(work.with_suffix('.json')), 'reason': 'Previous part incomplete. No credit for this part yet.'}


def check_budget(args, total):
    if args.budget and total[1] > args.budget:
        raise UsageError(f'Upper estimate {total[1]:,} exceeds --budget {args.budget:,}. Try fewer reviewers, --no-scout, --only or --lines.')


def wait_for_map(args):
    """The map of the scout. None after saying that it is not there yet."""
    scout = Scout(args.map)
    plan = scout.wait(args.seconds)
    if plan is None:
        late = scout.silent()
        print(json.dumps({'status': 'waiting', 'scout': 'no trace for a long time' if late else 'working', **({'start_again': scout_prompt(scout.work)} if late else {})}, ensure_ascii=False))
        print('\n' + section('lead', 'scout silent' if late else 'scout waiting'))
    return plan


def look(args):
    if not 0 <= args.seconds <= LONGEST:
        raise UsageError(f'--seconds takes 0 to {LONGEST}')
    plan = wait_for_map(args) if args.map else None
    if args.map and plan is None:
        return
    seen = preview(args.root, args.model, args.output_dir, **scope_of(args))
    route, now, parts, rows = seen['routing'], seen['now'], seen['parts'], seen['gathered']['now']
    cap = route['max_workers']
    snapshot = seen['gathered']['snapshot']
    if not args.scout and not args.no_scout:
        plan = plan or map_of_series(args.after, rows, snapshot)
    if plan and not covers(plan, rows, snapshot):
        raise UsageError('This map is about other code than this scope. Run look again without --map.')
    again, focus = scope_words(args) + review_flags(args), ['--focus', args.focus] if args.focus.strip() else []
    out = {'status': 'preview', 'project': Path(seen['target']).name, 'skill': route['skill'], **({'moved': route['note']} if route.get('note') else {}),
           'read_line_by_line': f"{seen['to_read']['files']:,} files, {seen['to_read']['loc']:,} lines",
           'not_read_line_by_line': {k: v for k, v in seen['map'].pop('kinds').items() if k in seen['set_aside']},
           'left_out': [f"{row['kind']}: {row['files']} files, e.g. {row['sample'][0]}" for row in seen['left_out'][:8]],
           **({'change': {'base': seen['change']['base'], 'files': len(seen['change']['files']), 'deleted': seen['change']['deleted'][:20]}} if seen.get('change') else {}),
           **({'read_in_earlier_reviews': f"{seen['read_before']['files']:,} files, {seen['read_before']['loc']:,} lines"} if seen['read_before']['files'] else {}),
           **({'changed_since_then': f"{len(seen['changed_since'])} files, so they are read again: {', '.join(seen['changed_since'][:8])}"} if seen['changed_since'] else {})}
    if seen['unfinished']:
        out['earlier_review'] = {'report': seen['unfinished']['report'], 'left_for_later': f"{seen['unfinished']['lines']:,} lines", 'to_go_on_add': arguments('--after', seen['unfinished']['report'])}
    if getattr(args, 'retry', None):
        out['retry'] = args.retry
    earlier = section('lead', 'look earlier') + ' ' if seen['unfinished'] else ''
    if 'retry' in out:
        earlier += section('lead', 'retry') + ' '
    if not plan and not args.no_scout and worth_a_scout(now['loc']):
        allowance = scout_budget(now['loc'])
        out['scout_option'] = {'lines': allowance, 'cost': millions(tokens(1, allowance)), 'command': command('lead.py', 'look', *again, *focus, '--scout')}
        if args.budget:
            out['scout_option']['within_budget_alone'] = estimate(tokens(1, now['size']), False, allowance)[1] <= args.budget
    if args.scout:
        if 'scout_option' not in out:
            raise UsageError('A scout needs at least 5,000 actual lines in this part. Run look without --scout.')
        check_budget(args, estimate(tokens(1, now['size']), False, allowance))
        del out['scout_option']['command']
        work = begin(seen['gathered'], args.model, args.output_dir, {key: seen['map'][key] for key in ('read_first', 'entry_points', 'areas', 'hot_files', 'links', 'note')}, args.focus)
        out.update(status='scouting', warnings=seen['warnings'], start_now=scout_prompt(work), then_run=command('lead.py', 'look', *again, *focus, '--map', work))
        print(json.dumps(out, ensure_ascii=False, indent=1))
        print('\n' + section('lead', 'scout', earlier=earlier))
        return
    scout_lines = plan['scout_lines'] if args.map else 0
    out['estimates'] = {'lead_if_delegated': millions(tokens(1, 0)), 'scout_included': millions(tokens(1, scout_lines)) if scout_lines else None,
                        'note': 'Planning ranges for this part including overhead. Actual usage can exceed them.'}
    if args.budget:
        out['budget'] = args.budget
    choices, found = offers(rows, cap, plan, ('start small',) if args.lines or args.base else (), scout_lines, args.budget, args.stay)
    if plan:
        plan = within(plan, [r['file'] for r in rows])
        lines = {r['file']: r['lines'] for r in rows}
        out['project_is'] = plan['about']
        out['features'] = [f"{one['name']} · risk {one['risk']} · {sum(lines[f] for f in one['files']):,} lines · a bug here costs: {one['loses']}" for one in plan['features']]
        best = found.get('recommended')
        out['team_if_recommended'] = [f"{one['worker']}: {label_of(one)} · {sum(r['lines'] for r in one['rows']):,} lines"
                                      for one in team_of(rows, best['read_once'], best['read_again'], plan)] if best else []
    else:
        out.update(seen['map'])
    out.update(options=choices, warnings=seen['warnings'])
    if seen.get('developer'):
        less = seen['developer']
        limit, rest, leave_out = less['routing']['max_workers'], less['rest'], shlex.join(['--exclude', *(f'./{name}' for name in less['folders'])])
        many = len(split_parts(rest, min(one_review(limit), args.lines or one_review(limit))))
        out['probably_not_the_product'] = {
            'folders': ', '.join(less['folders']), 'size': f"{less['files']} files, {less['loc']:,} lines: scripts, tools or examples of the developers, as far as their names tell",
            **({'without_them': f'{many or 1} reviews instead of {parts["count"]}', 'look_again_with': leave_out} if parts else
               {'options_without_them': offers(rest, limit, plan, ('start small', 'alone'), scout_lines, args.budget)[0], 'add_to_start': leave_out})}
    if parts:
        def row(n, one):
            readers = f"{one['workers']} reviewers" if one['workers'] else 'solo'
            return f"{n}: {one['lines']:,} lines, {readers}, top score {one['top_score']}, {one['folders']}"
        out['more_than_one_review'] = {'reviews_for_all_of_it': parts['count'], 'all_together': f"{parts['workers']} delegated assignments, {millions(parts['tokens'])} before optional scouting and extra views",
                                       'in_this_order': [row(n, one) for n, one in enumerate(parts['list'], 1)], 'options_are_for': 'the first one'}
    out['start'] = command('lead.py', 'start', *again, *focus, *(['--map', args.map] if args.map else ['--no-scout'] if args.no_scout else [])) + ' --reviewers <number or alone> --approval "<their own words>"' \
        + ('' if plan else ' --about "<what this project is, in one or two sentences>"')
    print(json.dumps(out, ensure_ascii=False, indent=1))
    more = [section('lead', name, **words) + ' ' for name, words in (('look less', {}), ('look parts', {'count': parts and parts['count'], 'lines': f"{now['loc']:,}"}))
            if {'look less': 'probably_not_the_product', 'look parts': 'more_than_one_review'}[name] in out]
    print('\n' + section('lead', 'look map' if plan else 'look', more=''.join(more) + earlier, ask=section('lead', 'ask')))


def start(args):
    try:
        count = 0 if args.reviewers in ('0', 'alone') else int(args.reviewers)
    except ValueError:
        count = -1
    if count < 0:
        raise UsageError('--reviewers takes a number, or alone')
    if args.concurrency is not None and args.concurrency < 1:
        raise UsageError('--concurrency takes 1 or more')
    if count and not args.approval.strip():
        raise UsageError('--approval needs the words with which the user chose the headcount')
    plan = load(Scout(args.map).accepted) if args.map else None
    named = [name.strip() for name in args.feature]
    if any(not name or name == '*' for name in named) or len(set(named)) != len(named):
        raise UsageError('--feature needs distinct non-empty names')
    args.deep = bool(args.deep or named)
    contract = {'deep': args.deep, 'features': named, 'tests': args.tests, 'verify_drops': True, 'names_texts_to_an_ai': True, 'tells_what_happens': True}
    if not args.base:
        contract['series'] = {key: getattr(args, key) for key in SERIES_OPTIONS if getattr(args, key)}

    def prepare(seen, snapshot):
        nonlocal plan
        rows = seen['now']
        if args.map and not covers(plan, rows, snapshot):
            raise UsageError('This map is about other code. Run look again without --map.')
        if not args.map and not args.no_scout:
            plan = map_of_series(args.after, rows, snapshot)
        contract['mapped'] = bool(plan)
        if named and plan:
            owned = {item['name'] for item in within(plan, [r['file'] for r in rows])['features']}
            if set(named) - owned:
                raise UsageError('Use exact feature names from this part of the map: ' + ', '.join(sorted(owned)))
        elif named and count:
            raise UsageError('Use --reviewers alone for named features without a map, or assign owners with an approved scout.')
        if args.budget:
            selection = choice(size_of(rows), count, *workload(rows, plan))
            check_budget(args, estimate(selection['tokens'], count, plan['scout_lines'] if args.map else 0))
    with contextlib.redirect_stdout(io.StringIO()):
        draft = initialize(args.root, args.model, args.model_source, args.output_dir, reviewers=count, contract=contract, prepare=prepare, **scope_of(args))
    manifest, work = load_json(draft.with_suffix('.manifest.json')), draft.with_suffix('.work')
    root, rows = Path(manifest['target']), rows_of(manifest)
    if not rows:
        raise UsageError('There is no code to read in this scope')
    size, line = size_of(rows), command('lead.py', 'next', draft)
    if plan:
        write_new(work / MAP, json.dumps(plan, ensure_ascii=False) + '\n', root)
        plan, args.about = within(plan, [r['file'] for r in rows]), args.about.strip() or plan['about']
    state = {'version': 1, 'approval': args.approval.strip(), 'about': args.about.strip(), 'concurrency': args.concurrency or count, 'told': {}, 'without': {}, 'reviewers': [],
             'scope': scope_words(args, 'after') + review_flags(args) + (['--no-scout'] if args.no_scout else [])
                      + (['--focus', args.focus] if args.focus.strip() else [])}
    if not count:
        order = [r for share in by_theme(rows, max(1, math.ceil(size / SHARE)), plan) for r in share]
        alone = {'position': 'all', 'rows': order, 'parts': list(plan['features']) if plan else []}
        follow_paths([alone], plan['views'] if plan else [])
        assignment = assignment_of('lead', alone)
        write_new(work / 'assign-lead.json', json.dumps(assignment, ensure_ascii=False) + '\n', root)
        save_atomic(work / 'lead.json', state)
        print(json.dumps({'status': 'started', 'draft': str(draft), 'files': len(rows), 'lines': sum(r['lines'] for r in rows), **left_for_later(draft)}, ensure_ascii=False))
        print('\n' + section('lead', 'started alone', line=line, position=section('reviewer', 'position all'),
                             stack=''.join('\n' + section('reviewer', f'stack {name}') for name in stacks(rows)) + (f'\nThe user cares most about this: {args.focus.strip()}' if args.focus.strip() else '')))
        return
    if plan:
        team = team_of(rows, *seats(size, count, work_of(rows, plan), plan['views']), plan)
    else:
        first, second = seats(size, count)
        team = make_team(rows, first, second, second * LEAST)
    listing = write_files(team, root, work, state['about'], args.focus, plan)
    state['reviewers'] = [{k: one[k] for k in ('worker', 'position', 'files', 'loc', 'pages', 'areas')} for one in listing]
    state['concurrency'] = min(state['concurrency'], len(team))
    lead = Lead(draft, state)
    print(json.dumps({'status': 'started', 'draft': str(draft), 'reviewers': [f"{one['worker']}: {one['position']}, {one['loc']:,} lines, {one['areas']}" for one in listing],
                      **({'note': f'Only {len(team)} shares: there are not enough files for {count}'} if len(team) < count else {}), **left_for_later(draft), 'start_now': lead.hand_out()}, ensure_ascii=False, indent=1))
    print('\n' + section('lead', 'started', line=line))


def left_for_later(draft):
    rest = load_json(draft).get('rest')
    return {'left_for_later_reviews': f"{rest['files']:,} files, {rest['loc']:,} lines"} if rest else {}


class Lead:
    def __init__(self, draft, state=None):
        self.path = Path(draft).expanduser().resolve(strict=True)
        self.work, self.draft = self.path.with_suffix('.work'), load_json(self.path)
        if not isinstance(self.draft, dict) or 'snapshot' not in self.draft or (state is None and not (self.work / 'lead.json').is_file()):
            raise UsageError('Pass the draft that lead.py start created')
        self.state = state or load_json(self.work / 'lead.json')
        self.snapshot = load_json(self.path.with_name(self.draft['snapshot']))
        self.root = Path(self.snapshot['target']).resolve(strict=True)
        self.entries = {e['file']: e for e in self.snapshot['entries']}
        self.language = self.snapshot['report_language']
        self.names = [one['worker'] for one in self.state['reviewers']] or ['lead']
        self.alone = not self.state['reviewers']
        self.line = command('lead.py', 'next', draft)
        if state is not None:
            self.save()

    def save(self):
        save_atomic(self.work / 'lead.json', self.state)

    # ---- reviewers
    def done(self, name):
        return (self.work / f'worker-{name}.json').is_file()

    def open(self):
        return [name for name in self.names if name not in self.state['without'] and not self.done(name)]

    def hand_out(self):
        """The next agents to start, as many as may work at once."""
        waiting = [name for name in self.open() if name not in self.state['told']]
        running = len([name for name in self.open() if name in self.state['told']])
        now = waiting[:max(0, self.state['concurrency'] - running)]
        self.state['told'].update({name: time.time() for name in now})
        self.save()
        return [self.prompt(name) for name in now]

    def again(self, name):
        """A new agent takes over. It has read nothing, so every page without a note is handed out once more."""
        opened = Desk(self.work, name).reopen()
        self.state['without'].pop(name, None)
        self.state['told'][name] = time.time()
        self.save()
        print(json.dumps({'status': 'waiting', 'open_again': f'{opened} pages', 'start_now': [self.prompt(name)]}, ensure_ascii=False, indent=1))

    def prompt(self, name):
        return {'name': name, 'prompt': f'Read {self.work}/brief-{name}.md completely and do exactly what it says.'}

    def activity(self, name):
        """Time of the last trace of a reviewer, or None."""
        traces = [p for pattern in (f'reads-{name}.jsonl', f'notes-{name}-*.txt', f'result-{name}.json', f'taken-{name}') for p in self.work.glob(pattern)]
        return max((p.stat().st_mtime for p in traces), default=None)

    def progress(self, name):
        desk, last = Desk(self.work, name), self.activity(name)
        if last is None:
            return 'handed out, not begun' if name in self.state['told'] else 'waits for a free place'
        return f"{len(desk.claimed('page'))}/{len(desk.pages['pages'])} pages, {len(desk.notes()[0])} notes" + (', writing the result' if (self.work / f'result-{name}.json').is_file() else '')

    def stalled(self):
        now, late = time.time(), []
        for name in self.open():
            last = self.activity(name)
            told = self.state['told'].get(name)
            if (last and now - last > QUIET) or (not last and told and now - told > LATE):
                late.append(name)
        return late

    def wait(self, seconds):
        """True when every reviewer has finished."""
        end, before = time.monotonic() + seconds, len(self.open())
        while self.open():
            new = self.hand_out()
            left = end - time.monotonic()
            if new or left <= 0:
                late = self.stalled()
                print(json.dumps({'status': 'waiting', 'finished': [n for n in self.names if self.done(n)], 'working': {n: self.progress(n) for n in self.open()},
                                  **({'start_now': new} if new else {}), **({'stalled': late} if late else {})}, ensure_ascii=False, indent=1))
                print('\n' + (section('lead', 'stalled') + '\n' if late else '') + section('lead', 'waiting'))
                return False
            time.sleep(min(3, left))
            if len(self.open()) < before and left > 20:  # finished ones free a place: hand it out at once, otherwise go on waiting
                before = len(self.open())
        return True

    # ---- findings
    @cached_property
    def merged(self):
        found = [(f'worker-{name}.json', load_json(self.work / f'worker-{name}.json')) for name in self.names if self.done(name)]
        data, problems = join(self.draft, found, self.root, self.entries, self.work)
        if problems:
            raise UsageError('A result changed after it was accepted. Let that reviewer run its line again: ' + ' / '.join(problems[:5]))
        if not self.alone:
            place = {one['worker']: one for one in self.state['reviewers']}
            data['team'] = [{**row, **{key: place[row['worker']][key] for key in ('position', 'files', 'loc', 'areas')}} for row in data['team']]
            data['mode'], data['approval'] = 'fanout', {'agents': len(self.names), 'record': self.state['approval'],
                                                        'roles': [f"{one['worker']}: {one['position']} · {one['areas']}" for one in self.state['reviewers']]}
        return data

    @cached_property
    def to_judge(self):
        """Findings that touch each other form one group, the most serious first. The lead decides every one. Minor findings of a single reviewer used to go into the report
        unseen, and in the test every wrong finding was one of those: 5 of 32, while all 16 serious ones were right (2026-12-24). Who reviews alone judges the own findings
        too (2026-12-29): before, they went into the report without a second look."""
        return groups(self.merged['findings'])

    def verdicts(self):
        """({id: verdict}, {id: problem}, [other problems]) from all verdict files. A later line for the same id wins, so a wrong line is repaired by a new one."""
        known, found, wrong, other = {f['id']: f for f in self.merged['findings']}, {}, {}, []
        for path in sorted(self.work.glob('verdicts-*.txt')):
            for raw in path.read_text(encoding='utf-8', errors='replace').split('\n'):
                match = VERDICT.match(raw)
                if not match:
                    if raw.strip() and re.search(r'\b(keep|drop|same|check)\b', raw):
                        other.append(f'{path.name}: cannot read "{raw.strip()[:100]}"')
                    continue
                name, verdict, rest = match['id'].lower(), match['verdict'].lower(), match['rest'].strip(' |:-–—\t')
                if name not in known:
                    other.append(f'{path.name}: there is no {name}')
                    continue
                one = {'verdict': verdict}
                if verdict == 'same':
                    one['as'] = (rest.split() or [''])[0].strip('.,;`').lower()
                elif rest:
                    one['reason'] = rest
                if match['priority']:
                    one['priority'] = match['priority'].upper()
                found.pop(name, None)
                wrong.pop(name, None)
                if not self.still_about(known[name], f'{path.name}: {raw}'):
                    wrong[name] = 'its reviewer changed this finding after your verdict. Judge it again'
                elif verdict == 'drop' and (known[name]['priority'] in ('P1', 'P2') or one.get('priority') in ('P1', 'P2')) and not self.cites(rest):
                    wrong[name] = f'drop needs the line printed for you as path:line. Open it with --show, or use {name} check | what would settle it'
                else:
                    found[name] = one
        while bad := wrong_verdicts(self.merged['findings'], found):  # without a wrong verdict another one may be wrong, too
            wrong.update(bad)
            found = {name: one for name, one in found.items() if name not in bad}
        return found, wrong, other

    def still_about(self, finding, line):
        """A verdict belongs to the text the lead has read. A reviewer that repairs its result may give the same number to another finding."""
        now = fingerprint(finding)
        return self.state.setdefault('judged', {}).setdefault(line, now) == now

    @cached_property
    def verdict_reads(self):
        if self.snapshot.get('contract', {}).get('verify_drops'):
            return receipts_by_file(lead_receipts(self.work, self.alone), self.entries)
        return None

    def cites(self, text):
        return cites_line(text, self.entries, self.verdict_reads)

    def judged(self):
        """(record with every verdict applied, ids still open, problems). What is wrong with a line that belongs to no open candidate is told once."""
        data = json.loads(json.dumps(self.merged))
        given, wrong, other = self.verdicts()
        data['findings'] = apply(data['findings'], given)
        told = self.state.setdefault('told_problems', [])
        fresh = [text for text in other if text not in told]
        told += fresh
        self.save()
        return data, [f['id'] for group in self.to_judge for f in group if f['id'] not in given], [f'{name}: {why}' for name, why in wrong.items()] + fresh

    def verdict_file(self):
        taken = [int(m[1]) for p in self.work.glob('verdicts-*.txt') if (m := re.fullmatch(r'verdicts-(\d+)\.txt', p.name))]
        return self.work / f'verdicts-{max(taken, default=0) + 1:02d}.txt'

    def judge(self, left, problems, wanted=None):
        """Show the page with the first open candidate, or a wanted page."""
        cache, pages, size = {}, [[]], 0
        for group in self.to_judge:
            text, receipts = candidate_text(self.root, group, cache)
            if pages[-1] and size + len(text.encode()) > PAGE_BYTES - 3_000:
                pages.append([])
                size = 0
            pages[-1].append((text, receipts, {f['id'] for f in group}))
            size += len(text.encode())
        number = wanted or next((n for n, page in enumerate(pages, 1) if any(ids & set(left) for _, _, ids in page)), 1)
        if not 1 <= number <= len(pages):
            raise UsageError(f'--page takes 1 to {len(pages)}')
        others = [n for n, page in enumerate(pages, 1) if n != number and any(ids & set(left) for _, _, ids in page)]
        if not self.to_judge:
            raise UsageError('No candidate needs a verdict, so there is no page to show')
        note = f'\nPage {number} of {len(pages)}.' + (f" Open pages: {', '.join(map(str, others[:12]))}. Get them in the same message with --page N, and write one file for all." if others and not wanted else '')
        head = 'Repair these lines first:\n- ' + '\n- '.join(problems[:20]) + '\n\n' if problems else ''
        shown = [(text, receipts) for text, receipts, ids in pages[number - 1] if wanted or ids & set(left)]
        text = '\n'.join(text for text, _ in shown)
        print(head + ('' if wanted else section('lead', 'verdicts', who=section('lead', 'verdicts alone' if self.alone else 'verdicts team'), file=self.verdict_file(), pages=note) + '\n\n') + notice(text) + text
              + f'=== end of page {number} of {len(pages)}')
        sys.stdout.flush()
        self.record(receipt for _, receipts in shown for receipt in receipts)

    def record(self, receipts):
        if not discarded(sys.stdout):
            for receipt in receipts:
                record_read(self.work, None, receipt)

    # ---- report
    def ask_summary(self, data, problems):
        def row(f):
            twice = f" · also found by {', '.join(one['worker'] for one in f['also_found'])}" if f.get('also_found') else ''
            return f"{f['priority']} {f['id']} · {f['title']} · {f['evidence'][0]['file']}:{f['evidence'][0]['start']}{twice}"
        listing = []
        for title, status in (('Accepted:', 'accepted'), ('Open questions:', 'needs_check')):
            found = sorted((f for f in data['findings'] if f['status'] == status), key=lambda f: f['priority'])
            rows = [row(f) for f in found[:60]]
            listing += [title, *rows, *([f'... and {len(found) - len(rows)} more'] if len(found) > len(rows) else [] if rows else ['none'])]
        said, wrong = self.said_by_the_tool(data)
        problems = problems + [text for text in wrong if text not in problems]
        form = {'summary': 'two or three sentences: is it safe to use or release, what matters most, what to do first',
                'scope_review': 'one or two sentences: what it means for this result that the things named above were not read. Empty if nothing is missing',
                'limitations': ['only what the reader must know and the report does not say yet, for example what only a real run can show']}
        if 'impact' in self.draft:
            form['impact'] = {'api': 'effect on interfaces others use, or: not applicable, because ...', 'config': 'the same for settings', 'deploy': 'the same for release, migration and going back'}
        head = 'Repair these points first:\n- ' + '\n- '.join(problems[:20]) + '\n\n' if problems else ''
        if self.snapshot.get('contract', {}).get('tests') and not recorded_tests(self.work, self.snapshot['run_id']):
            head += section('lead', 'tests', line=command('run_tests.py', self.path, '--root', self.root, '--')) + '\n\n'
        print(head + section('lead', 'summary', file=self.verdict_file(), summary=self.work / 'summary.json', listing='\n'.join(listing[:150]), said=said,
                             language=LANGUAGE_NAMES.get(self.language, 'the language of the user'), form=json.dumps(form, ensure_ascii=False, indent=1)))

    def said_by_the_tool(self, data):
        """(what the report will say about its scope whatever the lead writes, problems). 2026-12-24: in the test with 81,658 lines the lead searched the record with six
        scripts for what had not been read, and then wrote a second time, and not quite the same, what the report already said."""
        blank = {'summary': '-', 'limitations': [], 'checks': [], 'impact': dict.fromkeys(('api', 'config', 'deploy'), '-')}
        draft = self.final(json.loads(json.dumps(data)), blank)
        result = check_data(draft, self.path.parent, self.root)
        if not result['view']:
            return '- nothing yet', result['errors']
        unopened = [f'  - {file}:{a}: {what}' for file, rows in sorted(result['view']['unopened'].items()) for a, _, what in rows[:2]]
        return '\n'.join(ReviewPages(draft, result, self.path.with_suffix('.md')).scope(limit=12) + unopened[:8]), result['errors']

    def summary(self):
        """(the summary or None, problems)"""
        path = self.work / 'summary.json'
        if not path.is_file():
            return None, []
        try:
            data = load_json(path)
        except ValueError as error:
            return None, [f'summary.json is not valid JSON: {str(error)[:200]}']
        problems = []
        if not isinstance(data, dict) or not filled(data.get('summary')):
            return None, ['summary.json needs "summary"']
        if thin(data['summary']):
            problems.append('summary.json needs a concrete conclusion grounded in the review')
        if data.get('scope_review') and thin(data['scope_review']):
            problems.append('Explain how the omitted code affects the conclusion, or leave scope_review empty if nothing was omitted')
        if 'contract' in self.snapshot and data.get('checks'):
            problems.append('Remove checks from summary.json. Only run_tests.py can supply test results.')
        for key in ('limitations', 'checks'):
            if not isinstance(data.setdefault(key, []), list):
                problems.append(f'{key} must be a list')
        if 'impact' in self.draft and not (isinstance(data.get('impact'), dict) and all(filled(data['impact'].get(k)) for k in ('api', 'config', 'deploy'))):
            problems.append('impact needs api, config and deploy, each with one sentence')
        return (None if problems else data), problems

    def final(self, data, words):
        """Everything put together: the record the report is made from."""
        data.update(summary=words['summary'].strip(), scope_review=str(words.get('scope_review') or '').strip(), checks=words['checks'])
        if self.snapshot.get('contract', {}).get('tests'):
            data['tests_requested'] = True
            data['checks'] = recorded_tests(self.work, self.snapshot['run_id'])
            data['test_receipts'] = fingerprint(data['checks'])
        if 'impact' in self.draft:
            data['impact'] = {k: words['impact'][k] for k in ('api', 'config', 'deploy')}
        place = {one['worker']: one for one in self.state['reviewers']}
        lost = [msg(self.language, 'not_finished', name=name, files=place[name]['files'], loc=f"{place[name]['loc']:,}", why=why).strip()
                for name, why in self.state['without'].items() if not self.done(name)]  # one that finished after all is in the report
        data['limitations'] = lost + [text for text in words['limitations'] if filled(text)] + data['limitations']
        read = receipts_by_file(self.work.glob('reads*.jsonl'), self.entries)
        for item in data['coverage']:
            item['ranges'] = read.get(item['file'], [])
        for finding in data['findings']:
            finding.pop('notes', None)
        data.update(self.by_feature(data))
        data['receipts'] = sum(1 for _ in valid_receipts(sorted(self.work.glob('reads*.jsonl')), self.entries))
        return data

    def by_feature(self, data):
        """{'features', 'views'} for the report: who read them, how much that was, and which findings lie there. {} without a map."""
        if not (self.work / MAP).is_file():
            return {}
        given = {name: load_json(self.work / f'assign-{name}.json') for name in self.names}
        owned = {item['file'] for one in given.values() if one['position'] != 'view' for item in one['files']}
        plan, lines = within(load(self.work / MAP), owned), lambda files: sum(self.entries[file]['lines'] for file in files)
        home = {file: one['name'] for file, one in home_of(plan).items()}
        found = lambda fits: [f['id'] for f in data['findings'] if f['status'] != 'rejected' and fits(f)]
        readers = lambda name: [worker for worker, one in given.items() if any(part['name'] == name for part in one.get('parts') or ())]
        by_view = lambda f, name: {f['id'], *(also['id'] for also in f.get('also_found') or ())} & {a.get('finding') for a in data.get('answers') or () if a['part'] == name} \
            or any(given[w]['position'] == 'view' and w in readers(name) for w in (f['worker'], *(also['worker'] for also in f.get('also_found') or ())) if w in given)
        return {'features': [{**{key: one[key] for key in ('name', 'does', 'loses', 'risk')}, 'files': len(one['files']), 'loc': lines(one['files']), 'readers': readers(one['name']),
                              'findings': found(lambda f, name=one['name']: home.get(f['evidence'][0]['file']) == name)} for one in plan['features']],
                'views': [{'name': one['name'], 'why': one['why'], 'files': len(one['files']), 'loc': lines(one['files']), 'readers': readers(one['name']),
                           'findings': found(lambda f, name=one['name']: by_view(f, name))} for one in plan['views']]}

    def report(self, data):
        """Check, write the record and the three pages, read back. Returns the problems."""
        result = check_data(data, self.path.parent, self.root)
        if result['errors']:
            return result['errors']
        data['part_status'] = result['review_status']
        mark, last = fingerprint(data), self.state.get('report') or {}
        intact = False
        if last.get('mark') == mark:
            # Preserve manual changes. If any page or record was lost or edited, publish a fresh revision.
            with contextlib.suppress(OSError, ValueError, KeyError):
                page = Path(last['path'])
                record = page.with_name(page.stem + '-data.json')
                intact = (page.parent == self.path.parent and not record.is_symlink()
                          and fingerprint(load_json(record)) == mark and not check_pages(data, result, page))
        if not intact:
            output = free_revision(self.path.with_suffix('.md'))
            record = output.with_name(output.stem + '-data.json')
            write_new(record, json.dumps(data, ensure_ascii=False, indent=1) + '\n', self.root)
            publish(data, result, output, self.root)
            last = {'mark': mark, 'path': str(output), 'data': str(record)}
            self.state['report'] = last
            self.save()
        view, kept = result['view'], Counter(f['priority'] for f in data['findings'] if f['status'] == 'accepted')
        print(json.dumps({'status': 'unconfirmed' if result['unconfirmed'] else result['review_status'], 'report': last['path'], 'data': last['data'], 'accepted': dict(sorted(kept.items())),
                          **({'tests': [c['outcome'] for c in data['checks']] or ['not run']} if data.get('tests_requested') else {}),
                          'open_questions': sum(f['status'] == 'needs_check' for f in data['findings']), 'read': f"{view['read']:,} of {view['lines']:,} lines in {view['files']:,} files",
                          **({'not_read': list(view['unread'])[:12]} if view['unread'] else {}), **({'not_opened': list(view['unopened'])[:12]} if view['unopened'] else {}),
                          **({'counted_only': dict(view['set_aside'])} if view['set_aside'] else {}),
                          **({'left_for_later': {**data['rest'], 'to_go_on': command('lead.py', 'look', *self.state['scope'], '--after', last['path'])}} if data.get('rest') else {}),
                          **({'warnings': result['warnings'][:6]} if result['warnings'] else {})}, ensure_ascii=False, indent=1))
        print('\n' + section('lead', 'done', rest='\n' + section('lead', 'done rest') if data.get('rest') else ''))
        return []

    # ---- the line
    def step(self, args):
        if self.alone and not self.done('lead'):
            self.desk().step()
            if not self.done('lead'):
                return None
        if not self.alone and not self.wait(args.seconds):
            return None
        data, left, problems = self.judged()
        if left or args.page:
            return self.judge(left, problems, args.page)
        words, wrong = self.summary()
        if words is None or problems:
            return self.ask_summary(data, problems + wrong)
        wrong = self.report(self.final(data, words))
        if wrong:
            print('The report cannot be written yet:\n- ' + '\n- '.join(wrong[:20])
                  + f"\nRepair summary.json for what you wrote there. For a finding write a new line to {self.verdict_file()}, or let its reviewer repair result-<name>.json and run its line again. Then run the line again:\n    {self.line}")
        return None

    def desk(self):
        return Desk(self.work, 'lead' if self.alone else self.names[0], self.line)


def options_of_next(args, lead):
    if args.concurrency:
        lead.state['concurrency'] = args.concurrency
    for option, names in (('--without', args.without or []), ('--again', [args.again] if args.again else [])):
        for name in names:
            if name not in lead.names or lead.alone:
                raise UsageError(f'{option} {name}: the reviewers are {", ".join(lead.names)}')
            if lead.done(name):
                raise UsageError(f'{option} {name}: this reviewer has finished')
    lead.state['without'].update({name: args.why.strip() for name in args.without or []})
    lead.save()


def main():
    ap = JsonArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = ap.add_subparsers(dest='command', required=True, parser_class=JsonArgumentParser)
    first = commands.add_parser('look', help='Size, scout and choices. Writes nothing into the project')
    scope_arguments(first)
    first.add_argument('--seconds', type=int, default=WAIT, help=f'Longest wait for the scout (at most {LONGEST})')
    second = commands.add_parser('start', help='After the user chose: create the record and the briefs')
    scope_arguments(second)
    second.add_argument('--model-source', default='named by the session', help='How the model name was confirmed')
    second.add_argument('--reviewers', required=True, help='Headcount the user chose, or alone')
    second.add_argument('--feature', action='append', default=[], help='Require a trace for this named feature. Repeat for each. Use alone or with a map.')
    second.add_argument('--approval', default='', help='The words with which the user chose')
    second.add_argument('--about', default='', help='What this project is and promises, in one or two sentences, for the reviewers')
    for one in (first, second):
        mapping = one.add_mutually_exclusive_group()
        mapping.add_argument('--map', metavar='FOLDER', help='Reuse a finished map of the same code')
        mapping.add_argument('--no-scout', action='store_true', help='Skip the scout and any previous map')
        if one is first:
            mapping.add_argument('--scout', action='store_true', help='Prepare the scout after user approval')
        one.add_argument('--budget', type=int, help='Decline to start above this estimated token range per part')
        one.add_argument('--deep', action='store_true', help='Trace normal and failure paths across each feature')
        one.add_argument('--tests', action='store_true', help='Require a separate user-authorized test run before completion')
        one.add_argument('--focus', default='', help='What the user wants looked at most, in their words, for the scout and the reviewers')
    second.add_argument('--concurrency', type=int, help='How many agents your platform runs at once, if fewer than --reviewers')
    third = commands.add_parser('next', help='Again and again until the report is there')
    third.add_argument('draft')
    third.add_argument('--seconds', type=int, default=WAIT, help=f'Longest wait (at most {LONGEST})')
    third.add_argument('--concurrency', type=int, help='How many agents your platform runs at once')
    third.add_argument('--without', nargs='+', metavar='NAME', help='Finish without these reviewers')
    third.add_argument('--why', default='', help='Reason for --without, for the report')
    third.add_argument('--again', metavar='NAME', help='A new agent takes the place of this lost one: hand out again what it read without a note')
    third.add_argument('--page', type=int, help='Show this page of candidates')
    lookup_options(third.add_mutually_exclusive_group())
    args = ap.parse_args()
    if getattr(args, 'model', None):  # "Sonnet 5.6" or "claude-opus-5-6[1m]" is good enough: the name goes into file names
        args.model = re.sub(r'[^a-z0-9.]+', '-', args.model.lower()).strip('-.') or 'unnamed'
    try:
        if getattr(args, 'after', None):
            restore_series(args)
        if getattr(args, 'budget', None) is not None and args.budget < 1:
            raise UsageError('--budget must be a positive token count')
        if args.command == 'look':
            look(args)
        elif args.command == 'start':
            start(args)
        else:
            lead = Lead(args.draft)
            if not 0 <= args.seconds <= LONGEST or (args.concurrency or 1) < 1:
                raise UsageError(f'--seconds takes 0 to {LONGEST}, --concurrency 1 or more')
            options_of_next(args, lead)
            if args.again:
                lead.again(args.again)
            elif args.show or args.expand or args.find is not None:
                lead.desk().lookup(args, lead=not lead.alone)
            else:
                lead.step(args)
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(json.dumps({'status': 'error', 'note': error_reason(error)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
