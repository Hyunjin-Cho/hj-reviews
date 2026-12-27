"""Decide what is reviewed and create the record of a new review: the frozen start list, the draft and the .work folder, always outside the project."""
import argparse
from collections import Counter
import contextlib
from datetime import datetime
import json
import os
from pathlib import Path
import re
import uuid
from _review_common import ALLOWED, BEHAVIOR_CONFIG, MANIFEST_SEAL, SCHEMA, UsageError, digest, git, git_problem, is_secret_file, load_json, safe_source, skill_config, write_new
from build_manifest import NEEDS_REASON, build, named_out, path_excluded
from i18n import DEFAULT, msg
from ranges import missing_ranges
from read_diff import changed_spots, commit
from review_state import fingerprint
from sizing import ULTRA, one_review, parts_summary, route, size_of, split_parts
from survey import SET_ASIDE, describe, developer_folders, look

# A sandbox may not allow writing to the default folder under the home folder. This environment variable moves it
OUTPUT_ENV = 'HJ_REVIEW_OUTPUT_DIR'
DEFAULT_OUTPUT = Path('~/Documents/Code-Reviews')
READ_BEFORE = 'read-before.json'  # in the .work folder: {file: sha256} of what earlier reviews of a series have read


def changed_files(target, base):
    """2026-12-02 T07 (G8): files changed since the base (merge base of <base> and HEAD): committed, local and new files.
    Deleted files cannot be read, so they are returned separately. Paths are relative to the target folder (--relative)."""
    merge_base = commit(target, base)
    status = git(target, 'diff', '--name-status', '--relative', '--no-ext-diff', '--no-textconv', '--ignore-submodules=dirty', '-z', merge_base)
    untracked = git(target, 'ls-files', '-z', '--others', '--exclude-standard')
    if status is None or untracked is None:
        raise UsageError('Cannot read the Git change list. Check that the target is a Git work tree')
    files, deleted = set(), set()
    tokens = [token for token in status.split('\0') if token]
    i = 0
    while i < len(tokens):
        code = tokens[i][0]
        if code in 'RC':  # rename or copy: old path and new path
            old, new = tokens[i + 1], tokens[i + 2]
            if code == 'R':
                deleted.add(old)
            files.add(new)
            i += 3
            continue
        (deleted if code == 'D' else files).add(tokens[i + 1])
        i += 2
    files |= {token for token in untracked.split('\0') if token}
    # 2026-12-23: keep the names of changes that are not files (a moved submodule commit) instead of dropping them silently
    #   and images or links, which nobody can review as text. As "unreadable" they made every such review partial (2026-12-24)
    readable = {f for f in files if (target / f).is_file() and not (target / f).is_symlink() and (is_secret_file(f) or not is_binary(target / f))}
    other, files = sorted(files - readable), sorted(readable)
    if not files and not deleted and not other:
        raise UsageError(f'No files changed since --base {base}')
    return files, sorted(deleted - set(files)), merge_base, other


def is_binary(path):
    try:
        with open(path, 'rb') as stream:
            return b'\0' in stream.read(8192)
    except OSError:
        return False  # the start list says why it cannot be read


def change_record(target, base, merge_base, files, deleted, other):
    """Changed lines and deletion points per file. The checker verifies that required ranges keep every changed line."""
    rows = {}
    for file in files:
        spots = [] if is_secret_file(file) else changed_spots(target, merge_base, file)
        rows[file] = {'lines': [[c, c + d - 1] for _, _, c, d in spots if d],
                      'removed_after': [c for _, b, c, d in spots if b and not d]}
    return {'base': base, 'merge_base': merge_base, 'files': rows, 'deleted': deleted, 'other': other}


def base_scope(target, base, scope):
    """(files to review, note for the report) of a change review. Adds the change record to scope."""
    changed, deleted, merge_base, other = changed_files(target, base)
    if not changed:
        raise UsageError(f'Since --base {base} there is nothing to read as text, only deletions, images or links: {", ".join((deleted + other)[:10])}. Review the callers of deleted code with --only')
    cut = [p.strip('/') for p in scope.get('exclude_paths') or [] if p.strip('/')]
    files = [f for f in changed if not path_excluded(f, cut) and not named_out(f, scope.get('excludes'))]
    if not files:
        raise UsageError('--exclude removed every changed file')
    language = scope.get('language')
    scope['change'] = change_record(target, base, merge_base, files, deleted, other)
    parts = [msg(language, 'change_note', n=len(changed), base=base, commit=merge_base[:7])]
    if len(files) < len(changed):
        parts.append(msg(language, 'change_excluded', n=len(changed) - len(files)))
    parts += [f"{msg(language, key)}: {len(names)} ({', '.join(names[:10])})." for key, names in (('deleted', deleted), ('not_a_file', other)) if names]
    return changed, ' '.join(parts)


