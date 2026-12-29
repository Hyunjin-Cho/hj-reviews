# Installing and maintaining

> **As of:** 2026-12-29

## What is installed

Each of the two skill folders works alone. It needs Python 3.10 or later and nothing else. Git is used when it is there.

| File | What it is |
|---|---|
| `SKILL.md` | The first thing the AI reads: one command and a few rules |
| `skill.json` | Name and highest number of reviewers. With `SKILL.md` and `agents/openai.yaml` the only difference between the two skills |
| `scripts/lead.py`, `scripts/reviewer.py` | The two tools the AI calls. They keep the state and say what to do next |
| `scripts/validate_report.py` | Checks a finished report against its data and the source |
| `references/lead.md`, `references/reviewer.md` | The wording the tools print, one section per moment. Change instructions here, not in the code |
| `references/method.md` | What was measured, and what the tools can and cannot prove |
| `scripts/secret_forms.py`, `scripts/steering.py` | Which secrets are masked and which texts to an AI are named. A new form needs an example in `tests/test_secrets.py` or `tests/test_steering.py`, and ordinary code next to it that has to stay as it is |
| `scripts/locales/` | Fixed wording of the report, one file per language with the same keys |

`lead.py look` measures the project ([survey.py](../skills/hj-review/scripts/survey.py), [sizing.py](../skills/hj-review/scripts/sizing.py)). `lead.py start` writes a start list with the checksum of every file, and one brief per reviewer ([assignment.py](../skills/hj-review/scripts/assignment.py)). Everything a reviewer or the lead decides is a small file in the `.work` folder. The report is computed from those files each time ([record.py](../skills/hj-review/scripts/record.py), [report_pages.py](../skills/hj-review/scripts/report_pages.py)).

Records have `schema_version` 10. A report of an older version is checked with the version that made it.

## Installing

~~~sh
python3 tools/install.py --target claude                  # shows the differences, writes nothing
python3 tools/install.py --target claude --write          # backs up, installs, reads back
python3 tools/install.py --target claude --write --prune  # also removes files of an older version, after the backup
python3 tools/install.py --target codex --write           # the same for Codex, into ~/.agents/skills
~~~

Backups go to `~/.hj-reviews/backups`. When something fails, the old state is restored. Files this repository does not ship stop the installation unless `--prune` is given. Symbolic links are not followed. Do not edit installed copies: change the repository and install again.

## Platforms

| Tool | Folder | How to call it |
|---|---|---|
| Claude Code | `~/.claude/skills`, or the plugin | `/hj-review`. The plugin in `claude -p`: `/hj-reviews:hj-review` |
| Codex | `~/.agents/skills`, or the plugin | `$hj-review`, as a plugin `$hj-reviews:hj-review` |
| OpenCode | the plugin in `~/.cache/opencode`, named in `~/.config/opencode/opencode.json`. It also reads `~/.claude/skills` and `~/.agents/skills` | `/hj-review` |

- Confirmed with real reviews of v10 on macOS (2026-12-23 and 24): Claude Code and Codex up to the finished report, with several reviewers. All tests of the tools run on macOS, Windows and Linux for every pull request ([tests.yml](../.github/workflows/tests.yml)). They call no AI.
- In OpenCode (2026-12-29, v2.6.7, Linux) the installation, both commands, the logo and the preview with the choice of reviewers were tried. A review up to the finished report still has to be seen once.
- Only these three are supported (Claude Code and Codex decided 2026-12-24, OpenCode 2026-12-29). The skills follow the open format, so another tool may load them, but nothing is prepared or tested for that.
- The skills never start by themselves. Claude Code follows `disable-model-invocation`, Codex follows `allow_implicit_invocation: false`, and the OpenCode plugin sets `autoinvoke: false`.
- Keep one copy per tool. Codex also reads its older folder `~/.codex/skills` and shows a skill twice when it is in both. Remove the old copy there.
- **Claude Code** runs the three tools without asking, and reads and writes `~/Documents/Code-Reviews`. The rules in `allowed-tools` compare the letters of a command, so quotes, `python3 -B` or a pipe ask again. With another output folder (`HJ_REVIEW_OUTPUT_DIR`) writing there asks too.
- **The short names of the Claude Code plugin** (2026-12-29, v2.1.358). Since v2.1.216 Claude Code lists the skills of a plugin with its name in front. [hooks/register.tsx](../hooks/register.tsx) registers `/hj-review` and `/hj-review-ultra`, hides the long names and starts them. Claude Code refuses a name that a skill already answers to, so the plugin has its own `SKILL.md` files with the long name in `.claude-plugin/skills`, and `marketplace.json` points to them. `tools/sync_shared.py` makes them from those in `skills/`, `tools/check.py` notices when they are old. The line in the conversation still shows the long name, a plugin cannot change it. Where the hooks do not run, only the long names work. With `claude --plugin-dir` the list shows the long names, because it does not read `marketplace.json`. `metadata.internal` keeps `npx skills` from installing these files (tried with 1.13.0). Codex takes the ones in `skills/` (tried with 0.180.0).
- **Codex** works with 3 agents at once unless `agents.max_concurrent_threads_per_session` is set (measured 2026-12-23, codex-cli 0.179.0). `lead.py` then works in rounds. In default mode its question tool `request_user_input_async` returns at once and shows the choices only after Shift+Left (seen 2026-12-27, codex-cli 0.180.0). So the lead writes the choices as a message and ends its turn. `codex exec --ephemeral` cannot start agents. In a sandbox pass a folder it may write to with `--output-dir`.
- **OpenCode** knows no folder like `.claude-plugin`. It reads `package.json` at the top of this repository, so that file has to stay there, and loads [hooks/opencode/server.ts](../hooks/opencode/server.ts), which registers the skills and commands, and [hooks/opencode/tui.tsx](../hooks/opencode/tui.tsx), which draws the logo. `package.json` has no version, because npm wants three numbers. The logo reads the one in `.claude-plugin/plugin.json`. The plugin stays on the commit it installed until `opencode plugin update`. Right after its server starts, that command says once that the plugin is not configured (seen with 2.6.7). A copy of the skills in `~/.config/opencode/skills` is not needed next to it. To try a change, commit it and install it into an empty home folder: `HOME=/tmp/try opencode plugin add "git+file:///path/to/hj-reviews#branch"`. When OpenCode is running, give that one another port first: `HOME=/tmp/try opencode service set port 49911`.
- **Windows** needs a `python3` command that starts Python 3.10 or later. The Python Install Manager brings one. The commands of the skill use slashes in paths, so that Git Bash reads them.
- Report folders are created for the user alone (mode 700, on Windows from Python 3.13 on). Folders that exist keep their rights.
- The skills set neither model nor effort. Reviewers get those of the session.

