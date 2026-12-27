"""From the amount of code: which headcount limit fits, how many reviewers make sense, what they cost, and how many reviews it takes to read all of it.

2026-12-23 maintainer decisions: up to 5 reviewers for review, up to 20 for Ultra. A job that does not fit the skill the user called gets the limit of the other one: both ship
  the same tools, so nothing else changes. Suggest a headcount together with a smaller one that uses fewer tokens, and let the user pick. Look over the project first
  (survey.py), size the share of one reviewer by a test instead of a guess, and make 10,000,000 lines practical.
2026-12-24 the test (references/method.md): of the same 12 planted bugs one reviewer found 11 with 5,000 lines to read, 10-11 with 15,000, 8-11 with 30,000 and 8-9 with 50,000.
  Smaller shares also find more of the minor problems, for more tokens per line. A second reader of the same code found none of the planted bugs that the better one of the
  two had missed. So a larger headcount first makes the shares smaller, down to LEAST lines, and only then reads code twice.
  The recommended share went from 15,000 to 10,000 lines the same day: one finding cost 14,000 new tokens with 5,000 lines to read, 21,000 with 15,000 and 37,000 with 30,000,
  and a whole review costs 12% more. Reviewers of the product get even fewer lines, those of developer tools more (assignment.effort).
2026-12-24 (v10.1) maintainer decision: a scout draws a map first (feature_map.py), and the headcount follows from it. Lines of risky features count more, so their owners get
  fewer. For about every three owners one more reviewer comes from another angle. That share is a guess: the test above gave both readers the same position.
"""
import math

from _review_common import is_data

NORMAL, ULTRA = 'hj-review', 'hj-review-ultra'
CAPS = {NORMAL: 5, ULTRA: 20}
LEAST, SHARE, MOST = 5_000, 10_000, 50_000  # lines for one reviewer: the smallest share, the recommended one, the largest one that was tested
ALONE_BELOW = 1_500                         # below this, agents cost more than they find
BITE = 0.3                                  # "start small" takes this much of the lines, the riskiest first
TOKENS_FIXED, TOKENS_PER_LINE = 200_000, 42
FILE_COUNTS_AS = 50                         # a short file still costs a header and a thought
PARTS_SHOWN = 6


def weight(entry):
    """Lines that count for the headcount. Data tables are not read."""
    return 0 if is_data(entry) else max(entry['lines'], FILE_COUNTS_AS)


def size_of(entries):
    return sum(map(weight, entries))


def one_review(cap):
    """The most lines that one review with this headcount limit takes."""
    return cap * MOST


def recommended(size, cap, work=None, views=()):
    """Reviewers for this much code. 0: the lead reads it alone. work: the lines with the weight that the scout gave them. views: lines of every other angle it named."""
    if size < ALONE_BELOW:
        return 0
    work = size if work is None else work
    owners = max(math.ceil(work / SHARE), math.ceil(size / MOST), min(2, math.ceil(work / LEAST)))
    return min(cap, owners + min(len(views), max(1, round(owners / 3))))


