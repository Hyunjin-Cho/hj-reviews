# Changelog

> **As of** 2026-12-29

All notable changes. Since v10 the report data has `schema_version` 10. Reports of older versions are checked with the version that wrote them.

## v10.9 — 2026-12-29

- Show `/hj-review` and `/hj-review-ultra` in the list of commands of Claude Code when they are installed as a plugin. It showed `/hj-reviews:hj-review`. The long names still work, and `claude -p` needs them.

## v10.8 — 2026-12-29

- Drop Antigravity. Its plugin, hook and pictures are gone. A copy that is installed there gets no more updates. Claude Code, Codex and OpenCode are supported.

## v10.7 — 2026-12-29

- Install in OpenCode as a plugin: `opencode plugin add github:Hyunjin-Cho/hj-reviews`. It brings the two skills, the commands `/hj-review` and `/hj-review-ultra` and the moving lighthouse in the terminal.
- Show the lighthouse in the Antigravity IDE, one picture for each skill. The Antigravity CLI cannot show it, so nothing is sent there.
- Judge every finding also in a review without agents. The lead sees each one next to its source again, looks for the line that proves it wrong, and can drop it with that line. Before, these findings went into the report without a second look, although the documentation said otherwise.
- Refuse findings without content. A critical finding whose reason was `TODO` used to reach the report.
- Say in the report that the code was printed for the review, not that it was read, and give the number of notes and findings. A review without a single note or finding is marked "Needs a second look" instead of "Complete".
- Show the whole version in the logo of Codex. v10.6 was shown as v10.

Reports of earlier versions keep their rules and wording, so they still pass the check.

## v10.6 — 2026-12-27

- Wait for the user's choice in Codex, too. Its question tool returns at once, so a review could start alone after a few minutes without an answer. The lead now writes the choices as a message and ends its turn. Answer with the number.
- Count only the user's own words as the choice, also for a review without agents. A rule in AGENTS.md or CLAUDE.md, a default or time that has passed no longer does.

## v10.5.0 — 2026-12-27

- Install in Codex as a plugin: `codex plugin marketplace add Hyunjin-Cho/hj-reviews`, then `codex plugin add hj-reviews@hj-reviews`.
- Show the pixel lighthouse in the terminal of Codex, too. It comes with the plugin, stands still and costs no tokens. Codex asks once whether to trust the hook that shows it.
- Tell the lead where its tools are when a platform does not fill in the folder of the skill.

## v10.4.0 — 2026-12-27

- Show a moving pixel lighthouse in Claude Code when a review starts, with a night sky for hj-review-ultra. It comes with the plugin, moves for three seconds and costs no tokens. The plugin has an icon now.
- Install in Google Antigravity as a plugin: `agy plugin install https://github.com/Hyunjin-Cho/hj-reviews`.
- Tell the lead, the scout and the reviewers to open the full output when their platform shortens what a command prints. Antigravity shows about 10,000 characters and keeps the rest in a file.

## v10.3.0 — 2026-12-27

- Mask more: keys of about 30 further services, passwords in commands, XML and property lists, signed links, national ID and card numbers, passwords named in a sentence of a comment, and long random strings without a telling name. Published test cards, contract addresses, expressions and hash names stay readable. A mark never covers code between two comments.
- Name text in the project that speaks to an AI, such as "ignore all previous instructions". The tools say so above the output, before the reviewer reads it, and the report lists the lines. This covers usual wordings in English, Korean, Japanese and Chinese, also across two comment lines and in file names. In 3.2 million lines of installed libraries and projects it named 15 places, none of them in the libraries. The rule that project content is data stays in every brief.
- Show invisible letters (Unicode tag characters) and invisible names in code. They used to reach the reviewer without a mark.
- Create report folders for the user alone. Folders that exist keep their rights.
- Do not open files with a line break in their name, and name them as problems. Such a name could print a line that looked like one of the tools.
- Work on Windows. There no reviewer got a receipt for a page, so no review could be finished, and notes with a Windows path were not understood. Print UTF-8 on every system: a Korean file name could stop the tool.
- Run all tests on macOS, Windows and Linux for every pull request.

A report of v10.2 whose quotes hold something that is masked now has to be checked with v10.2.

## v10.2.0 — 2026-12-27