def huge_settings(row):
    """Settings too large to read (over 4 MB) are not a data table: they stay in the report as not read."""
    return row['kind'] == 'data' and bool(BEHAVIOR_CONFIG.search(row['file']))


def first_look(snapshot, scope):
    """(rows of the survey, code to read, files set aside with their kind). Tests, generated, vendored and copied files and prose are set aside in a full
    review: reviewers open them when they need them. A change review reads changed tests and prose too. Data tables are never read line by line."""
    rows = look(snapshot['target'], snapshot['entries'])
    kinds = ('data',) if scope.get('read_all') else ('data', 'generated', 'vendored') if scope.get('base') else SET_ASIDE
    aside = {r['file']: r['kind'] for r in rows if r['kind'] in kinds and not huge_settings(r)}
    return rows, [r for r in rows if r['file'] not in aside and r['kind'] != 'data'], aside


def under(file, folders):
    return any(name in ('', '.') or file == name or file.startswith(name + '/') for name in folders)


def pick_only(rows, folders, read_all=False):
    """(what to read under the folders or files named with --only, what is set aside there). rows: the survey of the whole project, which keeps counting who uses what.
    Tests, copies and the like are read when nothing else is there: whoever names a test folder wants the tests reviewed."""
    chosen, aside = {}, {}
    for name in folders:
        inside = [r for r in rows if under(r['file'], [name])]
        here = {r['file'] for r in inside}
        code = [r for r in inside if r['kind'] not in SET_ASIDE or (r['kind'] == 'copy' and r['copy_of'] not in here)]
        if read_all or not code:
            code = [r for r in inside if r['kind'] != 'data']
        if not code:
            raise UsageError(f'--only {name}: no code to review there. Use folders or files from the preview')
        chosen.update((r['file'], r) for r in code)
        aside.update((r['file'], r['kind']) for r in inside if not huge_settings(r))
    return [chosen[file] for file in sorted(chosen)], {file: kind for file, kind in aside.items() if file not in chosen}


def read_to_the_end(target, entry, ranges):
    """Has a review printed the whole file? Lines that are never shown, such as a private key, do not keep it open."""
    gaps = missing_ranges(ranges, [[1, entry['lines']]] if entry['lines'] else [])
    if not gaps:
        return True
    with contextlib.suppress(OSError, ValueError):
        data, rows = safe_source(target, entry['file'])
        return digest(data) == entry['sha256'] and all(rows[n - 1]['withheld'] for first, last in gaps for n in range(first, last + 1))
    return False


def record_of(report):
    """(record, .work folder) behind a finished report."""
    path = Path(report).expanduser().resolve()
    data = load_json(path.with_name(re.sub(r'(?:-data|-details|-evidence)?\.(?:md|json)$', '', path.name) + '-data.json'))
    return data, path.with_name(data['snapshot'].removesuffix('.manifest.json') + '.work')


def read_before(report, target):
    """{file: sha256} of every file that an earlier review, and the reviews before it, have read to the end."""
    try:
        data, work = record_of(report)
        about, snapshot = data['target'], load_json(work.with_name(data['snapshot']))
        entries, aside = {e['file']: e for e in snapshot['entries']}, snapshot.get('set_aside') or {}
        older = work / READ_BEFORE
        done = load_json(older) if older.is_file() else {}
        read = {item['file']: item['ranges'] for item in data['coverage'] if item['file'] not in aside}
    except (OSError, ValueError, KeyError, TypeError):
        raise UsageError(f'--after {report}: pass the first page of a finished report, <name>.md, with the files next to it') from None
    if about != str(target):
        raise UsageError(f'--after {report}: that report is about another folder, {about}')
    if 'series' in snapshot.get('contract', {}) and snapshot.get('earlier') != (fingerprint(done) if done else None):
        raise UsageError('The record of earlier parts is missing or changed. Use an intact report folder.')
    if data.get('part_status') == 'partial':
        return done
    done.update({file: entries[file]['sha256'] for file, ranges in read.items() if read_to_the_end(target, entries[file], ranges)})
    return done


