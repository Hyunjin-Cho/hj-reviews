# How the numbers were found, and what the tools can prove

> **As of:** 2026-12-29 · The measurements below were made to choose the settings of the skill: how much code one reviewer gets, who gets which files, and what is read first. They describe v10.0. The checks and planning allowances added later were not measured this way.

## What the tools check, and what they cannot know

| The tools check | They cannot know |
|---|---|
| Every line in scope was printed for a reviewer. The receipt holds the checksum of the file, and only the tool writes it | whether the reviewer understood the line |
| Every recorded suspicion ends in a finding, an open question or a dismissal supported by lines printed for that reviewer | what the reviewer noticed and did not write down. So a review without a single note or finding is not called complete but "needs a second look" (since v10.7) |
| Every part of a finding says something. `TODO`, a single letter and other placeholders are refused (since v10.7) | whether the sentence is true |
| Each answer cites a span printed for its reviewer. The tool rejects common placeholders, repeated answers and obvious comment-only spans | whether the questions or conclusions are right |
| High-risk owners record success, failure, recovery, the boundary and test gaps. `--deep` extends this to all mapped owners | what an incomplete map missed |
| Requested test results match the run records and the reviewed snapshot | whether a test covered the reported bug, or its own output was truthful |
| Every quoted line is in the file, and no file changed since the start | whether the conclusion is right |
| Every finding got a verdict from the lead, after the tool had shown its source again. Since v10.7 also without agents: there the lead looks for the line that proves its own finding wrong. A critical or major one can only be dropped with a line of the project | whether the verdict is right. How much judging the own findings helps has not been measured |
| The pages of the report say what the record says | an AI that forges receipts and records on purpose |
| Passwords, keys, ID and card numbers of a known form are masked, and so are random strings of 20 to 100 characters | secrets of an unknown form, such as a password made of words without a telling name, and values inside images or data that nobody reads |
| Lines that speak to an AI in a usual wording are named to the reviewer and in the report | a text to an AI in unusual words. The rule that project content is data covers those, and following it is up to the AI |

`complete` means that all of this holds for the agreed scope. It does not mean that every bug was found.

## Planning and execution

- `reviewer.py:Desk.show` folds unchanged spans of six or more previously printed lines for the same reader and run. Use `--expand path:start-end` to reopen them, especially after a handoff. Full pages and old revisions stay literal. Search never creates a reading receipt.
- For new reviews, `quality.py:settlement_errors` checks dismissed notes at submission and publication. Full lines seen outside the review can settle a note if their file still matches. The separate context log cannot add coverage or support a finding. The lead must personally see the cited lines before dismissing a P1 or P2. Older reports keep their original validation rules.
- `other_side.py:show` selects the same callers and definitions before shortening output. It keeps each match once per response and references repeated context by line number. A unique filename can stand for its full path after the first mention in that response. Only full lines actually printed can earn new receipts.

- `lead.py look` offers a scout from 5,000 actual lines in the current part. Short files still count as 50 lines when estimating work. With approval, `--scout` prepares one scout. The target for distinct lines opened with `--show` is 20% up to 12,000. Search output, repeat reads and concurrent calls can cost more. A previous map is reusable only for the same project and matching file hashes in scope.
- `sizing.py:estimate` adds one fixed allowance for the lead on delegated work and one reader at the scouting limit for a new map. These are planning assumptions. The upper estimate is checked at start with `--budget N` per part. There is no live token meter. A new preview is needed if the scope or roles change.
- `--lines` keeps files whole. The preview prices the actual first group of files. If the riskiest file alone exceeds an explicit limit, choose a different scope or raise the limit. The tool never silently skips that file.
- `lead.py:restore_series` carries forward scope, budget, focus, deep and test settings from the latest intact report. Explicit values such as a new line limit take precedence. A partial part remains in scope. Old reports without saved settings require the original options again. Approvals and commands never carry over.
- Without a map, `--deep` needs at least one trace per owner. In solo mode pass repeated `--feature NAME` to `start` for every required feature in this part. The tool cannot discover omitted names by itself. A local boundary needs an explanation. A review with limitations alone stays partial. See `quality.py:trace_errors` and `quality.py:answer_errors`.
- With `--tests` the lead can use `run_tests.py DRAFT --root TRUSTED_PROJECT --timeout 300 -- EXECUTABLE ARG ...` after authorization. This tool is outside the preapproved commands. Tests can run arbitrary project code with local permissions. Arguments appear in the report. Avoid sensitive data. The tool checks the reviewed files before and after, keeps raw logs out of reports and recognizes common unittest, pytest, XCTest, Swift Testing and TAP summaries. Unrecognized output, zero confirmed tests, failures or missing results leave the review partial. `--read-all` only changes the reading scope.