- Check that the reviewer saw the lines used to dismiss each note. Require the lead to read counterevidence for serious findings. Retry pages and note checks after failed or discarded output and reject numbered placeholders in flow results.
- Share lookup options across reviewer and lead commands. Document named feature checks for solo reviews in all five languages.
- Reuse unchanged source ranges in lookups and repeated evidence in note checks. Reopen exact lines with `--expand path:start-end`. Initial pages and test requirements are unchanged.
- Preview costs before starting agents. Scouting is optional from 5,000 actual lines per part. Estimates include planning allowances for the lead and a new scout. `--budget` checks the upper estimate before starting.
- Require feature traces for mapped high risks. Use `--deep` for other owners and repeated `--feature` at solo start for named requirements. Check each answer against the reader's actual source receipts and reject repeated or empty explanations.
- Reject stale feature maps. Recheck the project and hashes on preview and start.
- Price the actual first set of whole files and honor explicit line limits. Resume the latest intact report with its budget, scope and checks. Leave partial work in scope and preserve edited pages when regenerating a report.
- Reject numbered placeholders in all five languages. Keep valid code directives and successful recovery paths. Check long test logs for earlier failures and refuse common secret-bearing arguments.
- Keep reviews read-only by default. The separate `--tests` path records authorized test outcomes. Missing or failed checks stay visible on page one. The cancellation demo exercises a failing test.
- The Codex installer now keeps the explicit invocation policy in `agents/openai.yaml` and removes the Claude-specific invocation flag from its generated frontmatter.

## v10.1.0 — 2026-12-24

Before, a recommended headcount gave every reviewer the same general questions and only other files. Now somebody looks at the project first, and every reviewer gets a position of its own.

### A scout before anybody else

- From 5,000 lines on, `lead.py look` asks for one agent that reads the core of the project before the user is asked anything. It runs on the model of the session with the highest effort (`max` in Claude Code, `xhigh` in Codex).
- The scout draws a map: the features, what a bug in each would cost, how high the risk is, 2 to 6 questions that fit only this feature, and up to 6 other angles that cross features. `scout.py` checks the map. Every pattern has to fit a file, at least 90% of the code has to belong to a feature, and no question may stand in two places.
- The scout may read about a fifth of the code, at most 12,000 lines. In a first trial without a limit it read 79% of an app of 24,000 lines, took 25 minutes and used 1.3 million new tokens, nearly as many as the review.
- The user sees the features, their risk and who would look at what, before choosing a headcount. `--focus` tells the scout and the reviewers what matters most. `--no-scout` goes on without one, for example where no agents can be started.
- A review that goes on with `--after` uses the map of the one before, as long as it fits the code that is left.

### Positions

- Owners get whole features, and shares may get up to 30% uneven so that a feature stays with one reviewer. Lines of risky features count one and a half times, so their owners get fewer. Those with a low risk count less than half.
- About one in four reviewers owns no feature. They follow one path through the code of several, such as a stop in the middle of saving, and read code again that an owner reads, too. A path without a reader of its own goes to the owner of most of its code, up to two for each. If one is still left, the report names it.
- The questions about a feature stand at the end of every page that shows its files. The result has to answer each one with a line of code, and a bad answer names its finding.
- No roles such as "you are a security expert". In published tests they did not make answers better. [Method](skills/hj-review/references/method.md)

### Report

- The first page has a table of the features: risk, lines, who read them and what was found. The details hold every question with its answer and line.

## v10.0.0 — 2026-12-24

The review was rebuilt around one idea: the tools keep the procedure, the AI only thinks about the code. Before, an AI had to keep a procedure from 8 documents in mind and typed long forms. Now it runs one line again and again, and every output says what to do next.

### A first look before anything else

- `lead.py look` measures the whole project before anybody is chosen: how much code there is, what is code and what is tests, copies, generated or bundled files, how the parts are connected, where mistakes would be severe, and which places small commits changed most often in the last year. One million lines take 3 seconds, ten million 20 to 26.
- Files that need no line-by-line reading are counted and named, not silently dropped: tests, copies, generated files, texts and translations, project files that an IDE writes, tables and folders full of data. Folders with tools for the developers can be left out with one choice, and any folder or file can be picked alone (`--only`).

