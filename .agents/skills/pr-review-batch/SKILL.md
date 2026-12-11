---
name: pr-review-batch
description: >-
  Review the open PR backlog in incremental batches. A pre-defined filter (chosen
  by id from filters.md) is run against the latest /pr-backlog-report output; the
  result is the batch, capped by --limit so work proceeds N PRs at a time. Each
  PR is run, one after another, through the standalone /pr-review skill; its
  to-do checkbox is ticked in the backlog queue file; and a batch summary is
  committed to the local report branch. Never changes anything on GitHub and
  never pushes. Use when asked to "review a batch of PRs", "run the ready-small
  filter", "review the next 5 PRs", or given a filter id.
argument-hint: "<filter-id> [--limit N, default 5] [--repo <name, default spring-security>] [--reports-dir <dir>] [--source-dir <path>] [--dry-run] [--redo]"
allowed-tools:
  - Read
  - Write
  - Edit
  - Skill
  - AskUserQuestion
  - Bash(python3 .agents/skills/pr-review-batch/select_batch.py:*)
  - Bash(git:*)
  - Bash(date:*)
  - Bash(ls:*)
  - Bash(sed:*)
  - Bash(grep:*)
---

# pr-review-batch

**Invocation:**
`/pr-review-batch <filter-id> [--limit N] [--repo <name>] [--reports-dir <dir>] [--source-dir <path>] [--dry-run] [--redo]`

With no filter id, list the filters and ask which to run. A **filter**
(pre-defined in `filters.md`, selected by id) is run against the backlog; its
result, capped by `--limit`, is the **batch**.

Files (`.claude/skills` is a symlink to `.agents/skills`):
- `filters.md`: the editable filter catalog.
- `select_batch.py`: deterministic filter runner (Python 3 stdlib; reads the
  reports, never calls GitHub or git; its only write is `--tick`).
- `/pr-review`: the standalone per-PR reviewer. This skill only gives it a PR
  URL and reads back the report header.

## Inputs

- `<filter-id>`: an id in `filters.md`. Unknown id → list the valid ids and
  stop; never guess a near match.
- `--limit N` (default **5**): max PRs reviewed in this run. The filter result
  is the full match set; a run takes the first N, in filter order, that are not
  yet reviewed (no `reviews/*/PR-<n>.md` with a verdict other than `ERROR` on
  the report branch, not ticked `- [x]`), so repeating the command works through
  the set N at a time and retries `ERROR` PRs.
- `--repo <name>` (default `spring-security`, the repo name only) and
  `--reports-dir <dir>` (default `~/pr-backlog-reports`): where
  `/pr-backlog-report` wrote `<reports-dir>/<repo>/latest/`. Pass the same
  value to every `select_batch.py` and `/pr-review` call of the run.
- `--source-dir <path>` (default cwd): local checkout handed to `/pr-review`.
- `--dry-run`: show the batch and stop; nothing is reviewed, ticked or
  committed.
- `--redo`: also select already reviewed/ticked PRs (`--include-reviewed` on
  the script) and pass `--redo` to `/pr-review`.

## Safety (hard rules)

1. **Never update GitHub, never push.** This skill runs no `gh`; `/pr-review`
   is read-only toward GitHub.
2. Reviews run real builds and tests, so **always show the batch and get the
   user's confirmation before starting**, even for small limits. A `--limit`
   in the invocation does not confirm *which* PRs.
3. Strictly **sequential**: one `/pr-review` at a time (they build with Gradle
   and write to one branch).
4. Never edit a verdict or report that `/pr-review` produced.
5. If a git step on the report worktree fails unexpectedly, stop and show the
   exact output; do not force through.

## Step 1 — Select the batch

1. No filter id: `python3 .agents/skills/pr-review-batch/select_batch.py --list`,
   show ids with descriptions, ask which to run.
2. `python3 .agents/skills/pr-review-batch/select_batch.py <filter-id> --reports-dir <dir> --repo <repo> --limit N [--include-reviewed] [--json]`
   It states matched, already reviewed/ticked, selected and remaining. Exit 2 =
   nothing matched, 1 = bad input. Empty batch: say whether everything is
   already reviewed (suggest `--redo`) or nothing matches, and stop.
3. Show the filter id and criteria, `selected N of M matched`, `K remaining after
   this batch`, and a table of PR, title, author, size, type, module, flags (for
   `authors_over_cap` also `author k/total` and `OVER CAP`; the script adds
   `retry: prior ERROR report (needs --redo)` to the flags of such PRs). Ask to proceed /
   change limit / cancel with `AskUserQuestion`. `--dry-run` stops here.

## Step 2 — Review each PR, one at a time

For each selected PR in order, using its `url` field from the script:

1. Invoke the Skill tool: `pr-review` with args
   `<url> --source-dir <source-dir> --reports-dir <dir> [--redo]`; wait for it
   to finish. Pass `--redo` when the batch itself was run with `--redo`, **or**
   when the PR's script entry has `"prior_error": true` (an earlier `ERROR`
   report exists; `/pr-review` stops on any existing report unless `--redo`
   replaces it, and an `ERROR` report holds no verdict worth keeping).
