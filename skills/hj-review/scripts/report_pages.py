"""The report: three linked Markdown pages made only from a checked record. No file is overwritten.

  <name>.md            what to know and what to fix first, every finding in one line, what was read and what was not
  <name>-details.md    every finding with its condition, effect, fix and reasoning, open questions, every feature with its questions and answers, rejected candidates
  <name>-evidence.md   the source text behind it, suspicions that turned out fine, and which lines were read
"""
from collections import Counter
from html import escape
import re
from urllib.parse import quote

from _review_common import UsageError, write_new
from i18n import msg
from ranges import merged
from record import noted

FIRST, LISTED, OPEN = 3, 60, 5
REWORDED = {'read_all', 'read_part', 'by_one', 'read', 'release_note'}  # 2026-12-29: "printed" instead of "read". A report from before that is compared with its own wording
CODE_SPAN = re.compile(r'(?<!\x60)\x60([^\x60|]+)\x60(?!\x60)')


def paths(output):
    return (output, *(output.with_name(output.stem + '-' + part + '.md') for part in ('details', 'evidence')))


def plain(value):
    # Project names, review notes and filenames are text, never embedded HTML or images. Only a pair of backticks keeps its meaning: code inside it is shown as it is
    parts = CODE_SPAN.split(' '.join(str(value).splitlines()))
    return ''.join(f'\x60{part}\x60' if n % 2 else re.sub(r'([\\|*_\x60\[\]])', r'\\\1', escape(part, quote=False)) for n, part in enumerate(parts))


def short(value, limit=120):
    text = ' '.join(str(value).split())
    return plain(text if len(text) <= limit else text[:limit - 1].rstrip() + '…')


def code(value):
    """A path or place in code style. A backtick in a file name must not end it."""
    text = str(value)
    return f'\x60{text}\x60' if '\x60' not in text and '|' not in text and '\n' not in text else plain(text)


def fenced(text):
    fence = chr(96) * max(3, 1 + max(map(len, re.findall(r'\x60+', text)), default=0))
    return [fence, text, fence]


def spans(ranges):
    return ', '.join(f'{a}-{b}' if a != b else str(a) for a, b in ranges) or '—'


def evidence_index(data):
    """Join verified overlapping or adjacent excerpts. Never fill a gap from disk."""
    by_file, blocks, lookup = {}, [], {}
    for owner in data['findings'] + data['flows']:
        for item in owner['evidence']:
            by_file.setdefault(item['file'], {})[item['file'], item['start'], item['end']] = item
    for refs in by_file.values():
        block = None
        for key, item in sorted(refs.items()):
            if block is None or item['start'] > block['end'] + 1:
                block = dict(item)
                blocks.append(block)
            elif item['end'] > block['end']:
                overlap = block['end'] - item['start'] + 1
                block['quote'] += '\n' + '\n'.join(item['quote'].split('\n')[overlap:])
                block['end'] = item['end']
            lookup[key] = len(blocks)
    return blocks, lookup