def unfinished(target, output_dir=None):
    """The newest report about this folder that left code for a later review: {'report', 'lines'}. None when there is none or its series has ended."""
    found = Path(output_dir).expanduser().glob('*-data.json') if output_dir else report_home().glob(f'*/{slug(target)}/*/*-data.json')
    for path in sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)[:12]:
        try:
            data = load_json(path)
            if data['target'] != str(target) or data['schema_version'] != SCHEMA:
                continue
            if data.get('rest'):
                return {'report': str(path.with_name(path.name.removesuffix('-data.json') + '.md')), 'lines': data['rest']['loc']}
            if (path.with_name(data['snapshot'].removesuffix('.manifest.json') + '.work') / READ_BEFORE).is_file():
                return None  # the last one of a series
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def left_out(snapshot):
    """(listing, warnings for the lead): omitted items that could be code, tracked files in skipped folders, sealed files."""
    groups, notes = {}, []
    for row in snapshot['omitted']:
        if row['reason'] in NEEDS_REASON:
            key = Path(row['file']).suffix.lower() or Path(row['file']).name if row['reason'] == 'unlisted-text' else row['reason']
            groups.setdefault(key, []).append(row['file'])
    listing = [{'kind': key, 'files': len(names), 'sample': names[:5]}
               for key, names in sorted(groups.items(), key=lambda x: (-len(x[1]), x[0]))]
    if listing:
        notes.append('Not read, because the type is not on the list or it points elsewhere: ' + ', '.join(f"{g['kind']} {g['files']}" for g in listing[:8]) + '. If this is code, add --add-ext')
    held = [row for row in snapshot['omitted'] if row.get('tracked_files')
            and row['reason'] in ('directory-excluded', 'gitignored')]
    # 2026-12-23 (v9.5): also in the list itself, not only in the warning. Folders the user excluded are left to the warning
    listing += [{'kind': 'tracked-folder', 'files': row['tracked_files'], 'sample': [row['file'] + '/']} for row in held
                if Path(row['file']).name not in snapshot['scope']['exclude_dirs']]
    if held:
        notes.append('Folders that are skipped although Git tracks files in them: ' + ', '.join(f"{r['file']}/ {r['tracked_files']}" for r in held[:8]) + '. If one holds code, name it with --add-file or --include-hidden')
    if snapshot['git'].get('problem'):
        notes.append(f"{snapshot['git']['problem']}. So this review knows neither the history nor what Git ignores")
    if snapshot['secret_files']:
        notes.append(f"{len(snapshot['secret_files'])} files look like secrets and are never opened: " + ', '.join(r['file'] + (' (in Git!)' if r.get('tracked') else '') for r in snapshot['secret_files'][:8]))
    return listing, notes


