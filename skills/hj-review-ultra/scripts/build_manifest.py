"""The start list: every file in scope with its hash and line count, and every file left out with the reason.

Left out by default: what Git ignores, folders like node_modules, files whose type is not on the list, a project file that xcodegen generates.
A text table over MAX_BYTES becomes a "large" entry with a streamed hash. The list is computed again from its stored scope to notice changes.
"""
import codecs
import hashlib
from pathlib import Path
import os
from _review_common import (SKIP_DIRS, TEXT_EXT, ASSET_EXT, DATA_EXT, MAX_BYTES, LARGE_MAX_BYTES, SCHEMA,
                            is_secret_file, special_name, source_lines, shown_name,
                            digest, git, tracked_files, confined, read_bytes, error_reason, UsageError)

# 2026-12-23: omitted items that could be code. They appear in the report, and the review is not complete without a reason in scope_review.
NEEDS_REASON = ('unlisted-text', 'symlink-outside', 'submodule')


def printable(name):
    return not any('\ud800' <= c <= '\udfff' for c in name)


def path_excluded(rel, excludes):
    return any(rel == p or rel.startswith(p + '/') for p in excludes)


def gitignored(root):
    """Untracked paths that Git ignores (folders end with '/'). None outside a Git work tree. Tracked files are never ignored."""
    out = git(root, 'ls-files', '-z', '--others', '--ignored', '--exclude-standard', '--directory')
    return None if out is None else {p for p in out.split('\0') if p}


def has_shebang(path):
    try:
        with open(path, 'rb') as stream:
            return stream.read(2) == b'#!'
    except OSError:
        return False


def looks_like_text(path):
    """Decide from the first 8 KB whether a file is text. The content is stored nowhere."""
    try:
        with open(path, 'rb') as stream:
            head = stream.read(8192)
    except OSError:
        return True  # never pass an unreadable file off as an asset
    if not head or b'\0' in head:
        return False
    try:
        codecs.getincrementaldecoder('utf-8')().decode(head)
        return True
    except UnicodeDecodeError:
        return False


def link_reason(root, rel):
    """Symbolic links are not followed. A link inside the target leaves only a reason, since the original is listed. A link outside is reported."""
    try:
        inside = (root / rel).resolve(strict=True).is_relative_to(root)
    except (OSError, RuntimeError):
        inside = False
    return 'symlink' if inside else 'symlink-outside'


def named_out(rel, names):
    """A folder name the user excluded. 2026-12-23 (v9.5): it used to apply only while walking folders, not to files from --base or --files."""
    return bool(set(Path(rel).parts[:-1]) & set(names or ()))


def large_entry(path):
    """Stream a large text data file for its sha256 and line count (by '\\n'). Refuse binary and non-UTF-8 content."""
    sha, lines, size, last = hashlib.sha256(), 0, 0, b''
    decoder = codecs.getincrementaldecoder('utf-8')()
    with open(path, 'rb') as stream:
        while chunk := stream.read(1 << 20):
            size += len(chunk)
            if size > LARGE_MAX_BYTES:
                raise UsageError(f'Large data file over the {LARGE_MAX_BYTES // (1024 * 1024)} MB limit. Leave it out and record it in limitations')
            if b'\0' in chunk:
                raise UsageError('Binary file. Check it separately')
            decoder.decode(chunk)
            sha.update(chunk)
            lines += chunk.count(b'\n')
            last = chunk[-1:]
    decoder.decode(b'', final=True)
    return sha.hexdigest(), lines + (1 if size and last != b'\n' else 0)