### Headcount from what reviewers find, not only from what they can hold

- One reviewer now gets about 10,000 lines, and up to 50,000 to save tokens. Before it was 3,000 lines, measured as the most that fits into the context of one reviewer. How many bugs are found with how much code had not been tested. In the test, reviewers with 5,000 lines found 92% of the planted bugs, with 15,000 lines 85% and with 50,000 lines 81%. [Method](skills/hj-review/references/method.md)
- One review holds up to 1,000,000 lines with 20 reviewers. Ten million lines take 11 reviews. They took 182 before.
- More reviewers first make the shares smaller, down to 5,000 lines, and only then read risky code a second time from another position.
- `--lines 30000` reviews only the riskiest 30,000 lines now. `--after REPORT` goes on with what is left and with what has changed since. This replaces `--part K/M`.
- `hj-review` keeps its limit of 5 up to 50,000 lines, `hj-review-ultra` its limit of 20 down to 25,000. Outside of that the limit of the other one applies.
- Files that belong together go to the same reviewer: files that use each other, that were changed together, or whose names share a word. In a check on 9 public projects, one reviewer of 10,000 lines would have held both files of a later bug fix in 44% of the cases, with the split of v9.5 in 34%.

### Reading

- Code is handed out in pages, so every line is shown once. Reviewers no longer open their files range by range.
- Suspicions are written down page by page. For each one the tool shows the other places of the project that share its rare names, for example the callers or the code that reads what this line writes. Then the reviewer decides.
- No suspicion disappears: it becomes a finding, an open question, or it is dropped with the line that settles it.
- The review of a change also names functions and types that the change took away and other code still uses.
- Four positions (follow, break, connect, or all of them) replace the long check lists.
- A search of the whole project takes 0.2 seconds in one million lines and 2.5 in ten million.

### The lead and the report

- The lead opens the source of every finding again and keeps, merges, corrects or drops it. Minor findings used to go into the report unseen, and in a test all wrong findings were minor ones.
- The report is computed from the record. The first page has the verdict, what to fix first and what was not read. Details and evidence have pages of their own.
- `validate_report.py` compares every quoted line, every reading receipt and the text of the report with the source.

### Security

- A repository under review can no longer run a program through its Git settings. In v9.5 a filter set in a submodule was run, already in the preview.
- Passwords followed by a closing quote or bracket on the same line are masked, too.

### Measured

- A small app of 9,575 lines with 15 planted bugs: v10 found 14 with three reviewers and 14 alone, one run each. The last state before the release of v9.5 found 14 and 14 with three and 11 and 13 alone, two runs each. v10 cost 27 and 20% less. With five reviewers the old one found 14 and 15, with twenty all 15. v10 was not run with more than three there.
- Not measured: v9.5 against v10 on a large app, and a whole review of more than 82,000 lines.

### Smaller and stricter

- One installed skill went from 56 files and 648 KB to 31 files and 303 KB. The instructions for a review went from 92 KB in 8 documents to 18 KB in 3.
- Removed: the deep mode, reuse of older reports, focus lists, the integrity check of the skill's own files, and support for records of v8 and v9.
- Only Claude Code and Codex are supported. `tools/install.py --target agents` is gone, and `--target codex` now installs into `~/.agents/skills`, the folder that the documentation of Codex names. Nothing is prepared or tested for other tools.
- Tests, evaluation tools and examples live outside the installed skill folders.

## v9.5.0 — 2026-12-23 (local candidate)

### Language

- The skills, their documents, tools, messages, evaluation cases and tests are in English. Korean stays only where it is needed: the Korean report wording and guide, and the layout of older Korean records (`legacy_ko.py`). A test keeps it that way.
- The skills answer in the language the user writes in, from the first message to the report. `init_review.py` now requires `--language`, so the choice is made on purpose. Without a matching report language, headings are English and the text follows the user.
- Reports written by earlier versions still validate and render the same.

### Headcount

