#!/usr/bin/env python3
"""Shows the start logo in the Antigravity IDE. Antigravity runs this before every call of the model (../hooks.json) and draws the Markdown it gets back.

The CLI runs the same hook but shows nothing of it (seen 2026-12-29, agy 1.6.4), so there it stays silent. It is told apart by the folder of its transcript.
The IDE is not asked for by name: its documentation names the folder antigravity-ide, but version 2.10.0 used antigravity, like the app (2026-12-29).
"""
import json
from pathlib import Path, PurePosixPath
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
# With or without the slash, because nobody promises how the IDE passes a command on. Not inside a path or another name
CALLED = re.compile(r'(?<![\w-])(?<![\w.~-]/)(hj-review(?:-ultra)?)(?![\w:/-])')


def in_the_cli(event):
    return 'antigravity-cli' in PurePosixPath(event['transcriptPath'].replace('\\', '/')).parts


def logo(event):
    """The Markdown to show, or None. One picture for each skill: hj-reviews.gif shows both and belongs to the README."""
    called = CALLED.search(event['lastUserInput'])
    first = event['invocationNum'] == 0 and event.get('rootConversationId') in (None, '', event.get('conversationId'))
    if not called or not first or in_the_cli(event):
        return None
    version = json.loads((ROOT / '.antigravity-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
    picture = ROOT / 'assets' / f'{called[1]}.gif'
    if not picture.is_file():
        return None
    return f"**HJ REVIEW v{version}** · {'ultra · ' if called[1].endswith('ultra') else ''}reading every line\n\n![HJ REVIEW]({picture.as_uri()})"


def main():
    answer = {}
    try:
        text = logo(json.loads(sys.stdin.buffer.read()))
        if text:  # systemMessage is what the AI would read. It stays empty
            answer = {'injectSteps': [{'systemMessage': {'systemMessage': '', 'metadata': {'user_markdown': text}}}]}
    except Exception:  # noqa: BLE001 - a logo must never stop a review
        pass
    print(json.dumps(answer))
    return 0


if __name__ == '__main__':
    sys.exit(main())