def seats(size, count, work=None, views=None):
    """(first pass, second pass): how many of the reviewers share all lines, and how many read some of them again. With a map the second ones take the views of the scout,
    also while the shares could still get smaller. Without one they read the riskiest code again, when the shares are small enough."""
    enough = max(1, math.ceil((size if work is None else work) / LEAST))
    if views is None:
        first = min(count, enough)
        return first, count - first
    second = max(0, min(len(views), count - math.ceil(size / MOST), max((count + 1) // 4, count - enough)))
    return count - second, second


def tokens(workers, lines):
    """Range of new input and output for all workers together, lines counted once per reader. Every measured review was inside it."""
    middle = max(1, workers) * TOKENS_FIXED + lines * TOKENS_PER_LINE
    return [round(share * middle / 10_000) * 10_000 for share in (0.7, 1.3)]


def estimate(readers, delegated, scout_lines=0):
    """Planning allowance. A solo reader already includes the lead. Neither overhead has been calibrated separately."""
    lead = tokens(1, 0) if delegated else (0, 0)
    scout = tokens(1, scout_lines) if scout_lines else (0, 0)
    return [sum(span) for span in zip(readers, lead, scout)]


def lines_read(size, second):
    return size + min(size, second * LEAST)


def split_parts(rows, limit):
    """The reviews it takes to read everything once, riskiest code first, limit lines each. [] when one is enough. rows: from survey.look, only what has to be read."""
    if size_of(rows) <= limit:
        return []
    parts, filled = [], limit
    for row in sorted(rows, key=lambda r: (-r['score'], r['file'])):
        if filled + weight(row) > limit:
            parts.append([])
            filled = 0
        parts[-1].append(row)
        filled += weight(row)
    return parts if len(parts) > 1 else []


def folders_of(rows, limit=6):
    lines = {}
    for row in rows:
        name = '/'.join(row['file'].split('/')[:-1][:2]) or '.'
        lines[name] = lines.get(name, 0) + row['lines']
    names = sorted(lines, key=lambda n: (-lines[n], n))
    return ', '.join(names[:limit]) + (f' +{len(names) - limit}' if len(names) > limit else '')


def parts_summary(parts, cap):
    """What the user needs for choosing: how many reviews it takes, what all of them cost together, and the first ones."""
    listing = []
    for part in parts:
        size = size_of(part)
        count = recommended(size, cap)
        listing.append({'lines': sum(r['lines'] for r in part), 'workers': count, 'top_score': part[0]['score'], 'folders': folders_of(part),
                        'tokens': estimate(tokens(count, size), count)})
    return {'count': len(listing), 'workers': sum(r['workers'] for r in listing), 'tokens': [sum(r['tokens'][i] for r in listing) for i in (0, 1)], 'list': listing[:PARTS_SHOWN]}


def route(config, size, stay=False):
    """Which limit this much code gets: {'skill', 'max_workers', 'note'}. The skill the user called keeps its limit as long as that makes sense. stay keeps it in any case."""
    here, few = config['name'], CAPS[NORMAL]
    fit = ULTRA if here == NORMAL and size > few * SHARE else NORMAL if here == ULTRA and size <= few * LEAST else here
    chosen = here if stay else fit
    result = {'skill': chosen, 'max_workers': CAPS.get(chosen, config['max_workers'])}
    if fit != here and stay:
        result['note'] = f"Kept the limit of {here} as asked: up to {result['max_workers']} reviewers"
    elif fit != here:
        why = f'much for up to {few} reviewers' if chosen == ULTRA else f'little enough for up to {few} reviewers'
        result['note'] = f"This is {why}, so the limit of {chosen} applies: up to {result['max_workers']}. Tell the user"
    return result


def choice(size, count, work=None, views=None):
    first, second = seats(size, count, work, views) if count else (0, 0)
    read = lines_read(size, second) if views is None else size + sum(views[:second])
    return {'workers': count, 'read_once': first, 'read_again': second, 'lines': size, 'lines_per_worker': math.ceil(size / first) if first else size, 'tokens': tokens(count, read)}


def bite(size, cap):
    """Lines for a small start with the riskiest code. 0 when it would be most of the code anyway."""
    return 0 if size <= 3 * SHARE else min(cap * SHARE, max(2 * SHARE, round(size * BITE / 10_000) * 10_000))


def options(size, cap, work=None, views=None):
    """What the user can choose from, at most four: the recommended headcount, one that uses fewer tokens, one that finds more, and working alone or a small start."""
    count = recommended(size, cap, work, views or ())
    fewer, more = math.ceil(size / MOST), min(cap, math.ceil((size if work is None else work) / LEAST) + len(views or ()))
    result = {'recommended': choice(size, count, work, views)} if count else {}
    if count and fewer < count:
        result['saving'] = choice(size, fewer, work, views)
    if count and more > count:
        result['thorough'] = choice(size, more, work, views)
    if small := bite(size, cap):
        result['start small'] = choice(small, recommended(small, cap, None, views or ()), None, views)
    else:
        result['alone'] = choice(size, 0)
    return result