## How much code can one reviewer take?

An agent that did not know this skill hid 30 bugs in a copy of a real iOS camera app (81,650 lines): 2 critical, 23 major, 5 minor. Then one session at a time got a list of files to review. The same 12 bugs, 1 critical and 11 major, were in every list, and longer lists held more of the others. Each list was read by two sessions with these tools. All sessions ran Claude Sonnet 5.6 at effort `xhigh`.

| Lines for one reviewer | Planted bugs found | Of the same 12 | Other findings per 1,000 lines | New tokens per 1,000 lines |
|---|---|---|---|---|
| 5,000 | 92% (22 of 24) | 11, 11 | 2.5–4.0 | 73,000 |
| 15,000 | 85% (29 of 34) | 11, 10 | 1.6–2.1 | 60,000 |
| 30,000 | 77% (34 of 44) | 8, 11 | 0.5–1.0 | 48,000 |
| 50,000 | 81% (42 of 52) | 9, 8 | 0.5–0.6 | 46,000 |

- **More code costs bugs slowly, not suddenly.** The same 12 bugs were found 11.0, 10.5, 9.5 and 8.5 times on average: with ten times the code, a quarter fewer.
- **Small shares find more small problems.** The number of findings per reviewer hardly depended on the amount of code, 24 to 55. So a smaller share means more per line, and most of what is added is minor.
- **A second reader of the same code added no planted bug.** In all four pairs, both together found exactly as many as the better one alone. That is why a larger headcount first makes the shares smaller. Both readers of a pair had the same position and the same questions, so this says nothing about a reader who comes from another angle (see "Positions" below).

From this: 50,000 lines are the most one reviewer gets, and 5,000 the least before somebody reads code twice. The recommended share is 10,000 lines. One finding cost 14,000 new tokens with 5,000 lines to read, 21,000 with 15,000 and 37,000 with 30,000, so smaller shares also pay off.

## Positions

Since v10.1 a scout draws a map of the features first, and every reviewer gets a position from it: an owner of whole features, or a path that crosses several.

