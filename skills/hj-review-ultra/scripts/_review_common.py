"""Shared input and output: no shell, no network, no writes into the reviewed project, no secret values in messages."""
import argparse
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import traceback

from i18n import LANGUAGES
from secret_forms import more_spans

for _stream in (sys.stdout, sys.stderr):  # 2026-12-27: Windows would use its own code page, and a Korean file name stopped the tool
    if hasattr(_stream, 'reconfigure'):
        _stream.reconfigure(encoding='utf-8')

SCHEMA = 10  # version of the start list and the record. A record of another version is checked with the version that made it
# The allowed values of a review record. Every tool reads them from here.
ALLOWED = {
    'report_language': LANGUAGES,
    'mode': ('solo', 'fanout'),
    'scope_type': ('full', 'change'),
    'findings[].priority': ('P1', 'P2', 'P3'),
    'findings[].status': ('accepted', 'needs_check', 'rejected'),
    'checks[].outcome': ('pass', 'fail', 'blocked'),
}


def allowed_message(label, key):
    """Say what would be valid when a value is outside the allowed set. The received value is not repeated."""
    return f"{label}: {key} must be one of {' / '.join(ALLOWED[key])}"


class UsageError(ValueError):
    """An input or install error that can be fixed. Its message is printed as it is (error_reason), so it must not hold source text or a secret."""


class JsonArgumentParser(argparse.ArgumentParser):
    """Argument errors go to stdout as status JSON (exit code 2), so an empty output never hides the cause."""

    def error(self, message):
        print(json.dumps({'status': 'bad-args', 'note': message, 'usage': self.format_usage().strip()},
                         ensure_ascii=False))
        raise SystemExit(2)
SKILL_CONFIG = 'skill.json'


def skill_config(folder=None):
    """The two skills differ only in skill.json (name and headcount limit), SKILL.md and agents/openai.yaml. Everything else is the same file (tools/siblings.py)."""
    path = Path(folder or Path(__file__).resolve().parents[1]) / SKILL_CONFIG
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise UsageError(f'Cannot read {SKILL_CONFIG}. The skill folder is incomplete. Reinstall the whole folder') from None
    if not isinstance(data, dict):
        data = {}
    if not isinstance(data.get('name'), str) or type(data.get('max_workers')) is not int or data['max_workers'] < 1:
        raise UsageError(f'{SKILL_CONFIG}: needs name and max_workers (headcount limit)')
    return data


MAX_BYTES = 4 * 1024 * 1024
RECEIPT_NAME = 'reads.jsonl'
MANIFEST_SEAL = '.manifest-seal'
# Data tables: long files of these types are counted in the report instead of being read line by line (dictionaries, answer keys, string catalogs).
DATA_EXT = {'.json', '.xcstrings', '.stringsdict', '.strings', '.csv', '.tsv', '.txt', '.xml', '.plist'}
DATA_MIN_LINES = 500
# 2026-12-23: settings that define behavior are not data, however long. A policy JSON padded to 500 lines used to pass without being read.
BEHAVIOR_CONFIG = re.compile(
    r'(?:^|/)(?:CMakeLists\.txt|(?:package|composer|firebase|manifest|tsconfig[^/]*)\.json|(?:pom|web|AndroidManifest)\.xml|Info\.plist'
    r'|(?:[^/]*[._-])?(?:config|settings|policy|policies|rules|permissions|iam|security)(?:[._-][^/]*)?\.(?:json|xml|plist|txt))$', re.I)
# 2026-12-02 (F02·F54·F61): data files over MAX_BYTES are listed with a streamed hash and line count. One 8.7 MB dictionary used to make every review partial.
LARGE_MAX_BYTES = 256 * 1024 * 1024
LARGE_SCAN_MAX_BYTES = 64 * 1024 * 1024


def is_data(entry):
    return bool(entry.get('large')) or Path(entry['file']).suffix.lower() in DATA_EXT and entry['lines'] >= DATA_MIN_LINES and not BEHAVIOR_CONFIG.search(entry['file'])


SKIP_DIRS = {'.git', 'node_modules', '.build', 'DerivedData', 'dist', 'build',
             'vendor', 'Pods', '__pycache__', '.venv', 'venv'}