def gather(root, model, scope):
    """Everything preview and initialize share. Creates nothing.
    code: all that has to be read. now: the part of it that this review takes, the most risky first. The rest goes into later reviews (--after)."""
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]*', model):
        raise UsageError('--model uses only lowercase letters, digits, dots and hyphens and starts with a letter or digit')
    if scope.setdefault('language', DEFAULT) not in ALLOWED['report_language']:
        raise UsageError('--language ' + '|'.join(ALLOWED['report_language']))
    if scope.get('base') and (scope.get('only') or scope.get('after')):
        raise UsageError('--base reviews what changed. Use it without --only and --after')
    if scope.get('lines') is not None and (scope['lines'] < 1 or scope.get('base')):
        raise UsageError('--lines takes a number of lines, and it does not go together with --base')
    config, language = skill_config(), scope['language']
    target = Path(root).expanduser().resolve(strict=True)

    def scan(files=None):
        return build(target, scope.get('excludes'), files, scope.get('include_hidden'), scope.get('add_files'), scope.get('add_ext'), scope.get('exclude_paths'), scope.get('gitignore', True))
    files, note = base_scope(target, scope['base'], scope) if scope.get('base') else (None, '')
    snapshot = scan(files)
    snapshot['git']['problem'] = git_problem(target)
    if not snapshot['entries']:  # 2026-12-23: a review of 0 files used to be "complete". Say what was left out and stop
        raise UsageError(' '.join(['There is no code to read here.', *left_out(snapshot)[1]]))
    rows, code, aside = first_look(snapshot, scope)
    if scope.get('only'):
        code, aside = pick_only(rows, scope['only'], scope.get('read_all', False))
    if not code:
        raise UsageError('There is only ' + ', '.join(f'{k} ({n} files)' for k, n in Counter(aside.values()).items()) + ' here. To read that too, add --read-all')
    before, seen = read_before(scope['after'], target) if scope.get('after') else {}, []
    if before:
        now = {e['file']: e['sha256'] for e in snapshot['entries']}
        seen, everything = [r for r in code if before.get(r['file']) == now[r['file']]], code
        code = [r for r in everything if before.get(r['file']) != now[r['file']]]
        if not code:
            raise UsageError('Nothing is left: the earlier reviews have read all of this code, and it has not changed since')
    size = size_of(code)
    routing = route(config, min(size, scope.get('lines') or size), scope.get('stay', False))
    limit = min(one_review(routing['max_workers']), scope.get('lines') or size)
    parts = split_parts(code, limit) if not scope.get('base') else []
    now, notes = parts[0] if parts else code, [note] if note else []
    if scope.get('lines') and now[0]['lines'] > scope['lines']:
        raise UsageError(f"{now[0]['file']} has {now[0]['lines']:,} lines. Files stay whole. Raise --lines or choose another scope with --only.")
    if scope.get('only'):
        notes.append(msg(language, 'only_note', folders=', '.join(scope['only'][:12])))
    if seen:
        notes.append(msg(language, 'after_note', n=f'{len(seen):,}'))
    if parts:
        notes.append(msg(language, 'part_note', loc=f"{sum(r['lines'] for r in now):,}", rest=f"{sum(r['lines'] for part in parts[1:] for r in part):,}"))
    return {'target': target, 'scope': scope, 'snapshot': snapshot, 'scan': scan, 'rows': rows, 'code': code, 'now': now, 'aside': aside, 'routing': routing, 'parts': parts, 'note': ' '.join(notes), 'before': before,
            'seen': seen, 'changed_since': sorted(r['file'] for r in code if r['file'] in before)}


def start_list(seen, scope):
    """(list of files, kinds set aside) for the record. When a review covers only some of the code, it is stored as a list of files, so that every later check finds the
    same scope. What the first scan sealed, left out or could not read stays named, otherwise such a review would look complete without it. The first of a series names it for all."""
    full, aside = seen['snapshot'], seen['aside']
    if not (scope.get('only') or seen['parts'] or seen['before']):
        return full, aside
    here = lambda row: not seen['before'] and (not scope.get('only') or under(row['file'], scope['only']))
    aside, known = {} if seen['before'] else aside, {r['file'] for r in seen['code'] + seen['seen']} | aside.keys()
    named = [row['file'] for row in full['errors'] + full['secret_files'] + full['entries'] if row['file'] not in known and here(row)]
    snapshot = seen['scan']([*(r['file'] for r in seen['now']), *aside, *named])
    snapshot['omitted'] = [row for row in full['omitted'] if here(row)]
    return snapshot, aside


def preview(root, model, output_dir=None, **scope):
    """What a review would cover. Writes nothing. gathered: everything behind it, for the scout."""
    seen = gather(root, model, scope)
    snapshot, code, now, cap = seen['snapshot'], seen['code'], seen['now'], seen['routing']['max_workers']
    listing, warnings = left_out(snapshot)
    if snapshot['errors']:
        warnings.insert(0, f"{len(snapshot['errors'])} unreadable files, for example {snapshot['errors'][0]['file']}. The review will stay partial")
    warnings += [f'--exclude {name}: nothing here has this name' for name in (*(scope.get('excludes') or ()), *(scope.get('exclude_paths') or ()))
                 if not any(under(row['file'], [name]) or name in Path(row['file']).parts for row in snapshot['omitted'])]
    count = lambda rows: {'files': len(rows), 'loc': sum(r['lines'] for r in rows), 'size': size_of(rows)}
    return {'gathered': seen, 'target': str(seen['target']), 'note': seen['note'], 'routing': seen['routing'], 'map': describe(seen['rows']), 'to_read': count(code), 'now': count(now),
            'set_aside': dict(Counter(seen['aside'].values())), 'parts': parts_summary(seen['parts'], cap) if seen['parts'] else None, 'left_out': listing, 'warnings': warnings,
            'read_before': count(seen['seen']), 'changed_since': seen['changed_since'], 'unfinished': None if scope.get('after') or scope.get('base') else unfinished(seen['target'], output_dir),
            **({'change': scope['change']} if scope.get('change') else {}), **({'developer': developer} if (developer := without_developer_folders(code, scope.get('stay'))) else {})}


