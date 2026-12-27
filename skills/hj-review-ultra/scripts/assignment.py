"""Turn the first look (survey.py) into work for reviewers: who reads which files, in which position, and the files each one needs to start.

Every reviewer gets files that belong together, wherever they lie: what stores a photo, shows it and defines it goes to one reader. Every code file is read by the first
readers exactly once. With the map of the scout (feature_map.py) they own features and get the questions of those, and a few more read risky code again from another
angle. Without a map more readers make the shares smaller, down to sizing.LEAST, and only then a second one takes the riskiest files again from another position.

2026-12-24: before, the folder order was cut into equal pieces, and files that one feature needs went to different readers. Checked without any AI on nine public projects
  (tools/risk_check.py): of the pairs of files that one later bug fix changed, 38% would have had the same reader by folder and 49% this way with 15,000 lines each, 34% and
  44% with 10,000. The weights in ties() hardly matter: twice or half of any of them changed the result by less than two points.
"""
from collections import Counter
import heapq
from itertools import combinations, pairwise
import json
import math
from pathlib import Path
import re

from _review_common import write_new
from feature_map import RISKS, home_of
from sizing import FILE_COUNTS_AS, MOST
from survey import developer_folders, look
from texts import command, section

TOOLS_COUNT = 0.4   # a line in the tools of the developers against one of the product: later bug fixes went there 0 to 0.7 times as often (survey.developer_folders)
CROWD = 40          # a word or a folder shared by more files says little about any two of them
ROOMIER = (1.2, 1.3)  # tried when a feature would be taken apart although it fits into one share
MOST_PATHS = 2        # views without a reader of their own that one owner follows on top
FLOOR, SLACK = 0.8, 1.1  # a share may be this much smaller or larger than the average to keep files together
WORD = re.compile(r'[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+')
STACKS = {'swift': 'swift', 'm': 'swift', 'mm': 'swift', 'kt': 'kotlin', 'kts': 'kotlin', 'java': 'kotlin', 'ts': 'web', 'tsx': 'web', 'js': 'web', 'jsx': 'web', 'mjs': 'web', 'cjs': 'web',
          'vue': 'web', 'svelte': 'web', 'astro': 'web', 'py': 'python', 'go': 'go', 'rs': 'rust', 'c': 'c', 'h': 'c', 'cc': 'c', 'cpp': 'c', 'cxx': 'c', 'hpp': 'c', 'cs': 'csharp',
          'vb': 'csharp', 'rb': 'ruby', 'php': 'ruby', 'metal': 'gpu', 'glsl': 'gpu', 'hlsl': 'gpu', 'wgsl': 'gpu', 'frag': 'gpu', 'vert': 'gpu', 'comp': 'gpu', 'sh': 'shell',
          'bash': 'shell', 'zsh': 'shell', 'sql': 'sql'}


def rows_of(manifest):
    """The code to read, with score and connections. Files set aside at the start are left out."""
    aside = manifest.get('set_aside') or {}
    return [r for r in look(manifest['target'], manifest['entries']) if r['file'] not in aside and r['kind'] != 'data']


def weights(rows, plan=None):
    """{file: how much one of its lines counts when the work is shared out}. Tools of the developers count less. What the scout said about a feature comes first."""
    tools, home = {r['file'] for r in developer_folders(rows)[1]}, home_of(plan)
    return {r['file']: RISKS[home[r['file']]['risk']] if r['file'] in home else TOOLS_COUNT if r['file'] in tools else 1 for r in rows}


def work_of(rows, plan=None):
    """All lines with their weight: from this follows the headcount."""
    count = weights(rows, plan)
    return round(sum(max(r['lines'], FILE_COUNTS_AS) * count[r['file']] for r in rows))


def effort(rows, seats, plan=None):
    """{file: lines that count when the work is shared out}. Readers of code that counts less take more lines, those of the rest fewer. It counts as much as it takes that
    nobody gets more than sizing.MOST lines."""
    count, size = weights(rows, plan), {r['file']: max(r['lines'], FILE_COUNTS_AS) for r in rows}
    level = {weight: sum(size[f] for f in size if count[f] == weight) for weight in set(count.values())}
    left, room, least = sum(weight * lines for weight, lines in level.items()), seats * MOST, 0
    for weight, lines in sorted(level.items()):
        if room > 0 and left / room <= weight:
            break
        left, room = left - weight * lines, room - lines  # these lines count as much as the limit asks for
    least = left / room if room > 0 and left > 0 else math.inf
    return {file: lines * max(count[file], least) if least < math.inf else lines for file, lines in size.items()}