TEXT_EXT = {'.swift', '.metal', '.py', '.js', '.ts', '.tsx', '.jsx', '.java', '.kt',
            '.rb', '.go', '.rs', '.c', '.h', '.m', '.mm', '.cpp', '.sh', '.zsh',
            '.yaml', '.yml', '.json', '.toml', '.plist', '.xml', '.ini', '.cfg',
            '.md', '.txt', '.sql', '.html', '.css', '.scss', '.vue', '.svelte',
            '.pbxproj', '.xcconfig', '.strings', '.stringsdict', '.xcstrings',
            # 2026-09-09: three iOS config types missing from the defaults forced a restart in the 2026-09-07 field run
            '.entitlements', '.storekit', '.xcprivacy',
            # 2026-09-09: web (ESM/CJS config, types) and Android (Gradle)
            '.mjs', '.cjs', '.mts', '.cts', '.kts', '.gradle', '.properties', '.pro',
            # 2026-12-02 T05 (F05·F62): tabular data. A source-of-truth dictionary (.tsv) used to be left out by default
            '.csv', '.tsv'}
# 2026-12-23: common languages were missing, so C#, PHP and Dart projects were "complete" after reading only their config files.
TEXT_EXT |= {'.php', '.cs', '.csx', '.fs', '.fsx', '.vb', '.dart', '.cc', '.cxx', '.c++', '.hpp', '.hh', '.hxx', '.inl', '.ino',
              '.scala', '.sc', '.lua', '.r', '.jl', '.ex', '.exs', '.erl', '.hrl', '.clj', '.cljs', '.cljc', '.hs', '.ml', '.mli',
              '.pl', '.pm', '.groovy', '.nim', '.zig', '.cr', '.sol', '.coffee', '.elm', '.rkt', '.lisp', '.el', '.tcl',
              '.f', '.f90', '.f95', '.s', '.asm', '.v', '.sv', '.vhd', '.vhdl', '.gd', '.hx', '.pas', '.d',
              '.glsl', '.hlsl', '.wgsl', '.vert', '.frag', '.comp', '.shader', '.cg', '.cu', '.cuh', '.cl', '.osl', '.vex', '.mel',
              '.nk', '.gizmo', '.proto', '.graphql', '.gql', '.prisma', '.thrift', '.astro', '.less', '.sass', '.styl',
              '.cshtml', '.razor', '.jsp', '.erb', '.ejs', '.hbs', '.twig', '.pug', '.liquid', '.xaml',
              '.ps1', '.psm1', '.bat', '.cmd', '.bash', '.fish', '.ksh', '.awk',
              '.tf', '.hcl', '.nix', '.rego', '.rules', '.bzl', '.bazel', '.cmake', '.mk', '.gemspec', '.rake', '.podspec',
              '.csproj', '.fsproj', '.vbproj', '.vcxproj', '.sln', '.props', '.targets', '.conf', '.htm', '.rst', '.adoc', '.mdx'}
# Assets and lock files known by extension. Any other omitted text file is reported as possible code.
ASSET_EXT = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.heic', '.bmp', '.tif', '.tiff', '.ico', '.icns', '.svg', '.pdf', '.psd', '.ai',
             '.exr', '.dpx', '.hdr', '.cube', '.ttf', '.otf', '.woff', '.woff2', '.eot', '.mp3', '.m4a', '.wav', '.aiff', '.ogg', '.flac',
             '.mp4', '.mov', '.webm', '.avi', '.mkv', '.zip', '.gz', '.tar', '.tgz', '.xz', '.bz2', '.7z', '.rar', '.dmg', '.pkg',
             '.exe', '.dll', '.so', '.dylib', '.a', '.o', '.lib', '.class', '.jar', '.aar', '.war', '.wasm', '.pyc', '.node',
             '.sqlite', '.sqlite3', '.db', '.parquet', '.npy', '.npz', '.onnx', '.mlmodel', '.pt', '.bin', '.dat',
             '.docx', '.xlsx', '.pptx', '.fbx', '.usdz', '.glb', '.blend', '.lock', '.map', '.log', '.snap', '.resolved', '.sum'}
# 2026-12-02 T05 (F07·F15): names an extension cannot catch. Files without an extension are included when the first line is a shebang (#!).
SPECIAL_NAMES = {'Dockerfile', 'Makefile', 'Gemfile', 'Procfile',
                 '.gitignore', '.gitattributes', '.editorconfig',
    'makefile', 'GNUmakefile', 'Justfile', 'justfile', 'Rakefile', 'Podfile', 'Fastfile', 'Appfile', 'Matchfile', 'Brewfile',
    'Jenkinsfile', 'Vagrantfile', 'Caddyfile', 'Containerfile', 'Dangerfile', 'BUILD', 'WORKSPACE', 'go.mod', 'go.work', 'CODEOWNERS',
    '.dockerignore', '.npmignore', '.eslintrc', '.prettierrc', '.babelrc', '.clang-format', '.clang-tidy', '.nvmrc', '.python-version',
    '.tool-versions', '.gitmodules', '.htaccess'}