class ReviewPages:
    def __init__(self, data, result, output):
        self.data, self.result, self.view = data, result, result['view']
        self.files = paths(output)
        self.home, self.details, self.evidence = [quote(p.name, safe='') for p in self.files]
        self.blocks, self.lookup = evidence_index(data)
        ordered = sorted(data['findings'], key=lambda f: f['priority'])
        self.accepted, self.open, self.rejected = ([f for f in ordered if f['status'] == status] for status in ('accepted', 'needs_check', 'rejected'))
        # one number for the whole report, so that the user can say "fix number 3"
        self.number = {f['id']: n for n, f in enumerate(self.accepted + self.open + self.rejected, 1)}

    def t(self, key, **fields):
        return msg(self.data['report_language'], key + '_before' if self.view['older'] and key in REWORDED else key, **fields)

    def navigation(self, here):
        pages = ((self.t('summary'), self.home), (self.t('details'), self.details), (self.t('evidence'), self.evidence))
        return ' · '.join(f'[{name}]({url})' for name, url in pages if url != here)

    def place(self, finding, limit=1):
        spots = list(dict.fromkeys(f"{e['file']}:{e['start']}" + (f"-{e['end']}" if e['end'] != e['start'] else '') for e in finding['evidence']))
        return ' · '.join(map(code, spots[:limit])) + (f' (+{len(spots) - limit})' if len(spots) > limit else '')

    def link(self, finding, text):
        return f"[{text}]({self.details}#n{self.number[finding['id']]})"

    def names(self, listing, limit=8):
        return ', '.join(map(code, listing[:limit])) + (f' (+{len(listing) - limit})' if len(listing) > limit else '')

    # ---- first page
    def overview(self):
        d, t = self.data, self.t
        done, counts = self.result['review_status'] == 'complete', Counter(f['priority'] for f in self.accepted)
        tally = [f'{t(k)} {counts[k]}' for k in sorted(counts)] or ([] if self.open else [t('none_found')])
        if self.open:
            tally.append(f"{t('open')} {len(self.open)}")
        silent = self.result['unconfirmed']
        status = 'partial' if not done else 'unconfirmed' if silent else 'complete_part' if d.get('rest') else 'complete'
        lines = [f"# {plain(d['project'])} · {t('code_review')}", '', f"**{t(status)}** · " + ' · '.join(tally), '', short(d['summary'], 900), '']
        if d.get('tests_requested'):
            results = Counter(check['outcome'] for check in d['checks'])
            summary = ' · '.join(f"{t('outcome_' + k)} {n}" for k, n in results.items())
            lines += [f"**{t('test_command')}** · {summary or t('pending_tests')}", '']
        if self.accepted:
            lines += ['## ' + t('first'), '']
            for f in self.accepted[:FIRST]:
                lines += [f"{self.number[f['id']]}. **{t(f['priority'])} · {self.link(f, short(f['title'], 160))}**  ", f"   {self.place(f, 2)}  ", f"   {t('fix')}: {short(f['recommendation'], 240)}"]
            lines.append('')
        if len(self.accepted) > FIRST:
            lines += ['## ' + t('all'), '', f"| | | {t('problem')} | {t('where')} |", '|---|---|---|---|']
            lines += [f"| {self.number[f['id']]} | {t(f['priority'])} | {self.link(f, short(f['title'], 160))} | {self.place(f)} |" for f in self.accepted[:LISTED]]
            if len(self.accepted) > LISTED:
                lines += ['', f"[{t('more', n=len(self.accepted) - LISTED)}]({self.details})"]
            lines.append('')
        if self.open:
            lines += ['## ' + t('to_settle'), '']
            for f in self.open[:OPEN]:
                lines += [f"{self.number[f['id']]}. **{t(f['priority'])} · {self.link(f, short(f['title'], 160))}**  ", f"   {self.place(f)}  ", f"   {t('settle')}: {short(f['next_check'], 240)}"]
            if len(self.open) > OPEN:
                lines += ['', f"[{t('more', n=len(self.open) - OPEN)}]({self.details})"]
            lines.append('')
        lines += self.features()
        return lines + ['## ' + t('scope'), '', *self.scope(), '', t('release_note_partial' if not done else 'release_note_unconfirmed' if silent else 'release_note'), '', self.navigation(self.home)]

    def tally(self, ids):
        """How many findings of which kind, or a dash."""
        kinds = Counter('open' if f['status'] == 'needs_check' else f['priority'] for f in self.accepted + self.open if f['id'] in ids)
        return ' · '.join(f'{self.t(kind)} {kinds[kind]}' for kind in ('P1', 'P2', 'P3', 'open') if kinds[kind]) or '–'

    def features(self):
        """What the scout named: who read each feature and what was found there."""
        t, rows, views = self.t, self.data.get('features') or [], self.data.get('views') or []
        if not rows:
            return []
        order = {'high': 0, 'normal': 1, 'low': 2}
        lines = ['## ' + t('features'), '', f"| {t('feature')} | {t('lines')} | {t('reader')} | {t('found')} |", '|---|---|---|---|']
        for number, one in sorted(enumerate(rows, 1), key=lambda pair: order[pair[1]['risk']]):
            name = f"[{plain(one['name'])}]({self.details}#f{number})" + (f" ({t('risk_high')})" if one['risk'] == 'high' else '')
            lines.append(f"| {name} | {one['loc']:,} | {plain(', '.join(one['readers']))} | {self.tally(one['findings'])} |")
        if views:
            lines += ['', f"{t('views')}: " + ' · '.join(f"[{plain(one['name'])}]({self.details}#v{number}) ({plain(', '.join(one['readers'])) + ', ' + self.tally(one['findings']) if one['readers'] else t('nobody')})" for number, one in enumerate(views, 1))]
        return lines + ['']

    def scope(self, limit=4):
        """What was read, by whom, and everything that was not. limit: how many limitations stand here, the others are on the second page."""
        d, v, t = self.data, self.view, self.t
        agents = d['approval']['agents']
        lines = [t('read_all' if v['read'] == v['lines'] else 'read_part', files=f"{v['files']:,}", lines=f"{v['lines']:,}", read=f"{v['read']:,}") + ' ' + t('by_many' if agents else 'by_one', n=agents) + ('' if d['checks'] else ' ' + t('not_run'))]
        if not v['older'] and (notes := noted(d)) is not None:
            lines.append(t('counts', notes=f'{notes:,}', found=f'{len(self.accepted) + len(self.open):,}'))
        if d.get('scope_note'):
            lines.append(plain(d['scope_note']) + (' ' + t('go_on') if d.get('rest') else ''))
        if v['unread']:
            lines.append(f"**{t('unread')}**: " + self.names([f'{file}:{spans(gaps[:3])}' for file, gaps in sorted(v['unread'].items())]))
        if v['unopened']:
            lines.append(t('unopened') + ': ' + self.names([f'{file}:{spans([row[:2] for row in rows[:3]])}' for file, rows in sorted(v['unopened'].items())]))
        if v['set_aside']:
            lines.append(t('set_aside') + ': ' + ', '.join(f"{t('kind_' + kind)} {n:,}" for kind, n in sorted(v['set_aside'].items(), key=lambda x: -x[1])))
        if v['asked_out']:
            lines.append(t('asked_out') + ': ' + self.names(v['asked_out']))
        if v['left_out'] or v['excluded']:
            named = sum(n for _, n in v['left_out'])
            lines.append(t('left_out', n=f"{v['excluded']:,}") + (f" ({', '.join(f'{plain(k)} {n}' for k, n in v['left_out'][:6])})" if named else ''))
        if v['sealed']:
            lines.append(t('sealed') + ': ' + self.names(v['sealed']) + (f". **{t('sealed_in_git')}**: {self.names(v['sealed_in_git'])}" if v['sealed_in_git'] else ''))
        if v['unreadable']:
            lines.append(t('unreadable') + ': ' + self.names(v['unreadable']))
        if v['hidden']:
            lines.append(t('hidden') + ': ' + self.names(v['hidden']))
        if v['to_an_ai']:
            lines.append(t('to_an_ai') + ': ' + self.names(v['to_an_ai']))
        if d.get('scope_review'):
            lines.append(short(d['scope_review'], 400))
        lines += [short(text, 300) for text in d['limitations'][:limit]]
        if len(d['limitations']) > limit:
            lines.append(f"[{t('more', n=len(d['limitations']) - limit)}]({self.details})")
        return ['- ' + line for line in lines]

    # ---- second page
    def cite(self, items):
        numbers = list(dict.fromkeys(self.lookup[e['file'], e['start'], e['end']] for e in items))
        return ' '.join(f'[E{n}]({self.evidence}#e{n})' for n in numbers)

    def finding(self, f):
        t, given = self.t, {}
        number = self.number[f['id']]
        lines = [f'<a id="n{number}"></a>', '', f"### {number} · {t(f['priority'])} · {plain(f['title'])}", '', f"{self.place(f, 6)} · {self.cite(f['evidence'])} · {plain(f['id'])}", '']
        for key in ('condition', 'impact', 'recommendation', 'why', 'against', 'next_check', 'reason'):
            given[key] = f.get(key)
        if f['status'] == 'rejected':
            given = {'claim': f['condition'], 'reason': f.get('reason')}
        lines += [f"- **{t('field_' + key)}** {plain(text)}" for key, text in given.items() if text]
        if f.get('also_found'):
            lines.append(f"- **{t('field_also_found')}** " + ', '.join(plain(one['id']) for one in f['also_found']))
        return lines + ['']

    def answers(self, name):
        """The questions of the scout about one feature or view, with the answer of its reader and the line that shows it."""
        lines, number = [], {**self.number, **{also['id']: self.number[f['id']] for f in self.data['findings'] for also in f.get('also_found') or ()}}
        for one in self.data.get('answers') or []:
            if one['part'] == name:
                there = number.get(one.get('finding'))
                via = ' · ' + plain(one['via']) if one.get('via') else ''
                lines += [f"- **{plain(one['ask'])}**  ", f"  {plain(one['answer'])} ({code(one['at'])})" + via + (f" → [{self.t('problem')} {there}](#n{there})" if there else '')]
        return lines

    def feature_lines(self):
        t, lines = self.t, []
        if self.data.get('features'):
            lines += ['## ' + t('features'), '', t('features_note'), '']
            for mark, kind in (('f', 'features'), ('v', 'views')):
                for number, one in enumerate(self.data.get(kind) or [], 1):
                    head = plain(one['name']) + (f" ({t('risk_high')})" if one.get('risk') == 'high' else '')
                    lines += [f'<a id="{mark}{number}"></a>', '', f"### {t('views') + ' · ' if mark == 'v' else ''}{head}", '',
                              *([f"{plain(one['does'])} {t('loses')}: {plain(one['loses'])}"] if mark == 'f' else [plain(one['why'])]), '',
                              f"{t('lines')} {one['loc']:,} · {t('reader')} {plain(', '.join(one['readers'])) or t('nobody')} · {t('found')} {self.tally(one['findings'])}", '', *self.answers(one['name']), '']
        return lines

    def detail_lines(self):
        d, t = self.data, self.t
        lines = ['# ' + t('details') + ' · ' + plain(d['project']), '', self.navigation(self.details), '']
        for title, group in ((t('all'), self.accepted), (t('to_settle'), self.open)):
            if group:
                lines += ['## ' + title, '']
                for f in group:
                    lines += self.finding(f)
        lines += self.feature_lines()
        if d['flows']:
            lines += ['## ' + t('promises'), '', t('promises_note'), '']
            for flow in d['flows']:
                lines += [f"- **{plain(flow['expected'])}** ({plain(flow['basis'])})  ", f"  {plain(flow['condition'])} → {plain(flow['result'])} {self.cite(flow['evidence'])}"]
                if flow.get('feature') and flow.get('failure'):
                    lines += [f"  - **{plain(flow['feature'])} · {t('recovery')}** — {plain(flow['failure'])} → {plain(flow.get('recovery', ''))}",
                              f"  - {t('boundary')} — {plain(flow.get('boundary', ''))}" + (' · ' + plain(flow['local']) if flow.get('local') else ''),
                              f"  - {t('test_gap')} — {plain(flow.get('tests', ''))}"]
            lines.append('')
        if isinstance(d.get('impact'), dict):
            lines += ['## ' + t('change_impact'), ''] + [f"- **{t('impact_' + key)}** {plain(d['impact'][key])}" for key in ('api', 'config', 'deploy')] + ['']
        if d['checks']:
            lines += ['## ' + t('checks'), '']
            for check in d['checks']:
                lines += [f"**{t('outcome_' + check['outcome'])}** · {plain(check['result'])}", '', *fenced(check['command']), '']
        if self.rejected:
            lines += ['## ' + t('rejected'), '']
            for f in self.rejected:
                lines += self.finding(f)
        lines += ['## ' + t('limits'), '', *('- ' + plain(text) for text in d['limitations'])]
        return lines

    # ---- third page
    def evidence_lines(self):
        d, t = self.data, self.t
        lines = ['# ' + t('evidence') + ' · ' + plain(d['project']), '', self.navigation(self.evidence), '']
        for number, block in enumerate(self.blocks, 1):
            lines += [f'## E{number}', '', code(f"{block['file']}:{block['start']}-{block['end']}"), '', *fenced(block['quote']), '']
        if d['settled']:
            lines += ['## ' + t('settled'), '', t('settled_note', n=len(d['settled'])), '']
            for one in sorted(d['settled'], key=lambda s: (s['file'], s['start'])):
                lines.append(f"- {code(one['file'] + ':' + str(one['start']))} {plain(one['text'])} → {plain(one['because'])} ({code(one['settled_at'])})")
            lines.append('')
        lines += ['## ' + t('record'), '', f"- {plain(d['date'])} · {plain(d['reviewer']['model'])} ({plain(d['reviewer']['source'])}) · {code(d['target'])}", f"- {code(d['snapshot'])} · {plain(d['run_id'])}"]
        if d['approval']['agents']:
            lines += [f"- {t('headcount', n=d['approval']['agents'])}: “{plain(d['approval']['record'])}”"] + [f'- {plain(role)}' for role in d['approval']['roles']]
        lines += ['', t('receipts', n=d['receipts']), '', f"| {t('file')} | {t('read')} | {t('not_read')} |", '|---|---|---|']
        for item in (one for one in d['coverage'] if one['ranges'] or one['file'] not in self.result['aside']):
            missed = merged([*self.view['unread'].get(item['file'], []), *(row[:2] for row in self.view['unopened'].get(item['file'], []))])
            lines.append(f"| {plain(item['file'])} | {spans(item['ranges'])} | {spans(missed)} |")
        return lines

    def render(self):
        pages = (self.overview(), self.detail_lines(), self.evidence_lines())
        return {path: '\n'.join(lines).rstrip() + '\n' for path, lines in zip(self.files, pages)}


def documents(data, result, output):
    return ReviewPages(data, result, output).render()


def free_revision(output):
    """One revision number for the record and all linked pages: name.md, name-r02.md, ... A name that was used halfway, by a run that was interrupted, stays taken."""
    for n in range(1, 100):
        candidate = output if n == 1 else output.with_name(f'{output.stem}-r{n:02d}{output.suffix}')
        if all(not p.exists() and not p.is_symlink() for p in (*paths(candidate), candidate.with_name(candidate.stem + '-data.json'))):
            return candidate
    raise UsageError('Every revision name (-r02 to -r99) is taken')


def publish(data, result, output, root):
    """Write the pages, the first one last, and read them back."""
    pages = documents(data, result, output)
    for name, text in reversed(pages.items()):
        write_new(name, text, root)
    if any(name.read_bytes() != text.encode('utf-8') for name, text in pages.items()):
        raise UsageError('The saved report does not match after reading back')
    return list(pages)