def ties(rows, plan=None):
    """{file: {other: weight}}: how much two files belong together. One uses names that the other defines, small commits of the last year changed both, a word in both
    file names, the same folder. Each sign alone keeps fewer files together than the four of them, and without Git three of them are left. The files of a feature form a
    chain, so that none of them stands alone."""
    near = {r['file']: {} for r in rows}

    def tie(one, other, weight):
        near[one][other] = near[one].get(other, 0) + weight
        near[other][one] = near[other].get(one, 0) + weight
    users = Counter(other for row in rows for other in row['uses'])
    crowds = {}
    for row in rows:
        file = row['file']
        for other, names in row['uses'].items():
            if other in near:
                tie(file, other, names / users[other])
        for other, times in row['together'].items():
            if file < other and other in near:
                tie(file, other, times)
        folder, _, name = file.rpartition('/')
        for sign in {('folder', folder): 0, **{('word', word.lower()): 0 for word in WORD.findall(name.split('.', 1)[0]) if len(word) > 2}}:
            crowds.setdefault(sign, []).append(file)
    for sign, files in crowds.items():
        few = len(files) <= CROWD
        if few or sign[0] == 'folder':
            for one, other in (combinations if few else lambda names, _: pairwise(names))(sorted(files), 2):
                tie(one, other, 0.5 / (len(files) - 1 if few else 2))
    for feature in (plan or {}).get('features', ()):
        for one, other in pairwise([file for file in sorted(feature['files']) if file in near]):
            tie(one, other, 0.5)
    return near


def flat(tree):
    """The files of a group in the order in which they were joined."""
    files, left = [], [tree]
    while left:
        one = left.pop()
        if isinstance(one, str):
            files.append(one)
        else:
            left += reversed(one)
    return files


def by_theme(rows, seats, plan=None):
    """Shares of about the same effort whose files belong together, each in an order that keeps them close. Every file ends up in exactly one share. With a map the files of a
    feature are joined first, and shares may get a little more uneven, so that a feature smaller than a share stays with one reader wherever that is possible."""
    size, near, row_of = effort(rows, seats, plan), ties(rows, plan), {r['file']: r for r in rows}
    home = {file: one['name'] for file, one in home_of(plan).items()}
    left, others = sorted(size.values(), reverse=True), seats
    while others > 1 and left and left[0] > sum(left) / others:  # a file larger than a share gets a reader of its own
        left.pop(0)
        others -= 1
    limit = sum(left) / others
    # Join the two groups with the strongest tie for their size, as long as both fit into one share. A group is named after one of its files
    trees, sizes, pull = {file: file for file in sorted(size)}, dict(size), {file: dict(tied) for file, tied in near.items()}

    def strength(one, other):
        return -pull[one][other] / math.sqrt(sizes[one] * sizes[other])

    def join(allowed):
        heap = [(strength(one, other), one, other) for one in trees for other in pull[one] if one < other and sizes[one] + sizes[other] <= limit and allowed(one, other)]
        heapq.heapify(heap)
        while heap:
            value, one, other = heapq.heappop(heap)
            if one not in trees or other not in trees or sizes[one] + sizes[other] > limit or value != strength(one, other):
                continue
            trees[one] = (trees[one], trees.pop(other))
            sizes[one] += sizes.pop(other)
            for third, weight in pull.pop(other).items():
                del pull[third][other]
                if third != one:
                    pull[one][third] = pull[third][one] = pull[one].get(third, 0) + weight
            for third in pull[one]:
                if sizes[one] + sizes[third] <= limit and allowed(one, third):
                    heapq.heappush(heap, (strength(one, third), *sorted((one, third))))
    if home:
        join(lambda one, other: one in home and home[one] == home.get(other))
    join(lambda one, other: True)

    def tied_to(files, seat):
        tied = Counter()
        for file in files:
            for other, weight in near[file].items():
                if other in seat:
                    tied[seat[other]] += weight
        return tied

    def give(slack):
        """Give out the groups, the largest first, each to the share with the strongest tie that has room. One that fits nowhere is taken apart again."""
        filled, seat, order, left = [0] * seats, {}, [], sum(size.values())
        waiting = [(-sizes[name], name, tree) for name, tree in trees.items()]
        heapq.heapify(waiting)
        while waiting:
            lines, _, tree = heapq.heappop(waiting)
            hungry = [n for n in range(seats) if filled[n] < limit * FLOOR]
            among = hungry if left <= sum(limit * FLOOR - filled[n] for n in hungry) else range(seats)  # nobody ends up with next to nothing
            room = [n for n in among if filled[n] - lines <= limit * slack]
            if not room and not isinstance(tree, str):
                for part in tree:
                    files = flat(part)
                    heapq.heappush(waiting, (-sum(size[file] for file in files), files[0], part))
                continue
            files = flat(tree)
            tied = tied_to(files, seat) if room else {}
            there = max(room or range(seats), key=lambda n: (tied.get(n, 0), -filled[n], -n))
            seat.update(dict.fromkeys(files, there))
            filled[there] -= lines
            left += lines
            order += files
        return filled, seat, order

    def torn(seat):
        """How often a feature that fits into one share has more than one reader."""
        readers, lines = {}, Counter()
        for file, name in home.items():
            if file in seat:
                readers.setdefault(name, set()).add(seat[file])
                lines[name] += size[file]
        return sum(len(readers[name]) - 1 for name in readers if lines[name] <= limit)
    filled, seat, order = give(SLACK)
    for slack in ROOMIER:
        if torn(seat) and limit * slack <= MOST:
            filled, seat, order = min((filled, seat, order), give(slack), key=lambda given: torn(given[1]))
    # Move single files to where their ties are, until nothing gets better. The scout knows better than the ties where a file of a feature belongs
    for _ in range(4):
        moved = False
        for file in sorted(near.keys() - home.keys(), key=lambda f: (-size[f], f)):
            here, tied = seat[file], tied_to([file], seat)
            there = max(tied, key=lambda n: (tied[n], -n), default=here)
            if tied[there] > tied[here] + 1e-9 and filled[there] + size[file] <= limit * SLACK and filled[here] - size[file] >= limit * FLOOR:
                filled[there] += size[file]
                filled[here] -= size[file]
                seat[file] = there
                moved = True
        if not moved:
            break
    shares = [[] for _ in range(seats)]
    for file in order:
        shares[seat[file]].append(row_of[file])
    return [share for share in shares if share]


