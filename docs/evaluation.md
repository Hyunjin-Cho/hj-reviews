# Measuring what a change does

> **As of:** 2026-12-27. What was measured to choose the settings is in [method.md](../skills/hj-review/references/method.md). Date every change.

Passing tests of the tools says nothing about how well an AI reviews. A review of a real project shows whether the procedure works, but not how many bugs it missed, because nobody knows how many there are. So plant bugs in a copy of a real project and count.

## A fair test

1. **Copy a real project** outside every repository, with a fresh Git history of one commit. Never push it. Remove notes and change logs that would give a bug away.
2. **Let somebody else plant the bugs**: another person, or a session of its own that takes no further part. 15 to 30 realistic ones: a guard that is gone, a flipped boundary, a forgotten branch, a failed write reported as success, a value cached under the wrong key. Mix bugs inside one function with bugs that only show when two distant files are read together. Easy ones are found by every method and tell nothing.
3. **Write the key** as a list with `id`, `file`, `start`, `end`, `severity` and `description`, in a folder that the reviews cannot read (`chmod 000`). Open it when the last run has ended, and search the logs of all runs for its path.
4. **Give every version the same request**, model, effort and code, in a new session without personal settings. The version from before the change belongs in every test.
5. **Decide before you look**: how many runs, which numbers count, what would make you change the skill.
6. **Mix the findings of all runs** into one list, so that the judge cannot tell the versions apart:

   ~~~sh
   python3 tools/evaluate.py pool grading old-1=claude-review-0915-data.json new-1=claude-review-1010-data.json
   ~~~

7. **Judge** every finding against the code: `real`, `trivial` (true, but nobody would notice), `false` or `undecided`, the number of the planted bug it describes, and the same `issue` name for the same problem. A finding that is right but was not planted counts as real too. Use two judges who do not see each other, and count only what both call real.
8. **Count**, and look at every planted bug that was missed:

   ~~~sh
   python3 tools/evaluate.py count grading judged.json --bugs key.json
   ~~~

One run decides nothing: two runs of the same version often differ by one or two bugs. Report every run, also the bad ones, with the cost next to it. Twice as many findings for five times the money may be worth it, but the reader has to know.

## Does the risk order work here?

The first look puts code first that small commits changed often. Whether this holds for a repository can be checked on its own past, without any AI:

~~~sh
python3 tools/risk_check.py ../some-repository --at 2025-12-20
~~~

It ranks the files with what was known on that day and shows how many of the places that later bug fixes touched lie in the first 5 to 50% of the lines.

## What went wrong in our own tests

- Judging list by list gives the version away: more reviewers write longer lists. Hence the pool.
- One run also read the tests and found bugs there. Fix the scope in the request, and compare only what lies inside it.
- Small projects are too easy. On 9,600 lines with 15 bugs, 8 of 9 runs of the older version found 13 or more, so there was hardly room left to be better.
- Planted bugs can hit the ceiling on a large project, too. Then only the other real problems can show a difference. Judge those as well.
- Wrong findings were almost only minor ones. Look at the priorities before you call a version imprecise.
- Runs that were interrupted and continued cost more, because the conversation is loaded again. Say so, or leave them out of the cost.