PAPERS = r'(?:licen[cs]es?|notice|changelog|changes|copying|authors|contributors|maintainers|readme|todo)(?:-[\w-]+)?'  # without an extension


def special_name(name):
    return (name in SPECIAL_NAMES or re.fullmatch(PAPERS, name, re.I) is not None or name.startswith(('Dockerfile.', 'Containerfile.', 'Jenkinsfile.'))
            or ENV_SAMPLE.fullmatch(name) is not None)


# Key and environment files are sealed by name. Names with credential or secret are sealed only for config and data extensions, because code such as
#   SecretManager.swift is worth reading (2026-12-23). Code is masked line by line.
ENV_SAMPLE = re.compile(r'\.env\.(?:example|sample|template|dist)|(?:example|sample|template|dist)\.env', re.I)
KEY_FILE = re.compile(r'(?:\.env(?:\..+)?|.*\.(?:env|pem|p12|pfx|key|jks|keystore|ppk|kdbx)|id_(?:rsa|dsa|ecdsa|ed25519)'
                      r'|\.netrc|\.npmrc|\.pypirc|\.pgpass|\.htpasswd)', re.I)
SECRET_WORD = re.compile(r'credential|secret(?!ar|ion)', re.I)
SEALED_EXT = {'', '.json', '.yaml', '.yml', '.toml', '.plist', '.xml', '.ini', '.cfg', '.conf', '.txt', '.properties',
              '.xcconfig', '.csv', '.tsv', '.tfvars', '.enc', '.gpg', '.asc'}


def is_secret_file(rel):
    name = rel.rsplit('/', 1)[-1]
    if ENV_SAMPLE.fullmatch(name):
        return False
    if KEY_FILE.fullmatch(name):
        return True
    return Path(name).suffix.lower() in SEALED_EXT and bool(SECRET_WORD.search(rel))


PLACEHOLDER = re.compile(r'(?i)^(your[_-]?|example|dummy|fake|changeme|xxx+|<.*>|\$[{].*[}]|placeholder)')
MARKER = re.compile(r'\[REDACTED:[a-z-]+\]')
# 2026-12-23: match only the last word of a key name and scan the prefix (GITHUB_ and so on) to the left. The old rule matched token, secret and pwd
#   only on their own, so GITHUB_TOKEN, JWT_SECRET and DB_PWD leaked, and long lines took quadratic time.
KEY_WORD = (r'(api[_-]?key|secret[_-]?(?:access[_-]?)?key|shared[_-]?access[_-]?key|account[_-]?key|private[_-]?key'
            r'|signing[_-]?key|encryption[_-]?key|password|passwd|passphrase|(?<![A-Za-z0-9])pass|pwd|token|secret)')
ASSIGN = re.compile(r'(?i)' + KEY_WORD + r'''\b["']?\]?\s*(?::\s*[A-Za-z_][\w<>?\[\].]*\s*)?(?::=|=>|[:=])\s*'''
                    r'''(?:([@$]|[bfru]{1,2})?(?:"([^"\n]*)"|'([^'\n]*)'|`([^`\n]*)`)|([^\s,;}\n]+))''')
# 2026-12-23 (v9.5): the same assignment with the whole literal, past an escaped (\") or doubled ("") quote. ASSIGN stops at the first quote and the rest
#   of the value was printed. Both spans are masked together, so a path that ends in a backslash cannot hide the value after it.
ASSIGN_WHOLE = re.compile(ASSIGN.pattern.split('(?:([@$]', 1)[0] + r'''([@$]|[bfru]{1,2})?(?:"((?:[^"\\\n]|\\.|"")*)"|'((?:[^'\\\n]|\\.|\'\')*)'|`((?:[^`\\\n]|\\.)*)`)''')
KEY_CHARS = frozenset('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-')
# 2026-09-07: mask an unquoted value only when it looks like a token: at least one digit, only [A-Za-z0-9_+/=~%-], 4 or more characters.
#   v8.1 masked anything in the value position and erased identifiers, types and expressions such as `try` in `let token = try …`,
#   `String` in `let secret: String` and `pwd = os.getcwd()`. Reviewers went blind in payment and auth code.
#   Quoted string literals are always masked, whatever their length (the literal itself is the finding).
UNQUOTED_SECRETISH = re.compile(r'(?=.*\d)[A-Za-z0-9_\-+/=~%]{4,}')
# 2026-12-23: unquoted passwords with symbols (DB_PASSWORD=p@ss!w0rd). Only with letters, digits and symbols and 8 or more characters
UNQUOTED_STRONG = re.compile(r'(?=.*\d)(?=.*[A-Za-z])(?=.*[@!#^&*])[A-Za-z0-9_\-+/=~%@!#^&*]{8,}')
# 2026-12-24: an unquoted value may be followed by the end of the text around it, as in "https://host/?access_token=abc123", (password=abc123). or by a word in
#   a script without spaces. That made the whole value look like code, and it was printed.
def bare(value):
    value = re.split(r'["\'`]|[^\x00-\x7f]', value, maxsplit=1)[0]
    return value if re.search(r'[(\[<]', value) else value.rstrip(')]>\\.:?')