- The number the user picks applies to that review, up to 5 or 20, even when a general rule in `CLAUDE.md` or `AGENTS.md` is lower. The skill mentions such a rule once. Platform limits still apply and only split the work into rounds.
- The headcount follows the amount of code: about one reviewer per 3,000 lines, one more for critical code. `hj-review` now covers up to 15,000 lines, `hj-review-ultra` everything above. Before, 60,000 lines could mean 12,000 lines per reviewer.
- Code above 60,000 lines is reviewed in parts of at most 20 reviewers. `init_review.py --dry-run` lists the parts with reviewers and tokens, `--part K/M` starts one. Before, a million lines got 15 reviewers with 66,660 lines each.
- Token estimates come from 35 measured reviewers instead of 3.
- Every reviewer gets an area and questions of its own. Reproductions are collected and run by the lead instead of every worker asking for permission.
- Codex limits are measured: 3 agents at once when nothing is set, with finished agents making room for the next round, and 20 with `agents.max_concurrent_threads_per_session=20` (codex-cli 0.179.0).

### Measured

- 15 planted defects, one real app, 9 reviews, blind scoring by two judges: the skill alone found 11 and 13, with 3 reviewers 14 and 14, with 5 reviewers 14 and 15, with 20 reviewers 15 plus the most other problems. Details and limits are in `references/mode-selection.md` §8.

### Platforms

- `tools/install.py --target agents` installs one copy into `~/.agents/skills` for Codex, Antigravity and Gemini CLI.
- Confirmed with real reviews: Claude Code, Codex and Antigravity CLI. Gemini CLI is prepared from its documentation and not run yet.

### Fixes from a review by Codex

Codex (gpt-6.2-sol) reviewed this repository with these skills and three reviewers. Each fix below was reproduced first and has a regression test. New rules apply to reviews started with this version; older reports keep their old result.

- **Completion**: a quoted line must be in scope and have a reading receipt of the same run. A settings or policy file over 4 MB counts as unread instead of covered by a checksum.
- **Masking**: a quote that is escaped or doubled inside a secret no longer ends the mask early. A secret file is recognized by name before it is opened.
- **Change reviews**: every line of a new file that Git does not track yet is required. `--exclude` also drops changed files in that folder. Line numbers stay right in files with lone CR line breaks.
- **Parallel reviews**: `wait_workers.py` keeps waiting while a fragment says `"status": "working"` or records nothing yet. A wrong check index is refused before the merge.
- **Preview and summary**: folders skipped by name that hold tracked files are listed in `left_out`. An unfinished review no longer ends with a sentence about a finished one.
- **Fewer false masks**: a storage key such as `cloudAccountToken = "cm_cloudAccountToken"` stays readable.
- **Searching**: `find_lines.py --file` takes several files and whole folders. Reviewers in several reviews had tried both.
- **Repository tools**: skipped tests no longer count as run, and a folder that cannot be removed after a good install is a note instead of an error.

## v9.4.0 — 2026-12-23 (local candidate)

Rules marked **strict** apply to reviews started with this version. Reports written by earlier versions still validate.

### Scope and headcount

- Both skills review in parallel. `hj-review` uses up to 5 reviewers, `hj-review-ultra` up to 20. Six size tiers replace the old four.
- Each skill measures the code first and moves to the other when it fits better: under 60,000 lines to `hj-review`, 60,000 or more to `hj-review-ultra`. Use `--stay` to keep the skill you called. Nothing is created before the move.
- `plan_fanout.py` returns a recommended headcount and a cheaper one. The user still chooses. `--workers` recalculates the assignment. Total headcount and concurrent agents are separate numbers.

### Completion checks (strict)

- A review is not complete until at least one flow is checked against source lines.
- `executed` verification must point to a check that ran. Verification times must fall inside the review.
- Accepted P1/P2 findings need an `anchor`, a short piece of the source on the cited line. A wrong line number is rejected and the tool prints the real one.
- Changed lines cannot be dropped from a change review. `read_diff.py` shows masked changes and deleted files.
- Files left out by type, outside links and submodules are reported and need an explanation. Common language extensions are included by default.
- The start list is sealed, so removing the run ID no longer falls back to the older rules.
- Reads sent to a file or to `/dev/null` leave no receipt.
- Behavior-defining settings cannot be replaced with an integrity check.

### Safety

- Mask more token formats, quoted passwords, connection strings and multi-line private keys. Ordinary source files are no longer sealed because of a name such as `SecretManager.swift`.
- Git runs without the target repository's filters, diff programs, hooks or fsmonitor.
- Control and direction characters in source are shown as codes.
- Remove `git diff` and `git worktree add` from the allowed commands, and stop suggesting temporary folders inside the target.