- **Why no roles.** Telling a model that it is an expert did not make its answers better in tests with [162 roles and 2,410 questions](https://arxiv.org/abs/2311.10054) and with [graduate-level questions](https://arxiv.org/abs/2512.05858). Four reviewers with the roles correctness, security, performance and style did [not measurably better than one reviewer without a role](https://arxiv.org/abs/2511.16708), and three runs of the same reviewer beat them for less money. We read the summaries of these papers.
- **What the reviewers get instead**: other files, questions that fit only those files, and the duty to answer each one with a line of code. A [benchmark with 1,800 real bugs](https://arxiv.org/abs/2610.13668) advises something similar: steer reviewers by what matters in the project and give them knowledge about it.
- **Where the numbers come from.** The shares still follow the table above. That lines of a risky feature count 1.5 times and those with a low risk 0.4 times, and that about one reviewer in four gets a path instead of features, are guesses.

## Who gets which files

Many bugs only show when two files are read together. So files that belong together go to the same reviewer. With a map, the files of a feature are joined first. For everything else, and without a map, the signs are: one uses names that the other defines, small commits of the last year changed both, a word in both file names, the same folder. We checked this without any AI on the 9 public projects described below: take the pairs of files that one bug fix of the following year changed, and count how many of them would have had the same reviewer.

| Lines for one reviewer | Folder order, cut into equal pieces | Split of v9.5 | Split by connections (used) |
|---|---|---|---|
| 15,000 | 38% | 41% | **49%** |
| 10,000 | 35% | 34% | **44%** |

### Were the findings true?

Another AI (Claude Opus 5.6) judged 48 findings drawn at random from these sessions.

| | True | True, but too small to matter | Wrong | Open |
|---|---|---|---|---|
| Critical and major | 16 | 0 | 0 | 0 |
| Minor | 16 | 10 | 5 | 1 |

Everything that was wrong was minor. That is why the lead now checks the minor findings as well, which was not part of this test.

## Which code comes first

A review that covers only part of the code, and the second reading, begin with the riskiest files. We tested several orders on 9 public projects (C, Go, Kotlin, Python, Rust, Swift and TypeScript, 1.5 million lines of code): rank the files with what was known on 2025-12-20, then look which places bug fixes touched in the year after.

| Order | Fixed places inside the first 20% of the lines |
|---|---|
| Chance | 20% |
| Words such as payment, password, unsafe | 19% |
| Files that many others use | 22% |
| Many commits in the last year | 31% |
| **Small commits in the last year, for the length of the file (used)** | **34%** |

- The order of the skill caught 14, 21, 34, 47 and 66% of the fixed places inside the first 5, 10, 20, 30 and 50% of the lines.
- It is better than chance, not a promise: two thirds of the later fixes lay outside the first 20%.
- Without a Git history the order is no better than chance (21%). `look` says so, and the user should name what matters.
- Words that show money, sign-in, stored data or unsafe memory do not tell where bugs are, only how bad one would be. They add up to half to the score.

`tools/risk_check.py` repeats this test on any repository with a history.

## The first look

| Project | Time | Memory |
|---|---|---|
| 1,145,297 lines in 6,000 files | 3 seconds | 53 MB |
| 10,000,319 lines in 52,083 files | 19 to 26 seconds | 227 MB |

Measured on an Apple M1 Max with made-up projects of that size.

## Tried and taken out again

An idea stays only when a test shows that it finds more. These did not:

| Idea | What the test showed (17 to 30 planted bugs) |
|---|---|
| After the last page, a list that lays every rare name of the share side by side with its other places | 3 of 20 missed bugs came back, for about half as many tokens read again |
| While reading, reviewers ask about names, and the next page brings the lines where those stand | 14 and 13 of 17 found with one line for each place, 11 and 13 with the code around it, 15 and 13 without |
| The lead looks through the suspicions that reviewers dropped | none of 40 drawn at random from 255 was a real problem |

In four cases both places of a missed bug stood on one screen, and nobody noticed that they did not fit. Showing more code was not what was missing.

## What other studies found

- Reading a repository in groups of files found several times more real bugs than letting an agent choose what to read: 5.3 and 5.8% of the known bugs instead of 0.6 and 0.9%. Five runs together found 26.7%, one run 15.9% on average ([PROBE](https://arxiv.org/html/2610.35987)). So the tools hand out all code in pages.
- Of 1,232 suspicions that reviewers had thrown away themselves, 680 were real. Adding callers to every prompt made three of four models find less ([comparison of harnesses](https://arxiv.org/html/2610.28802)). So a suspicion is dropped only with a line that settles it, and the other side of the code is shown only for places in question.
- A step that tries to refute findings removed half of them, and 76% of the rest could be reproduced ([OpenAnt](https://arxiv.org/html/2606.19149)). So the lead doubts every finding before it goes into the report.

## Limits

- One app in Swift and one model for the size test. Other languages and models can give other numbers.
- One or two runs per row. A difference of one or two bugs means nothing.
- Planted bugs are not bugs that grew by themselves.
- Nothing was built or run. "True" means that another AI confirmed it in the source.
- Some sessions were interrupted and continued in the same conversation. Their times and costs are the sums of all parts.
- "New tokens" counts input that was read for the first time. It leaves out what the AI wrote, and what it took to load a conversation again after an interruption. The costs contain both.
- The report never says how many bugs were missed. Nobody can know that for real code.