# Flag a masked value that looks like a call or a statement. Masking could hide running code
CODE_LIKE = re.compile(r'(?<!\w)[A-Za-z_]\w*\s*\(|\$\(|;\s*\S')
PATTERNS = [
    ('aws-access-key', re.compile(r'\b(?:AKIA|ASIA)[0-9A-Z]{16}\b'), 0),
    ('bearer-token', re.compile(r'(?i)\bBearer\s+([A-Za-z0-9._~+/=-]{8,})'), 1),
    ('basic-auth', re.compile(r'''(?i)(?:authorization["']?\s*[:=]\s*["']?\s*|["'])Basic\s+(?=[A-Za-z0-9+/]*[0-9=])([A-Za-z0-9+/]{12,}={0,2})'''), 1),
    # 2026-12-23: added GitLab, GitHub fine-grained, npm, Stripe, SendGrid, Hugging Face, Shopify, DigitalOcean and Google OAuth formats
    ('provider-token', re.compile(
        r'\b(?:xox[baprs]-[A-Za-z0-9-]{10,}|xapp-[A-Za-z0-9-]{10,}|gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}'
        r'|glpat-[A-Za-z0-9_-]{16,}|npm_[A-Za-z0-9]{20,}|[sr]k_(?:live|test)_[A-Za-z0-9]{10,}|whsec_[A-Za-z0-9+/=]{16,}'
        r'|SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}|hf_[A-Za-z0-9]{20,}|shp(?:at|ss|ca|pa)_[A-Fa-f0-9]{20,}|dop_v1_[a-f0-9]{32,}'
        r'|ya29\.[A-Za-z0-9_-]{20,}|sk-(?:proj-)?[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{35})\b'), 0),
    ('webhook-url', re.compile(r'(?:hooks\.slack\.com/(?:services|workflows)|discord(?:app)?\.com/api/webhooks)/([A-Za-z0-9/_-]{20,})'), 1),
    ('connection-password', re.compile(r'''(?i);\s*(?:password|pwd|accountkey|sharedaccesskey)\s*=\s*([^;"'\s]{3,})'''), 1),
    # 2026-12-23: do not cross quotes or brackets. Running code between two URLs was masked as a password
    ('url-password', re.compile(r'''://[^\s/:@"'`<>(){}]{0,256}:([^\s/@"'`<>(){}|;,]{1,256})@'''), 1),
    ('jwt', re.compile(r'\beyJ[A-Za-z0-9_-]{4,4096}\.[A-Za-z0-9_-]{4,4096}\.[A-Za-z0-9_-]{4,4096}\b'), 0),
]
PRIVATE_BEGIN = re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----')
PRIVATE_END = re.compile(r'-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----')
PEM_BODY = re.compile(r'[A-Za-z0-9+/=]*|(?:Proc-Type|DEK-Info|Version|Comment|Hash):.*')
# 2026-12-23: characters that are invisible or reorder the display. They exposed an attack that showed fake code after a comment as its own line (tabs and joiners stay).
# 2026-12-27: also fillers that work as an invisible name in code, and the invisible letters (U+E0000 and up) with which a text reaches an AI that no person can see.
INVISIBLE = re.compile('[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b\u200e\u200f\u2028-\u202e\u2060-\u206f\u3164\ufeff\uffa0\ufff9-\ufffb'
                       '\U000e0000-\U000e01ef]')

UNPRINTABLE = re.compile('[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]')  # in a file name