def without_developer_folders(code, stay):
    """The choice to leave out folders that are probably only tools of the developers: how much that is, and what is left to read under which limit."""
    names, rows = developer_folders(code)
    if not names:
        return None
    gone = {r['file'] for r in rows}
    rest = [r for r in code if r['file'] not in gone]
    routing = route(skill_config(), size_of(rest), bool(stay))
    return {'folders': names, 'files': len(rows), 'loc': sum(r['lines'] for r in rows), 'rest': rest, 'routing': routing}


def slug(target):
    return re.sub(r'[^a-z0-9.-]+', '-', target.name.lower()).strip('-') or 'project'


def report_home():
    return Path(os.environ.get(OUTPUT_ENV) or DEFAULT_OUTPUT).expanduser().absolute()


def private_folder(path):
    """Create a folder, and what is missing above it, for the user alone: reports quote source. Folders that exist keep their rights (2026-12-27)."""
    for folder in reversed([path, *path.parents]):
        if not folder.is_dir():
            folder.mkdir(mode=0o700, exist_ok=True)


def output_folder(target, model, output_dir, now):
    out = Path(output_dir).expanduser().absolute() if output_dir else report_home() / now.strftime('%Y%m%d') / slug(target) / model
    if out.resolve().is_relative_to(target):
        raise UsageError('--output-dir must be outside the review target')
    try:
        private_folder(out)
        probe = out / f'.hj-review-write-check-{uuid.uuid4().hex[:8]}'
        probe.write_text('ok', encoding='utf-8')
        probe.unlink()
    except OSError:  # no right, a missing drive, or a file where a folder has to be
        raise UsageError(f'Cannot write to {out}. In a sandbox, pass a writable folder with --output-dir or the environment variable {OUTPUT_ENV}') from None
    return out


def new_stem(out, model, now, kind='review'):
    """A name nobody uses yet. Creating the .work folder claims it."""
    base = f'{model}-{kind}-{now:%H%M}'
    for n in range(1, 10000):
        stem = base if n == 1 else f'{base}-{n:02d}'
        if any((out / (stem + ext)).exists() for ext in ('.md', '.json', '.manifest.json')):
            continue
        try:
            (out / (stem + '.work')).mkdir(mode=0o700)
            return stem
        except FileExistsError:
            continue
    raise UsageError('Every output name for this minute is taken. Change --output-dir')


def initialize(root, model, model_source, output_dir=None, reviewers=0, contract=None, prepare=None, **scope):
    """Create the record. Returns the path of the draft."""
    seen = gather(root, model, scope)
    target, routing, (snapshot, aside) = seen['target'], seen['routing'], start_list(seen, scope)
    if reviewers > routing['max_workers']:
        raise UsageError(f"{reviewers} reviewers: {routing['skill']} allows up to {routing['max_workers']}" + ('' if routing['skill'] == ULTRA else f'. For more, call {ULTRA} with --stay (up to 20)'))
    if prepare:
        prepare(seen, snapshot)
    if contract is not None:
        snapshot['contract'] = contract
    now, language, scope_type = datetime.now().astimezone(), scope['language'], 'change' if scope.get('base') else 'full'
    out = output_folder(target, model, output_dir, now)
    stem = new_stem(out, model, now)
    run = str(uuid.uuid4())
    snapshot.update(run_id=run, report_language=language, scope_type=scope_type, started_at=now.isoformat(timespec='seconds'), skill=routing['skill'],
                    **({'set_aside': aside} if aside else {}), **({'change': scope['change']} if scope.get('change') else {}))
    data = {'schema_version': SCHEMA, 'run_id': run, 'date': now.date().isoformat(), 'project': target.name, 'report_language': language, 'reviewer': {'model': model, 'source': model_source},
            'target': str(target), 'mode': 'solo', 'approval': {'agents': 0, 'record': '', 'roles': []}, 'team': [], 'scope_type': scope_type, 'snapshot': stem + '.manifest.json',
            'summary': '', 'scope_note': seen['note'], 'scope_review': '', 'limitations': [], 'findings': [], 'flows': [], 'settled': [], 'checks': [], 'receipts': 0,
            'coverage': [{'file': e['file'], 'ranges': [], **({'required_ranges': [[1, e['lines']]] if e['lines'] else []} if scope_type == 'change' else {})} for e in snapshot['entries']]}
    if seen['parts']:  # what is left for later reviews of the same series
        rest = [r for part in seen['parts'][1:] for r in part]
        data['rest'] = {'files': len(rest), 'loc': sum(r['lines'] for r in rest), 'reviews': len(seen['parts']) - 1}
    if scope_type == 'change':  # complete only with the effect on interfaces, settings and release each filled in ("not applicable, because ..." counts)
        data['impact'] = {'api': '', 'config': '', 'deploy': ''}
    work = out / (stem + '.work')
    write_new(work / '.run-id', run + '\n', target)
    if seen['before']:
        snapshot['earlier'] = fingerprint(seen['before'])
        write_new(work / READ_BEFORE, json.dumps(seen['before'], ensure_ascii=False) + '\n', target)
    # The checker notices later edits of the start list by this seal
    write_new(work / MANIFEST_SEAL, fingerprint(snapshot) + '\n', target)
    write_new(out / (stem + '.manifest.json'), json.dumps(snapshot, ensure_ascii=False, indent=1) + '\n', target)
    write_new(out / (stem + '.json'), json.dumps(data, ensure_ascii=False, indent=1) + '\n', target)
    return out / (stem + '.json')