2. Read `Verdict:`, `Disposition:`, `Reason:` from the first lines of the
   report file named in `/pr-review`'s hand-back (do not recompute the date; a
   long batch can cross midnight) and take the commit sha from the same
   hand-back. If the file is missing or `/pr-review` stopped early, record the
   PR as `ERROR`/`infra` with the reported cause (for example a PR that is no
   longer open). **One failing PR never aborts
   the batch.**
3. Keep a running list: PR number, title, author, verdict, disposition, reason,
   report path, commit sha, queue/size/module/type from the script output.
4. Print a one-line update (`3/5 #19512 NEEDS_CHANGES (missing-tests)`).

If the user interrupts, still do Steps 3 and 4 for the PRs that completed.

## Step 3 — Tick the to-do checkboxes

Tick every processed PR **except those with verdict `ERROR`** (no verdict was
reached, so they must stay unticked and selectable; `select_batch.py` also
ignores `ERROR` reports when deciding what is already reviewed, so the next run
of the filter retries them without `--redo`):
`python3 .agents/skills/pr-review-batch/select_batch.py --reports-dir <dir> --repo <repo> --tick <n1> <n2> ...`

This flips `- [ ] [#n](` to `- [x] [#n](` in the queue files under
`<reports-dir>/<repo>/latest/` (a symlink into the dated folder on the report
branch) and prints the file for each. A PR found in no queue file goes to
stderr (exit 1): note it in the summary, it is not fatal. Ticks carry over when
`/pr-backlog-report` regenerates, and later runs of any filter skip them.

## Step 4 — Summary report and commit

1. Write `reviews/<YYYY-MM-DD>/BATCH-<filter-id>-<YYYYMMDD-HHMMSS>.md` in the
   report worktree (`date +%F`, `date +%Y%m%d-%H%M%S`), one per run, covering
   only that run's PRs:

   ```markdown
   # BATCH <filter-id> — <YYYY-MM-DD HH:MM>

   - Repo: <owner>/<repo>
   - Filter: <filter-id> — <description>
   - Criteria: <the filter's key: value lines>
   - Limit: N
   - Backlog report: <report date>
   - Matched: M · already reviewed/ticked: A · reviewed in this run: R · remaining: K
   - Reviewed by: <model name> (<model-id>)

   ## Verdicts
   One line per verdict with its count (MERGE_CANDIDATE, NEEDS_CHANGES, CLOSE,
   ROUTE_TO_ADVISORY, ERROR).

   ## PRs
   | PR | Title | Author | Verdict | Disposition | Reason | Report |
   |---|---|---|---|---|---|---|
   (one row per PR in review order; Report = relative link to PR-<n>.md)

   ## Key asks
   Per PR that is not a clean merge: its one-line reason and the main asks,
   grouped under Needs changes / Close / Advisory routing / Errors.

   ## Per-author view (authors_over_cap filters only)
   Per author: open PR total, which of this run's PRs were within the cap or
   OVER CAP, and their verdicts, so over-cap close candidates stand out. Report,
   do not act.

   ## Cross-PR observations
   Overlaps/duplicates inside the batch or with the remaining backlog (the
   queue files' "overlaps" flags hint at them), common themes (the same author
   missing tests), anything to decide across PRs.

   ## Next
   Remaining for this filter: K. Re-run `/pr-review-batch <filter-id>` for the
   next N.
   ```

   Summarize what `/pr-review` reported; do not re-review or soften it.

   **Every PR reference in the summary, including PRs outside the batch, must
   be a direct link** `[#19512](https://github.com/<owner>/<repo>/pull/19512)`
   (URL from the script's `url`; issue numbers use `/issues/<n>`), never a bare
   `#19512` or `PR 19512`. Before committing, strip links from a copy and look
   for leftovers:
   `sed -E 's/\[[^]]*\]\([^)]*\)//g' <file> | grep -nE '#[0-9]{3,}'`. Every hit
   is an unlinked reference to fix.

2. `git -C <reports-dir>/<repo> status --porcelain` should show only the new
   BATCH file and the queue files this run ticked. A queue file the user had
   already modified is committed with this run's ticks; mention it. Anything
   else: stop and surface it.
3. Stage only those paths (never `git add -A`):
   `git -C <wt> add reviews/<date>/BATCH-<...>.md <date-folder>/<queue-file>.md ...`
4. Commit, signed off (DCO):
   `git -C <wt> commit -s -m "pr-review-batch: <filter-id> — <R> PRs reviewed (<K> remaining)" -m "Co-Authored-By: <model name> (<model-id>) <noreply@anthropic.com>"`
   with the exact model ID of the running model, never guessed.
5. Never push.

## Hand back to the user

1. The BATCH report path and its commit sha (each per-PR commit already exists
   from `/pr-review`).
2. Counts per verdict and the one-line result per PR.
3. PRs ticked, `ERROR` PRs left unticked (the next run retries them), and any
   not found in a queue file.
4. `Remaining for this filter: K` and the exact command to continue.
5. Any `ERROR` PRs and their cause.

Offer follow-ups, not actions: do not close, merge, comment on or label
anything, and do not push.