def one_newline(text):
    """Without a byte order mark and with LF only, so that ^ and $ find the same in the whole text as in a single line."""
    return text.removeprefix('\ufeff').replace('\r\n', '\n').replace('\r', '\n')


def source_lines(text):
    """Split only on LF, CRLF and CR, like editors and compilers. str.splitlines also splits on form feed and U+2028."""
    lines = one_newline(text).split('\n')
    if lines and not lines[-1]:
        lines.pop()
    return lines


def visible(text):
    return INVISIBLE.sub(lambda m: f'⟦U+{ord(m[0]):04X}⟧', text)


def shown_name(rel):
    """A path without characters that end a line or turn the text around: such a name printed lines that looked like those of the tools (2026-12-27)."""
    return UNPRINTABLE.sub(lambda m: f'⟦U+{ord(m[0]):04X}⟧', rel)


def digest(data):
    return hashlib.sha256(data).hexdigest()


# 2026-12-23: do not trust .git/config of the target. Commands set as fsmonitor, hooks, filters or external diff run on a plain status or diff.
# 2026-12-24: log.showSignature makes a plain git log start the program named in gpg.program.
GIT_SAFE = {'log.showSignature': 'false', 'core.fsmonitor': 'false', 'core.hooksPath': os.devnull, 'core.untrackedCache': 'false',
            'safe.bareRepository': 'explicit', 'diff.external': '', 'core.pager': 'cat', 'core.sshCommand': 'false',
            'protocol.allow': 'never'}
GIT_OLDEST = (2, 31)  # older versions ignore the settings passed in the environment, so nothing would protect against the config of the target
GIT_SECONDS = 120     # a first git log of a very large project takes longer than 20
GIT_RUNS = re.compile(r'(?:filter\..*\.(?:clean|smudge|process|required)|diff\..*\.(?:command|textconv))', re.I | re.S)


def git_env(settings):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith('GIT_') or k in ('GIT_EXEC_PATH', 'GIT_CONFIG_GLOBAL', 'GIT_CONFIG_SYSTEM', 'GIT_CONFIG_NOSYSTEM')}
    env.update(GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0', GIT_LITERAL_PATHSPECS='1', GIT_CONFIG_COUNT=str(len(settings)))
    for i, (key, value) in enumerate(settings.items()):
        env[f'GIT_CONFIG_KEY_{i}'], env[f'GIT_CONFIG_VALUE_{i}'] = key, value
    return env


def run_git(root, args, settings):
    try:
        p = subprocess.run(['git', '-C', str(root), *args], capture_output=True, timeout=GIT_SECONDS, env=git_env(settings))
        return p.stdout if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


@lru_cache(maxsize=1)
def git_version():
    """(2, 50) or None without Git."""
    try:
        found = re.search(rb'(\d+)\.(\d+)', subprocess.run(['git', '--version'], capture_output=True, timeout=GIT_SECONDS).stdout)
    except (OSError, subprocess.SubprocessError):
        return None
    return found and tuple(map(int, found.groups()))


@lru_cache(maxsize=64)
def git_settings(root, stamp):
    """Blank every filter and diff command named in the target's config. git config only reads the settings and runs no command.
    None when that is impossible: then Git is not used at all."""
    settings = dict(GIT_SAFE)
    if (git_version() or (0,)) < GIT_OLDEST:
        return None
    listing = run_git(root, ['config', '--list', '--show-scope', '--name-only', '-z'], settings)
    if listing is None:
        return None
    parts = listing.decode('utf-8', 'replace').split('\0')
    for scope, key in zip(parts[::2], parts[1::2]):
        if scope in ('local', 'worktree') and GIT_RUNS.fullmatch(key):
            settings[key] = 'false' if key.lower().endswith('.required') else ''
            if key.lower().startswith('filter.'):
                settings[key.rsplit('.', 1)[0] + '.required'] = 'false'
    return settings


def config_stamp(root):
    for folder in (Path(root), *Path(root).parents):
        marker = folder / '.git'
        if marker.exists():
            files = [marker / 'config', marker / 'config.worktree'] if marker.is_dir() else [marker]
            return tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files if f.exists())
    return ()


def git_bytes(root, *args):
    root = str(Path(root).resolve())
    settings = git_settings(root, config_stamp(root))
    return None if settings is None else run_git(root, args, settings)