def scope_arguments(ap):
    ap.add_argument('root', metavar='folder', help='Folder to review')
    ap.add_argument('--model', required=True, help='Your model name, for the report')
    # Required, so that the reviewer decides from the conversation instead of falling back to a fixed language
    ap.add_argument('--language', choices=ALLOWED['report_language'], required=True,
                    help='Language the user writes in. For a language without fixed wording, pass en and write the report text in that language')
    ap.add_argument('--base', metavar='COMMIT', help='Review only what changed since this commit or branch')
    ap.add_argument('--only', nargs='+', metavar='PATH', help='Review only the code in these folders or files. The rest of the project can still be searched')
    ap.add_argument('--lines', type=int, metavar='N', help='Review only the riskiest N lines now and leave the rest for later reviews (--after)')
    ap.add_argument('--after', metavar='REPORT', help='Go on after this earlier report (<name>.md): what it and the reviews before it have read is left out')
    ap.add_argument('--read-all', action='store_true', help='Also read tests, generated, vendored and copied files and prose line by line')
    ap.add_argument('--add-ext', nargs='+', metavar='.EXT', help='Also review files of this type')
    ap.add_argument('--add-file', nargs='+', metavar='PATH', help='Also review this file, whatever its type')
    ap.add_argument('--exclude', nargs='+', metavar='NAME|PATH', help='Leave out folders with this name at any depth. With a slash, as in ./scripts, only this path')
    ap.add_argument('--include-hidden', nargs='+', metavar='NAME', help='Also review this folder whose name starts with a dot')
    ap.add_argument('--no-gitignore', action='store_true', help='Include files that Git ignores')
    ap.add_argument('--stay', action='store_true', help='Keep the headcount limit of the skill the user called, whatever the size')
    ap.add_argument('--output-dir', metavar='FOLDER', help=f'Where to write (default: {DEFAULT_OUTPUT}/<date>/<project>/<model>)')


def scope_of(args):
    root = Path(args.root).expanduser()

    def inside(name):
        """A path as it stands in the start list: relative to the target, also when it was given in full."""
        full = Path(name).expanduser()
        if full.is_absolute():
            with contextlib.suppress(ValueError, OSError):
                return full.resolve().relative_to(root.resolve()).as_posix()
        return name.removeprefix('./').strip('/')
    is_path = lambda name: '/' in name.rstrip('/') or (root / name).is_file()
    given = args.exclude or []
    return {'language': args.language, 'base': args.base, 'lines': args.lines, 'only': [inside(name) for name in args.only] if args.only else None, 'after': args.after, 'read_all': args.read_all, 'add_ext': args.add_ext,
            'add_files': [inside(name) for name in args.add_file] if args.add_file else None, 'excludes': [name.strip('/') for name in given if not is_path(name)], 'exclude_paths': [inside(name) for name in given if is_path(name)],
            'include_hidden': args.include_hidden, 'gitignore': not args.no_gitignore, 'stay': args.stay}


def scope_words(args, *without):
    """The scope of this call as arguments of another one."""
    parser, words = argparse.ArgumentParser(), []
    scope_arguments(parser)
    for action in parser._actions:
        value = getattr(args, action.dest, None)
        if not action.option_strings or value in (None, False) or action.dest in without:
            continue
        words += [action.option_strings[-1], *(value if isinstance(value, list) else [] if value is True else [value])]
    return [args.root, *map(str, words)]