def follow_paths(owners, views):
    """Give the views without a reader of their own to the owners who have most of their code, the most important one first. What is left is named in the report."""
    for view in views:
        free = [one for one in owners if sum('path' in part for part in one['parts']) < MOST_PATHS]
        known = lambda one: sum(r['lines'] for r in one['rows'] if r['file'] in view['files'])
        best = max(free, key=known, default=None)
        if best and known(best):
            best['parts'].append({'name': view['name'], 'why': view['why'], 'ask': view['ask'], 'files': [], 'path': view['files']})


def team_of(rows, first, second, plan):
    """List of workers from the map: owners of features, who read everything once, and readers from another angle. parts: what each one is asked, for which of its files."""
    team, home, row_of = [], home_of(plan), {r['file']: r for r in rows}
    for share in by_theme(rows, first, plan):
        named = list({home[r['file']]['name']: home[r['file']] for r in share if r['file'] in home}.values())
        team.append({'position': 'own' if named else 'all', 'rows': share, 'parts': [{**one, 'files': [r['file'] for r in share if home.get(r['file']) is one]} for one in named]})
    follow_paths(team, plan['views'][second:])
    for view in plan['views'][:second]:
        team.append({'position': 'view', 'rows': [row_of[file] for file in view['files']], 'parts': [view]})
    for number, one in enumerate(team, 1):
        one['worker'] = f'w{number}'
    return team


def workers(rows, first, second, second_lines):
    """List of workers without a map. first seats read everything once, second seats read the most risky lines again."""
    plan = [{'position': 'break' if second else 'all', 'rows': share} for share in by_theme(rows, first)]  # the only reader of a file takes both views
    again, taken = [], 0
    for row in sorted(rows, key=lambda r: (-r['score'], r['file'])) if second else []:
        lines = max(row['lines'], FILE_COUNTS_AS)
        if again and taken + lines > second_lines:
            continue
        again.append(row)
        taken += lines
    for number, share in enumerate(by_theme(again, second) if again else []):
        plan.append({'position': ('follow', 'connect')[number % 2], 'rows': share})
    for number, one in enumerate(plan, 1):
        one['worker'] = f'w{number}'  # short: it is part of every id and command
    return plan