def git_problem(root):
    """Why Git cannot be used although this folder belongs to a repository, or None."""
    if not any((folder / '.git').exists() for folder in (Path(root), *Path(root).parents)) or git(root, 'rev-parse', '--is-inside-work-tree') is not None:
        return None
    version = git_version()
    if version is None:
        return 'Git is not installed'
    if version < GIT_OLDEST:
        return f'Git {version[0]}.{version[1]} is too old, {GIT_OLDEST[0]}.{GIT_OLDEST[1]} is needed'
    return 'Git refuses this folder. Run git status there to see why, for example another owner of the folder'


def git(root, *args):
    out = git_bytes(root, *args)
    return None if out is None else out.decode('utf-8', 'replace')


def tracked_files(root):
    data = git(root, 'ls-files', '-z', '--full-name')
    top = git(root, 'rev-parse', '--show-toplevel')
    if data is None or top is None:
        return None
    base, target = Path(top.strip()).resolve(), Path(root).resolve()
    result = set()
    for name in data.split('\0'):
        if name:
            try:
                result.add((base / name).relative_to(target).as_posix())
            except ValueError:
                pass
    return result


def confined(root, rel):
    """Exact relative paths only. No basename fallback or symlink traversal."""
    root, rel = Path(root).expanduser().resolve(strict=True), Path(rel)
    if rel.is_absolute() or '..' in rel.parts or not rel.parts:
        raise UsageError('Use the exact relative path inside the target')
    p = root
    for part in rel.parts:
        p = p / part
        if p.is_symlink():
            raise UsageError('Symbolic links are not followed')
    p = p.resolve(strict=True)
    if not p.is_relative_to(root) or not p.is_file():
        raise UsageError('Not a regular file inside the target')
    return p


def read_bytes(path):
    with open(path, 'rb') as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise UsageError('Over the 4 MB read limit')
    if b'\0' in data:
        raise UsageError('Binary file. Check it separately')
    try:
        data.decode('utf-8')
    except UnicodeDecodeError:
        raise UsageError('Not a UTF-8 file. Check a UTF-8 copy or record it in limitations') from None
    return data


LOCALIZATION_EXT = ('.strings', '.stringsdict', '.xcstrings')


def value_shape(value):
    """2026-12-02 T06 (F23): report only the shape of a masked value (character classes), never the value.
    It helps the reviewer tell a token from a plain string such as an icon name."""
    kinds = [name for name, pattern in (('letters', r'[A-Za-z]'), ('digits', r'\d'),
                                        ('symbols', r'[^A-Za-z0-9\s\x80-\U0010ffff]'), ('space', r'\s'),
                                        ('non-ascii', r'[^\x00-\x7f]')) if re.search(pattern, value)]
    return '+'.join(kinds) or 'empty'


PEM_WINDOW = 400
CODE_LINE = re.compile(r"[(){};<>]|[\w\])]\s*(?::=|=)\s*[\w\"'`\[]")


def private_key_lines(lines):
    """Line numbers of a private key block, sealed through the end marker. When code is mixed in (a PEM parser), narrow it to key-like lines.
    Without an end marker, seal the following chunk and base64 lines in a window after it. Never seal to the end of the file."""
    def body(line):
        return re.sub(r'''\\n|["'+,\s\\]''', '', line)

    def looks_pem(line):
        return len(body(line)) >= 40 and PEM_BODY.fullmatch(body(line))

    sealed = set()
    for i, line in enumerate(lines):
        if i in sealed or not PRIVATE_BEGIN.search(line):
            continue
        sealed.add(i)
        if PRIVATE_END.search(line):
            continue
        last = min(i + PEM_WINDOW, len(lines))
        end = next((j for j in range(i + 1, last) if PRIVATE_END.search(lines[j])), None)
        inside = range(i + 1, last if end is None else end)
        if end is not None:
            sealed.add(end)
            if not any(CODE_LINE.search(lines[j]) for j in inside):
                sealed.update(inside)
                continue
        for j in inside:
            if not lines[j].strip() or CODE_LINE.search(lines[j]):
                break
            sealed.add(j)
        sealed.update(j for j in inside if looks_pem(lines[j]))
    return sealed