def build(root, excludes=None, files=None, include_hidden=None, add_files=None, add_ext=None, exclude_paths=None, gitignore=True):
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise UsageError('The review target must be a folder')
    excluded = SKIP_DIRS | set(excludes or [])
    hidden = {'.github'} | set(include_hidden or [])
    cut = sorted({p.strip('/') for p in exclude_paths or [] if p.strip('/')})
    add_ext = ['.' + e.lower().lstrip('.') for e in add_ext or []]
    allowed = TEXT_EXT | set(add_ext)
    explicit = set(files or []) | set(add_files or [])
    ignored = gitignored(root) if gitignore else None
    generated = {p.name for p in root.glob('*.xcodeproj') if p.is_dir()} if (root / 'project.yml').is_file() else set()

    entries, omitted, errors, secrets = [], [], [], []
    tracked = tracked_files(root)
    staged = git(root, 'ls-files', '-s', '-z', '--', '.') or ''
    submodules = {row.split('\t', 1)[1] for row in staged.split('\0') if row.startswith('160000 ')}
    candidates = list(files or []) + list(add_files or [])
    if not files:
        def walk_error(error):
            errors.append({'file': os.path.relpath(error.filename, root), 'reason': type(error).__name__})
        for parent, dirs, names in os.walk(root, onerror=walk_error):
            here = Path(parent).relative_to(root)
            keep = []
            for name in sorted(dirs):
                rel = (here / name).as_posix()
                if name in excluded or (name.startswith('.') and name not in hidden) or (Path(parent) / name).is_symlink():
                    reason = 'path-excluded' if path_excluded(rel, cut) else 'directory-excluded'  # the user's own exclusion comes first
                elif rel in submodules:  # a submodule is another repository: report it, do not mix it in
                    reason = 'submodule'
                    if path_excluded(rel, cut):
                        reason = 'path-excluded'
                elif rel in generated:
                    reason = 'xcodegen-generated'
                elif path_excluded(rel, cut):
                    reason = 'path-excluded'
                elif ignored is not None and rel + '/' in ignored:
                    reason = 'gitignored'
                else:
                    keep.append(name)
                    continue
                row = {'file': rel, 'reason': reason}
                if (Path(parent) / name).is_symlink() and reason == 'directory-excluded':
                    row['reason'] = link_reason(root, rel)
                elif rel in submodules and reason != 'path-excluded':
                    row['reason'] = 'submodule'
                # Count Git-tracked files inside a folder skipped by name (real source under build/ or vendor/)
                held = sum(f.startswith(rel + '/') for f in tracked or ())
                if held:
                    row['tracked_files'] = held
                omitted.append(row)
            dirs[:] = keep
            candidates.extend((here / n).as_posix() for n in sorted(names))
    for rel in sorted(set(candidates)):
        if not printable(rel):  # Linux allows any bytes in a name. Such a name fits neither into JSON nor into a report
            errors.append({'file': rel.encode('utf-8', 'replace').decode(), 'reason': 'The name of this file is not UTF-8'})
            continue
        try:
            # 2026-12-23: check exclusions and links first. A link error used to come first, so one CLAUDE.md → AGENTS.md link made every review partial
            #   and --exclude-path could not remove it.
            if '..' not in Path(rel).parts and not Path(rel).is_absolute():
                if path_excluded(rel, cut):
                    omitted.append({'file': rel, 'reason': 'path-excluded'})
                    continue
                if rel not in explicit and (root / rel).is_symlink():
                    omitted.append({'file': rel, 'reason': link_reason(root, rel)})
                    continue
                if named_out(rel, excludes):
                    omitted.append({'file': rel, 'reason': 'directory-excluded'})
                    continue
            path = confined(root, rel)
            if is_secret_file(rel):  # record that it exists even when gitignored (content is not read)
                secrets.append({'file': rel, 'tracked': None if tracked is None else rel in tracked})
                continue
            if rel not in explicit:
                reason = None
                if ignored is not None and rel in ignored:
                    reason = 'gitignored'
                elif not (path.suffix.lower() in allowed or special_name(path.name)
                          or (path.suffix == '' and has_shebang(path))):
                    reason = 'extension-excluded'
                    if path.suffix.lower() not in ASSET_EXT and not path.name.startswith('.') and looks_like_text(path):
                        reason = 'unlisted-text'
                if reason:
                    omitted.append({'file': rel, 'reason': reason})
                    continue
            if shown_name(rel) != rel:
                raise UsageError('The name of this file holds a line break or another character that changes how it is shown. Rename the file')
            if path.stat().st_size > MAX_BYTES and path.suffix.lower() in DATA_EXT:
                sha, lines = large_entry(path)
                entries.append({'file': rel, 'lines': lines, 'sha256': sha, 'large': True})
                continue
            data = read_bytes(path)
            entries.append({'file': rel, 'lines': len(source_lines(data.decode('utf-8'))),
                            'sha256': digest(data)})
        except (OSError, ValueError) as error:
            errors.append({'file': rel, 'reason': error_reason(error)})
    if files and tracked is not None:  # 2026-12-02 T05 (F03): also record tracked files outside --files
        omitted.extend({'file': rel, 'reason': 'not-listed'} for rel in sorted(tracked - explicit))
    for row in (*omitted, *errors, *secrets):
        row['file'] = shown_name(row['file'])
    # 2026-12-01 T03 (B1·F53): read Git status only inside the target. Changes outside a reviewed subfolder used to leak into the list and break validation.
    # Not inside submodules: their own .git/config may name programs that a status would start (2026-12-24)
    head, status = git(root, 'rev-parse', 'HEAD'), git(root, 'status', '--porcelain', '-z', '--ignore-submodules=dirty', '--', '.')
    is_repo = git(root, 'rev-parse', '--is-inside-work-tree')
    git_info = {'is_repo': is_repo is not None, 'head': head.strip() if head else None,
                'status': [row for row in status.split('\0') if printable(row)] if status else [], 'status_known': status is not None}
    body = '\n'.join(f"{e['file']}:{e['sha256']}" for e in entries)
    return {'schema_version': SCHEMA, 'target': str(root),
            'git': git_info,
            'scope': {'exclude_dirs': sorted(excludes or []),
                      'files': sorted(set(files or [])), 'include_hidden': sorted(include_hidden or []),
                      'add_files': sorted(set(add_files or [])), 'add_ext': sorted(set(add_ext)),
                      'exclude_paths': cut, 'gitignore': bool(gitignore)},
            'entries': entries, 'file_list': [e['file'] for e in entries],
            'files': len(entries), 'loc': sum(e['lines'] for e in entries),
            'manifest_hash': digest(body.encode()), 'errors': errors, 'omitted': [row for row in omitted if printable(row['file'])],
            'secret_files': secrets}


def build_from_scope(snapshot):
    """Compute the list again with the scope stored in it."""
    scope = snapshot['scope']
    return build(snapshot['target'], scope['exclude_dirs'], scope['files'], scope['include_hidden'], scope['add_files'], scope['add_ext'], scope['exclude_paths'], scope['gitignore'])


def changed(snapshot):
    now = build_from_scope(snapshot)
    before = {e['file']: e['sha256'] for e in snapshot['entries']}
    after = {e['file']: e['sha256'] for e in now['entries']}
    paths = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    return paths, now