### Everyday use

- Claude Code pre-approves only the skill's own tools, its documents and `~/Documents/Code-Reviews/`. The rule patterns were measured on 2.1.357. Other commands still ask. A custom `HJ_REVIEW_OUTPUT_DIR` is not pre-approved.
- Claude Code drops a skill's pre-approval when its turn ends. The skill now asks for the headcount inside the turn and waits for reviewers with `wait_workers.py`.
- When a tool is blocked, the skill stops and names the missing approval instead of giving an unrecorded review.
- `guide.py --skill` prints the other skill's instructions during a move, because that folder cannot be read directly.
- `complete_draft.py` stamps a missing verification time. `read_source.py` warns when it creates a new receipt folder.
- Report summaries show how many behaviors were checked. Lines where masking may hide running code are listed and need an explanation.
- `README.md` holds all five languages in one file.
- Error messages in other languages now include the tool's own reason.
- Report summaries list excluded and withheld files, line numbers for findings and up to three open questions.
- Deep reviews ask for five lenses per feature and the other six once per project.
- `find_lines.py` searches the whole project in change reviews and marks results outside the scope. `guide.py --focus` accepts values.
- An accepted P1/P2 that another reviewer rejected is reported as a disagreement when merging.

## v9.3.0 — 2026-12-16 (local candidate)

- Add five language guides, localized reports and runnable examples. Select relevant platform examples with `guide.py`.
- Checkpoint the root draft after a successful fill. Recover to a new JSON file and reconcile reads with receipts.
- Allow explicit reuse of verified full-file reads in a new full review. Keep prior reads visible and separate from new evidence. Recheck affected files, critical paths and current claims.
- Keep older reports on their original layout. Both skills remain explicit invocations.

## v9.2.0 — 2026-12-15 (local candidate)