def assignment_spans(raw):
    whole = (m for m in ASSIGN_WHOLE.finditer(raw)) if '\\' in raw or '""' in raw or "''" in raw else ()
    for m in (*ASSIGN.finditer(raw), *whole):
        group = next(i for i in range(3, m.re.groups + 1) if m.group(i) is not None)
        value = m.group(group) if group != 6 else bare(m.group(group))
        if not value or MARKER.fullmatch(value) or raw[m.end(1):m.end(1) + 1] == ']' and '[REDACTED:' in raw[max(0, m.start(1) - 30):m.start(1)]:
            continue
        if group == 6 and not (UNQUOTED_SECRETISH.fullmatch(value) or UNQUOTED_STRONG.fullmatch(value)):
            continue  # 2026-09-07: identifiers, types and expressions are not secrets
        if (group == 5 and '${' in value) or (m.group(2) or '').lower() in ('f', '$', 'fr', 'rf') and '{' in value:
            continue  # 2026-12-23: a string with an interpolated variable is an expression, not a value
        start = m.start(1)
        while start and raw[start - 1] in KEY_CHARS:
            start -= 1
        if re.sub(r'[_-]', '', value).lower() == re.sub(r'[_-]', '', raw[start:m.end(1)]).lower():
            continue  # 2026-09-07: not a secret when the value is the key name itself, as in `case token = "token"`
        label = re.fullmatch(r'[A-Za-z][A-Za-z0-9]{0,11}[._-]([\w-]{12,})', value)
        if label and re.sub(r'[_-]', '', label[1]).lower() == re.sub(r'[_-]', '', raw[start:m.end(1)]).lower():
            continue  # 2026-12-23 (v9.5): the same with a short prefix and a long name, as in `cloudAccountToken = "cm_cloudAccountToken"`
        yield (m.start(group), m.start(group) + len(value), 'credential', bool(PLACEHOLDER.match(value)))


def make_up(raw):
    """What a line consists of that is too long to show: enough to tell a row of numbers from packed code, and nothing of its text."""
    return f'{len(raw):,} characters, {sum(map(str.isdigit, raw)) * 100 // len(raw)}% digits, {sum(map(str.isalpha, raw)) * 100 // len(raw)}% letters'


def redact_lines(text, sensitive_file=False, assignment_rules=True):
    """Mask all detected spans. Recognized credential files are withheld in full.

    2026-09-07: assignment_rules=False is for iOS localization files. UI text such as `"login.password" = "Password";`
    was masked by the name=value rule. Token-shaped patterns (PATTERNS) are still masked in those files.
    """
    result, lines, before = [], source_lines(text), ''
    keys = private_key_lines(lines)
    for number, raw in enumerate(lines, 1):
        in_block = number - 1 in keys
        if sensitive_file or in_block or len(raw) > 12000:
            kind = 'secret-file' if sensitive_file else ('private-key' if in_block else 'long-line')
            result.append({'line': number, 'text': f'[REDACTED:{kind}]' + (f' {make_up(raw)}' if kind == 'long-line' else ''),
                           'kinds': [kind], 'placeholder': False, 'withheld': True, 'masked': []})
            continue
        spans = list(assignment_spans(raw)) if assignment_rules else []
        for kind, pattern, group in PATTERNS:
            for m in pattern.finditer(raw):
                if not MARKER.fullmatch(m.group(group)):
                    spans.append((*m.span(group), kind, bool(PLACEHOLDER.match(m.group(group)))))
        for start, end, kind in more_spans(raw, before):
            if not MARKER.search(raw[start:end]) and not (kind == 'credential' and PLACEHOLDER.match(raw[start:end])):
                spans.append((start, end, kind, False))
        before = raw if raw.strip() and not raw.lstrip().startswith('<!--') else before
        merged = []
        for start, end, kind, placeholder in sorted(spans):
            if merged and start < merged[-1][1]:
                a, b, k, ph = merged[-1]
                merged[-1] = (a, max(b, end), k, ph and placeholder)
            else:
                merged.append((start, end, kind, placeholder))
        pieces, at = [], 0
        for start, end, kind, _ in merged:
            pieces += [visible(raw[at:start]), f'[REDACTED:{kind}]']
            at = end
        pieces.append(visible(raw[at:]) if number > 1 or at else visible(raw[at:].removeprefix('\ufeff')))
        result.append({'line': number, 'text': ''.join(pieces),
                       'kinds': sorted({x[2] for x in merged}),
                       'placeholder': bool(merged) and all(x[3] for x in merged),
                       'withheld': False,
                       # 2026-12-02 T06 (F23): kind, length and shape of each masked spot, never the value. The marker stays the same (old quotes)
                       'masked': [{'kind': kind, 'length': end - start, 'shape': value_shape(raw[start:end]),
                                   **({'code_like': True} if CODE_LIKE.search(raw[start:end]) else {})}
                                  for start, end, kind, _ in merged]})
    return result