def areas(files, limit=6):
    found = {}
    for file in files:
        parts = file.split('/')[:-1]
        found['/'.join(parts[:3]) or '.'] = found.get('/'.join(parts[:3]) or '.', 0) + 1
    names = sorted(found, key=lambda n: (-found[n], n))
    return ', '.join(names[:limit]) + (f' and {len(names) - limit} more' if len(names) > limit else '')


def stacks(rows, limit=2):
    """The languages that fill most of a share, at least a tenth of it each."""
    lines = {}
    for row in rows:
        name = STACKS.get(row['file'].rsplit('.', 1)[-1].lower())
        if name:
            lines[name] = lines.get(name, 0) + row['lines']
    total = sum(row['lines'] for row in rows) or 1
    return [name for name in sorted(lines, key=lambda n: (-lines[n], n)) if lines[name] * 10 >= total][:limit]


def position_of(one, team, plan):
    """What a brief says about the position. The questions come later, page by page."""
    if one['position'] == 'view':
        view = one['parts'][0]
        return section('reviewer', 'position view', name=view['name'], why=view['why'])
    if one['position'] != 'own':
        return section('reviewer', f"position {one['position']}")
    lines_of, rows, whole = lambda files: sum(lines[f] for f in files), [], {feature['name']: feature['files'] for feature in plan['features']}
    lines = {r['file']: max(1, r['lines']) for other in team for r in other['rows']}
    for part in (part for part in one['parts'] if 'path' not in part):
        others = [other['worker'] for other in team if other is not one and other['position'] == 'own' and any(p['name'] == part['name'] for p in other['parts'])]
        amount = f"{100 * lines_of(part['files']) // lines_of(whole[part['name']])}% of it, the rest is with {', '.join(others)}" if others else 'all of it'
        rows.append(f"  - **{part['name']}** ({amount}{', high risk' if part['risk'] == 'high' else ''}): {part['does']} What a bug here costs: {part['loses']}")
    ways = [f"  - **{part['name']}**: {part['why']} The way: {', '.join(part['path'])}" for part in one['parts'] if 'path' in part]
    return section('reviewer', 'position own', features='\n'.join(rows)) + ('\n' + section('reviewer', 'position paths', paths='\n'.join(ways)) if ways else '')


def label_of(one):
    """The position in a few words, for the lead and the record."""
    names = lambda path: ', '.join(part['name'] for part in one.get('parts') or () if ('path' in part) == path)
    if one['position'] == 'view':
        return f'another angle: {names(False)}'
    return (names(False) or one['position']) + (f'; also follows: {names(True)}' if names(True) else '')


def assignment_of(worker, one):
    """What the desk of a reviewer needs: the files in their order, each with the number of its part, and the parts with their questions."""
    parts = one.get('parts') or []
    part_of = {file: number for number, part in enumerate(parts) for file in part['files']}
    return {'worker': worker, 'position': one['position'], 'files': [{'file': r['file'], **({'part': part_of[r['file']]} if r['file'] in part_of else {})} for r in one['rows']],
            **({'parts': [{key: part[key] for key in ('name', 'ask', 'path', 'risk') if key in part} for part in parts]} if parts else {})}


def write_files(team, root, work, about='', focus='', plan=None):
    """assign-<worker>.json and brief-<worker>.md in the .work folder. Returns one row per reviewer for the lead."""
    from reviewer import build_pages
    listing = []
    for one in team:
        worker, files = one['worker'], [r['file'] for r in one['rows']]
        assignment = assignment_of(worker, one)
        pages, loc = len(build_pages(root, assignment)['pages']), sum(r['lines'] for r in one['rows'])
        brief = section('reviewer', 'brief', worker=worker, root=root, files=len(files), loc=loc, pages=pages, areas=areas(files),
                        about=f'\n- What it is: {about.strip()}' if about.strip() else '', position=position_of(one, team, plan),
                        stack=''.join('\n- Look for these in ' + section('reviewer', f'stack {name}') for name in stacks(one['rows'])),
                        focus=f'\n- The user cares most about this. Look at it first, then at everything else: {focus.strip()}' if focus.strip() else '',
                        line=command('reviewer.py', work, worker))
        write_new(Path(work) / f'assign-{worker}.json', json.dumps(assignment, ensure_ascii=False) + '\n', root)
        write_new(Path(work) / f'brief-{worker}.md', brief + '\n', root)
        listing.append({'worker': worker, 'position': label_of(one), 'files': len(files), 'loc': loc, 'pages': pages, 'areas': areas(files), 'brief': f'{work}/brief-{worker}.md'})
    return listing