- Claude Code can supply the skill directory and effort through [skill substitutions](https://code.claude.com/docs/en/skills#available-string-substitutions). Neither skill overrides the session model or effort. The Codex installer omits the Claude-specific line.
- Shorten the shared review instructions. `find_lines.py --format compact` groups masked hits by file. Ultra's `plan_fanout.py --brief` keeps the estimates and warnings, with full file assignments available before delegation.
- Read masked source without per-line prefixes via `read_source.py --format compact`. Use numbered text for citations. Brief draft and progress views retain validation errors, warnings and unfinished counts.
- New CLI drafts select Korean or English with `init_review.py --language ko|en`. The reviewer writes in the chosen language. Existing records without `report_language` retain the original single-page layout.
- Start with a short overview, then follow links to findings and evidence. The renderer combines overlapping source ranges while retaining precise citations. It checks all three files and uses one shared revision number. Validate the set with `validate_report.py <summary> --data <draft> --root <target>`.
- Run [the local example](tools/demo.py) on [a simulated save](examples/save-cancel/save.py) to preview a report without an agent.

## v9.1.0 — 2026-12-12 (local candidate)

- `init_review.py` and `deep_review.py` connect features to normal and failure paths, source on both sides of a boundary, eleven perspectives and executed checks. Large Ultra reviews enable this automatically. Both skills accept `--deep` and repeated `--feature`.
- `validate_report.py --progress` lists remaining lines, coverage gaps and incomplete reviews. Markdown separates failed tests from review status. See [the workflow](skills/hj-review/references/deep-review.md).
- Current manifests require receipt paths and change impact where applicable. Older manifests retain the compatibility path. Blocked, failed and skipped checks cannot replace reads. Saving an excerpt to an existing output no longer produces a receipt.
- `complete_draft.py` checks nested test evidence and existing quotes and hashes. Ultra validates worker receipts at merge time, preserves table and large-file checks and requires an independent lead read for key evidence in deep fanout reviews.
- Deletion-only changes identify deleted paths and request remaining callers. Explicit path exclusions also apply to changed files. Codex prompts reference the v9 contract.

## v9.0.0 — 2026-12-02 (first version in this repository)

Every behavior change below ships with a test that **fails on v8.1 and passes on v9** (`tools/prove.py`), and all v8.1 tests still pass.

### Structure
- Public repository `hj-reviews` with both skills under `skills/`. Each skill folder remains a standalone install unit.
- `skill.json` holds the only per-skill differences (name, default mode, allowed modes). `hj-review` now **rejects** `fanout` records (v8.1 accepted them); parallel tools live in `hj-review-ultra` only.
- Repository tools: `tools/check.py` (all suites), `tools/siblings.py` (the two skills differ only where intended), `tools/sync_shared.py`, `tools/prove.py` (improvement proof), `tools/install.py` (Claude Code and Codex targets, dry run by default, backups, `--prune` for upgrades). The per-skill `sync_skills.py` is gone.
- Claude Code plugin and marketplace manifests (`.claude-plugin/`), validated with `claude plugin validate`.

### Fixes
- Reviewing a subfolder of a larger repository no longer fails when files *outside* the target change or an unrelated commit moves HEAD; the move is reported as a warning in the report. Changes inside the scope still fail validation. Manifests from v8.1 keep the old rule.
- The xcodegen hint no longer fires when the project folder is not in the manifest.
- Usage errors say what to fix (for example an invalid `--model` gets a corrected suggestion); `read_source` answers argument and runtime errors with status JSON instead of empty output.

### Scope and large files
- `--add-file`, `--add-ext`, `--exclude-path`, `--preset code`, `--dry-run` (preview the scope without writing anything).
- `.gitignore` is respected by default (secret files are still recorded); shebang scripts, `.gitignore`/`.editorconfig`/`NOTICE`-style names and `.tsv`/`.csv` are included; xcodegen-generated projects are excluded by default.
- Text data files over 4 MB become `large` manifest entries (streamed hash and line count) covered by integrity checks instead of forcing every review to `partial`; secret scanning still covers them.
- Range-level integrity for big literal tables inside code files (at least 100 lines, at most half the file, linked to a check).

### Reading tools
- `read_source --format text` (line-numbered), `--clamp`, `--max-bytes`, output bytes in receipts, reasons for withheld ranges, and the length/character class of masked values (the masked text itself is unchanged).
- `find_lines.py`: line search inside the scope, on masked text.
- `complete_draft.py`: fills ledger ranges and evidence quotes/hashes from receipts, for drafts and worker fragments; refuses ranges that were never read.
- Re-rendering writes a new revision (`-r02`) instead of failing; nothing is overwritten.

### Review lenses
- Eleven lenses: conditional branches and boundary values, input validation (including iOS/Android external input), **test gaps** per product promise (`flows[].tests`), and **change impact** (API contract, configuration, deployment — the `impact` record is required for change reviews).
- `--focus bug|security|test|change|perf|ui` deepens lenses without dropping the others.
- `--scope change --base <ref>` collects changed files automatically.

### Documentation and safety
- One source for allowed values (`ALLOWED`); the report contract's table is tested against it, and errors list the allowed values.
- Reproduction harness and output rules in the allowed-command list; checks can record `kind`, `outcome` (`env-blocked` vs `fail`), `control` and `expect`.
- Check test *sources* for side effects before running them; back up settings before launching an app.
- Output root can be changed with `HJ_REVIEW_OUTPUT_DIR`; sandboxed agents get a clear message when they cannot write there.

### hj-review-ultra
- Four tiers by code size (data files excluded) with 2–3 / 4–5 / 6–7 / 8–10 reviewers, never more than 10; `plan_fanout.py` computes tier, headcount, two-reviewer overlap for the riskiest module, rounds, a measured token range and an assignment table. Estimate first, then the user's approval.
- Merge: rejected findings and different categories are no longer conflicts; real conflicts keep the original status/priority (`status_before`, `priority_before`) and are listed in `merge_conflicts`. Fragments carry `tool_friction`; allowed values are checked at merge time; `--dry-run` previews a merge.
- A documented path for read-only external reviewers (candidate list → lead verifies the source).

### Compatibility notes
- Markdown rendered by v8.1 differs from v9 rendering (new sections). Validate an old Markdown file with the version that rendered it, or re-render it (a new `-r02` revision is written).

## v8.1 — 2026-09-07 (private)

Baseline imported into this repository. JSON record as the source of truth, masking reader, evidence and report validators, reading receipts (2026-09-09), integrity coverage for large data files over 500 lines, tool friction log (2026-09-11).