@lru_cache(maxsize=2)  # a report quotes the same file many times in a row. Nobody may change the rows
def masked_text(rel, data):
    """Turn bytes into masked lines with the rules for this file name (working copy and old commits alike)."""
    return redact_lines(data.decode('utf-8'), is_secret_file(rel),
                        assignment_rules=not rel.lower().endswith(LOCALIZATION_EXT))


def safe_source(root, rel):
    if is_secret_file(rel):  # 2026-12-23 (v9.5): decided by name alone, before opening the file
        raise UsageError('Possible secret file. It is not opened. Record only that it exists')
    data = read_bytes(confined(root, rel))
    return data, masked_text(rel, data)


def load_json(path):
    return json.loads(Path(path).expanduser().read_text(encoding='utf-8'))


def write_new(path, text, target=None):
    path = Path(path).expanduser().absolute()
    if target and path.resolve().is_relative_to(Path(target).expanduser().resolve()):
        raise UsageError('Save outputs outside the review target')
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode('utf-8')  # bytes, because text mode changes line ends
    with path.open('xb') as stream:
        stream.write(data)
    if path.read_bytes() != data:
        raise ValueError('Saved file does not match after reading back')
    return path


WORKER_SLUG = re.compile(r'[a-z0-9][a-z0-9-]{0,40}')


def receipt_name(worker=None):
    """2026-09-09: a fanout worker writes its own receipt file (reads-<worker>.jsonl) so concurrent writes never mix. The checker reads every reads*.jsonl."""
    if worker is None:
        return RECEIPT_NAME
    if not WORKER_SLUG.fullmatch(worker):
        raise UsageError('A worker slug uses lowercase letters, digits and hyphens')
    return f'reads-{worker}.jsonl'


def receipt_run(work):
    # Legacy work directories have no marker. New runs verify it against the frozen manifest.
    marker = Path(work) / '.run-id'
    if marker.is_symlink():
        raise UsageError('Invalid review run link')
    if not marker.exists():
        return None
    value = marker.read_text(encoding='utf-8').strip()
    if not re.fullmatch(r'[a-f0-9-]{36}', value):
        raise UsageError('Review run mismatch')
    return value


def append_receipt(work, record, name=RECEIPT_NAME):
    """2026-09-09: reading receipt. Append one line per range read_source actually returned, so only those ranges can enter coverage."""
    work = Path(work).expanduser().absolute()
    work.mkdir(parents=True, exist_ok=True)
    run_id = receipt_run(work)
    if run_id:
        record = dict(record, run_id=run_id)
    path = work / name
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise UsageError('The receipt must be a regular file, not a link')
    def open_log(filename, flags):
        return os.open(filename, flags | getattr(os, 'O_NOFOLLOW', 0), 0o600)

    with open(path, 'ab', opener=open_log) as stream:
        cut = stream.tell() and path.read_bytes()[-1:] != b'\n'  # a write that was interrupted must not swallow this one
        stream.write((b'\n' if cut else b'') + json.dumps(record, ensure_ascii=False).encode('utf-8') + b'\n')


def load_receipts(path):
    path = Path(path)
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding='utf-8', errors='replace').split('\n'):  # do not split on U+2028 inside a file name
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue  # a broken line is not a receipt
    return rows


def valid_receipts(paths, entries):
    """Filling drafts, merging workers and the final check share the same file, content and range rules."""
    for path in paths:
        if path.is_symlink():
            raise UsageError('Receipt links are not read')
        run_id = receipt_run(path.parent)
        for row in load_receipts(path):
            if not isinstance(row, dict) or not isinstance(row.get('file'), str):
                continue
            if row.get('run_id') != run_id:
                continue
            entry, worker = entries.get(row['file']), row.get('worker')
            start, end = row.get('start'), row.get('end')
            if worker is not None and (not isinstance(worker, str) or not WORKER_SLUG.fullmatch(worker)):
                continue
            if (entry and path.name == receipt_name(worker) and row.get('sha256') == entry['sha256']
                    and type(start) is int and type(end) is int and 1 <= start <= end <= entry['lines']):
                yield row


def error_reason(error):
    """The message of a usage error, which is safe to show. Of any other error only the type and the line of the tool: its text may hold source or a secret."""
    if isinstance(error, UsageError):
        return str(error)
    frames = traceback.extract_tb(error.__traceback__)
    where = f' at {Path(frames[-1].filename).name}:{frames[-1].lineno}' if frames else ''
    return f'{type(error).__name__}{where}. Check the path, the format and the permissions'
