"""Instructions that the tools print at the moment they are needed. The wording is in references/*.md, one section per moment, so it can be edited without code."""
from functools import lru_cache
import os
from pathlib import Path
import re
import shlex

from _review_common import UsageError

FOLDER = Path(__file__).resolve().parents[1] / 'references'
SCRIPTS = Path(__file__).parent  # exactly as called: approval rules compare the letters of the command

WINDOWS_PATH = re.compile(r'(?:[A-Za-z]:|\.{1,2}|~|\\)?\\')


@lru_cache(maxsize=8)
def sections(name):
    try:
        parts = re.split(r'(?m)^## (.+)$', (FOLDER / f'{name}.md').read_text(encoding='utf-8'))
    except OSError:
        raise UsageError(f'references/{name}.md is missing. Reinstall the whole skill folder') from None
    return dict(zip(parts[1::2], parts[2::2]))


def section(document, title, **fields):
    """One section, filled in. A literal brace is written twice, as in str.format."""
    if title not in sections(document):
        raise UsageError(f'references/{document}.md has no section "{title}". Reinstall the whole skill folder')
    return sections(document)[title].strip('\n').format(**fields)


def arguments(*words):
    """Words for the shell. Quotes only where they are needed. Windows paths get slashes, which every shell there accepts: Git Bash would drop a backslash (2026-12-27)."""
    return shlex.join(word.replace('\\', '/') if os.name == 'nt' and WINDOWS_PATH.match(word) else word for word in map(str, words))


def command(script, *words):
    return arguments('python3', SCRIPTS / script, *words)