## The start logo

[hooks/register.tsx](../hooks/register.tsx) places one row under the line that starts a review, [hooks/logo.ts](../hooks/logo.ts) draws it. Decided 2026-12-27.

- Every review shows only the picture of its own skill: sunset for `hj-review`, a green sky for `hj-review-ultra`. `assets/hj-reviews.gif` with both is for the README.
- The plugins in Claude Code (from v2.1.314 on), in Codex (seen with 0.180.0) and in OpenCode (seen with 2.6.7) show it. The other ways to install have nothing that could draw, and a picture in the answer of the AI would cost tokens.
- The terminal gets colored cells that are painted again every 80 ms. The desktop app and VS Code get the same scene as an SVG that moves by itself. After 3.2 seconds it stands still. Below 74 columns it is a small lighthouse without the big letters, below 42 one line of text.
- The model never sees the row. When the logo fails, the review starts without it.
- **Codex** draws the message of a hook with its colors. [hooks/codex_logo.py](../hooks/codex_logo.py) sends the last picture as such a message, because a hook cannot change it later. It runs with every prompt and answers only when a review is called in a terminal. Often a server in the background runs it, so it knows nothing about the window and measures all windows of Codex instead. The desktop app and the editors would show the color codes as letters, so they get nothing. After each update of the plugin Codex asks again whether to trust the hook.
- After a change in `logo.ts` run `node tools/draw_codex_logo.mjs --write`. GitHub compares the two.
- **OpenCode** draws the same scene as cells above the prompt. The next message takes it away.
- It has tests of its own: `claude plugin test .`. GitHub runs them, too. They cannot load a file that uses `node:fs`, so what they test in `hooks/opencode` is in `skills.ts`.
- `assets/hj-reviews.gif` at the top of the README shows both logos as Claude Code draws them (2026-12-27): `scene()` of `logo.ts` every 80 milliseconds, in one file so that they move together. It has no version, so it stays right until the drawing changes.
- `assets/icon.png` is the same lighthouse, 24 pixels at 42 times their size. The Claude directory takes it once, at the first submission.

## After a change

~~~sh
python3 tools/sync_shared.py --write   # copies the shared files from hj-review to hj-review-ultra, makes the SKILL.md files of the Claude Code plugin
python3 tools/check.py                 # all tests, and whether the two skills still agree. GitHub runs the same line
~~~

- Edit shared files only in `skills/hj-review`.
- A version has two numbers, such as 10.8, and is written the same everywhere (decided 2026-12-27). Claude Code and Codex update from 10.5.1 to 10.6 (tried the same day).
- A new tool that the AI calls has to be added to `allowed-tools` in both `SKILL.md` files.
- Change the numbers in `sizing.py` only together with a measurement, and write it into `method.md`.
- After a change to an instruction, let a real session run a small review and read its log. The tests cannot see whether an AI understands a sentence. [How to measure the effect](evaluation.md)

Documentation of the platforms: [Claude Code skills](https://code.claude.com/docs/en/skills) · [Codex skills](https://learn.chatgpt.com/docs/build-skills) · [Codex hooks](https://learn.chatgpt.com/docs/hooks) · [OpenCode plugins](https://opencode.ai/docs/build/plugins)
