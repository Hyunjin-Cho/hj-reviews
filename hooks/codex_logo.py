#!/usr/bin/env python3
"""Shows the start logo in Codex. Codex runs this with every prompt and draws the message it gets back. The AI never sees that message.

A hook can send one message and change nothing later, so the lighthouse stands still here. tools/draw_codex_logo.mjs makes codex_logo.json from logo.ts.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
CALLED = re.compile(r'(?<![\w$-])\$(?:hj-reviews:)?(hj-review(?:-ultra)?)(?![\w:-])')
INDENT = 4  # Codex moves every line of a message to the right by this
SMALLEST = 44  # columns for the small picture. Used when nobody knows how wide the window is


def in_a_terminal(event):
    """The desktop app and the editors would print the color codes as letters. The first line of the session names the program."""
    with open(event['transcript_path'], encoding='utf-8') as session:
        return json.loads(session.readline())['payload']['originator'] in ('codex-tui', 'codex_cli_rs')


def columns():
    """A hook has no window, and what started it may be a server in the background. So this looks at all terminals that run Codex and takes the narrowest. 0 when there is none."""
    widths = []
    try:
        listed = subprocess.run(['ps', '-axo', 'tty=,comm='], capture_output=True, text=True, timeout=2).stdout
        for terminal in {line.split()[0] for line in listed.splitlines() if re.search(r'(?:^|[\s/])codex$', line.strip())}:
            if '?' not in terminal:
                window = os.open(f'/dev/{terminal}', os.O_RDONLY | os.O_NOCTTY)
                widths.append(os.get_terminal_size(window).columns)
                os.close(window)
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return 0
    return min(widths, default=0)


def draw(rows):
    """Two pixels per character, one above the other: the upper one is the color of the letter, the lower one the color behind it."""
    def color(row, at):
        return ';'.join(str(int(row[i:i + 2], 16)) for i in range(at, at + 6, 2))

    lines = []
    for top, below in zip(rows[::2], rows[1::2]):
        line, last = '', None
        for at in range(0, len(top), 6):
            now = f'\x1b[38;2;{color(top, at)};48;2;{color(below, at)}m'
            line += ('' if now == last else now) + '\u2580'
            last = now
        lines.append(line + '\x1b[0m')
    return lines


def logo(event, environment=os.environ, width=columns):
    called = CALLED.search(event['prompt'])
    if not called or not in_a_terminal(event):
        return None
    version = json.loads((HERE.parent / '.codex-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version'].rsplit('.', 1)[0]
    lines = [f"\x1b[33mHJ REVIEW v{version}\x1b[0m  {'ultra, ' if called[1].endswith('ultra') else ''}reading every line"]
    # The Terminal of older Macs shows wrong colors. It is the one without COLORTERM
    if 'NO_COLOR' not in environment and (environment.get('COLORTERM') or environment.get('TERM_PROGRAM') != 'Apple_Terminal'):
        pictures = json.loads((HERE / 'codex_logo.json').read_text(encoding='utf-8'))[called[1]]
        room = width() or SMALLEST
        fitting = [rows for rows in pictures if len(rows[0]) // 6 + INDENT <= room]
        lines += draw(fitting[0]) if fitting else []
    return '\n'.join(lines)


def main():
    try:
        message = logo(json.loads(sys.stdin.buffer.read()))
        if message:
            print(json.dumps({'systemMessage': message}))  # ASCII only, whatever the encoding of the terminal is
    except Exception:  # noqa: BLE001 - a logo must never stop a review
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
