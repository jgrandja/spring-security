---
name: ghsa-remediate
description: >-
  Remediate a Spring Advisory issue already confirmed VALID_CVE by
  /ghsa-validate: write the source fix, prove it with a dedicated mitigation
  test, independently re-verify (original PoC now blocked, mitigation test
  passes, no regressions). Commits the fix, test, and remediation report to
  the same long-lived `ghsa-<issue-no>` branch /ghsa-validate created. Use when asked to "fix this advisory", "remediate
  this GHSA", or given a security-advisory-issues URL that already has a
  VALID_CVE verdict on its ghsa-<issue-no> branch.
argument-hint: "<security-advisory-issue-url> [--source-dir <path>]"
allowed-tools:
  - Read
  - Write
  - Glob
  - Grep
  - Edit
  - Agent
  - Bash(gh issue view:*)
  - Bash(gh api:*)
  - Bash(git:*)
  - Bash(mvn:*)
  - Bash(./mvnw:*)
  - Bash(gradle:*)
  - Bash(./gradlew:*)
  - Bash(find:*)
  - Bash(ls:*)
  - Bash(cat:*)
---

# ghsa-remediate

**Invocation:**
`/ghsa-remediate <security-advisory-issue-url> [--source-dir <path>]`

---

## Inputs

Parse `$ARGUMENTS`:

- `<security-advisory-issue-url>` (positional, required): the same issue in
  https://github.com/spring-projects/security-advisory-issues/issues that was
  already passed to `/ghsa-validate`.
- `--source-dir <path>` (optional): local checkout of the source repo.
  Defaults to the current working directory if omitted. Must already have a
  `ghsa-<issue-no>` branch produced by a prior `/ghsa-validate` run — this
  skill does not validate from scratch.

If the resolved `--source-dir` isn't a git checkout, or the positional issue
URL is missing, stop and ask rather than guessing.

---

## Prerequisites / safety preamble

State these before doing anything else:

1. `gh` must be authenticated with access to
   `spring-projects/security-advisory-issues` and
   `spring-projects/security-advisories`, same as `/ghsa-validate`.
2. **This skill writes production source code.** Before touching anything,
   `git -C <source-dir> status` and stop if it has uncommitted changes — a
   fix's own edits must not get conflated with the user's in-progress work.
3. **This skill requires a prior `/ghsa-validate` run with outcome
   `VALID_CVE` already committed on `ghsa-<issue-no>`.** It trusts that
   report rather than re-deriving the verdict — see Step 1. If the branch or
   the `VALID_CVE` outcome isn't there, stop and tell the user to run
   `/ghsa-validate <issue-url>` first.
4. **The fix, mitigation test, and remediation report are committed to the
   same `ghsa-<issue-no>` branch** `/ghsa-validate` created — never a new branch,
   never rebased/force-pushed. Re-running remediation on the same advisory
   after a prior attempt is expected (e.g. after fixing a verification
   failure), not an error.
5. No network access from inside the mitigation test. Same constraint as the
   validation PoC.
6. This skill never pushes `ghsa-<issue-no>` to a remote, and never posts
   anything to GitHub. Both are visible/hard-to-reverse actions left to the
   user.
7. If any git step fails unexpectedly, stop and surface the exact `git
   status`/`git diff` output rather than attempting further recovery — never
   force through a git conflict.
8. **Step 3's verification sub-agent run is bounded by a hard 10-minute
   (600s) wall-clock timeout** (module test suites run longer than a single
   PoC). A run that can't complete in that window fails fast as an explicit
   stop condition, surfaced as `RESULT: ERROR` rather than forced into a
   pass/fail verdict from a run that never finished.
9. **A fix that doesn't clear Step 3 verification is never committed.** No
   partial commits, no "fix without proof" — if the original PoC still
   passes against the patched code, or the mitigation test fails, or the
   module suite regresses, the skill stops and reports the failure instead
   of proceeding to Step 4.

---

## Step 1 — Resolve and require prior validation

1. Resolve `<security-advisory-issue-url>` -> issue number, same as
   `/ghsa-validate` Step 1 item 1:
   `gh issue view <n> --repo spring-projects/security-advisory-issues --json title,body,url,number`.
   Extract the linked `<security-advisory-url>` / `<ghsa-id>` from the issue
   body, same as `/ghsa-validate` Step 1 item 2.
2. Record the checkout's current ref before doing anything else — a branch
   name (`git -C <source-dir> rev-parse --abbrev-ref HEAD`) or, if detached,
   the commit sha (`git -C <source-dir> rev-parse HEAD`). This is
   `$ORIGINAL_REF`; Step 4 returns the checkout here at the end.
3. `git -C <source-dir> show-ref --verify --quiet refs/heads/ghsa-<issue-no>`
   — if this fails (branch doesn't exist), **stop**:
   `ERROR: no ghsa-<issue-no> branch found — run /ghsa-validate <issue-url> first.`
4. `git -C <source-dir> checkout ghsa-<issue-no>`. Read
   `reports/GHSA-VALIDATION-<ghsa-id>.md`. If the file is missing, **stop**
   with the same error as item 3. If present, require
   `Outcome: VALID_CVE` — any other outcome (`NOT_A_CVE`, or the file
   reporting a different `ghsa-id` than expected), **stop** and report why
   remediation doesn't apply, quoting the recorded `Outcome`/`Disposition`
   line, e.g.:
   `Last recorded outcome for <ghsa-id> is NOT_A_CVE (not-reproducible) — nothing to remediate.`
5. From that report, extract and hold for later steps: entry point, trust
   boundary, mechanism, impact, every precondition, and the **PoC test file
   path** (the "PoC" section in the `/ghsa-validate` report shape).
   These are consumed directly — Step 2 does not re-derive them from
   scratch.
6. Resolve project and build details for later steps:
   - `<project>`: the Spring project name from the advisory issue, else the
     repository name of `--source-dir`.
   - Build tool: Gradle if `gradlew`/`build.gradle*` exists, Maven if
     `mvnw`/`pom.xml` exists.
   - Affected module: derived from the PoC test file path recorded in the
     validation report. Confirm its build-tool project name using the
     project's own docs (`AGENTS.md`/`CLAUDE.md`) and build files (e.g.
     `./gradlew projects`, or the module's `pom.xml` artifactId).
   - `<module-test-command>`: the command running that module's full test
     suite, e.g. `./gradlew :<gradle-project>:test` or
     `./mvnw -pl <module> test`.

---

## Step 2 — Design and implement the fix

1. Using the Step 1 extracted facts plus direct reading of the affected
   class(es), design the **minimal** fix for the reported weakness — no
   refactor, no unrelated cleanup, no speculative hardening beyond what the
   advisory actually reported. This is a bug fix, not an opportunity to
   redesign the surrounding code.
2. Check whether an equivalent reactive or servlet counterpart of the fixed
   component exists (if the project's `AGENTS.md` documents a
   servlet/reactive or similar parallel-implementation pattern) and fix
   both if a parallel implementation shares the same weakness.
3. Apply the fix directly in `--source-dir`, still on `ghsa-<issue-no>`.
4. Write a **mitigation test**, distinct from the validation PoC. Unlike the
   PoC (which the validation skill deliberately isolates into its own
   scratch class), the mitigation test belongs in the **existing test
   class** for the fixed production class if one exists — add a test method
   there, following that class's own conventions (naming, fixture/setup
   style, assertion library, `given`/`when`/`then` structure, etc.) so it
   reads as a normal addition to the suite, not a bolt-on. Only fall back to
   a new test class if no existing test class covers the fixed production
   class. Name the method exactly as the existing tests in that class are
   named (same style, tense, and structure) describing the behavior being
   verified. **Never include the GHSA ID, advisory number, or CVE ID in the
   test class name, method name, or a comment** — the test must be
   indistinguishable in style from its neighbors. The test asserts the *fixed*
   behavior directly (attack blocked / input rejected / access denied)
   rather than merely re-running the old PoC and checking it now fails.
5. Bump the copyright header's end year on every file touched, per this
   repo's contribution conventions, if not already current.

---

## Step 3 — Independent verification (dedicated sub-agent)

Spawn exactly one verification sub-agent and wait for it (foreground —
remediation is not reported done until this returns). Give it, verbatim:
the original PoC test's file path and invocation command (from Step 1 item
5), the mitigation test's class + method name (from Step 2 item 4 — an
existing test class in most cases, not a new file), the affected module
(and its build-tool project name) plus the resolved `<module-test-command>`
(from Step 1 item 6), and these instructions:

1. Re-run the **original validation PoC** against the now-patched code —
   expected: it now fails/is blocked (the exploit no longer works). If it
   still passes, the fix is incomplete: report `FAIL` on this check and stop
   — do not run the remaining checks.
2. Run the **mitigation test method** specifically (e.g.
   `--tests "*ClassName.methodName*"`) — expected: passes. Report `FAIL` if
   not.
3. Run the affected module's full existing test suite —
   `<module-test-command>` (if the module/project name is in doubt, confirm
   it against the project's own docs and build files before running) —
   expected: no regressions. Invoke via the Bash tool with a `timeout` of 600000
   (milliseconds) rather than a shell-level `timeout` command.
4. Report back, per check: pass/fail and the raw command output. Do not
   editorialize past this — a verdict roll-up happens in the parent skill,
   not the sub-agent.

Back in the parent flow: if any of the three checks failed, **stop** —
surface the sub-agent's exact findings, do not proceed to Step 4, and do
not commit anything. Revise the fix (back to Step 2) or report the error to
the user, per the Prerequisites' "never commit a fix without proof" rule.

---

## Step 4 — Persist: fix, test, remediation report — one commit

Already sitting on `ghsa-<issue-no>` since Step 1 item 4 — no stash/pop
mechanics needed (unlike `/ghsa-validate`, which starts from
`$ORIGINAL_REF`).

1. Write `reports/GHSA-REMEDIATION-<ghsa-id>.md`: fix summary (files changed, one
   paragraph on the fix's mechanism), and the Step 3 sub-agent's
   verification results (all three checks, pass/fail, with output) — so
   "proving the fix mitigates further attacks" is a committed artifact, not
   a claim. Structure:

   ```markdown
   # GHSA-REMEDIATION-<ghsa-id>

   - Issue: <issue_url>
   - Advisory: <advisory_url>
   - Source: <source_dir> @ <commit>

   ## Fix summary
   - Files changed: ...
   - Mechanism: ...

   ## Verification (independent sub-agent)
   - Original PoC re-run: pass|fail — <expected: fail/blocked>
   - Mitigation test: pass|fail — <expected: pass>
   - Module suite (`<module-test-command>`): pass|fail — <expected: pass, no regressions>
   - Output: ...
   ```

2. Confirm `git -C <source-dir> status --porcelain` shows exactly the
   expected paths — fixed source file(s) (modified), the test file
   containing the mitigation test method (modified if it's an existing
   class per Step 2 item 4, new only in the fallback case), and the new
   report file (`reports/GHSA-REMEDIATION-<ghsa-id>.md`) — and nothing else. Anything else
   present is unexpected — stop.
3. `git -C <source-dir> add <fixed-files> <mitigation-test-file> reports/`.
4. Commit with a subject matching `/ghsa-validate`'s own commit message
   style on this branch — `ghsa-remediate: <ghsa-id>` — so `git log` on
   `ghsa-<issue-no>` reads as a matched pair of validate/remediate entries:
   `git -C <source-dir> commit -m "ghsa-remediate: <ghsa-id>"`.
   Add a trailer carrying the exact model ID of the model running this skill
   (taken from this session's environment, never guessed), as a second `-m`:
   `-m "Co-Authored-By: <model name> (<model-id>) <noreply@anthropic.com>"`,
   e.g. `Co-Authored-By: Claude Sonnet 5.5 (claude-sonnet-5-5) <noreply@anthropic.com>`.
   This replaces any name-only attribution line the harness suggests.
5. Return the checkout to where the user had it:
   `git -C <source-dir> checkout $ORIGINAL_REF`. Confirm
   `git -C <source-dir> status --porcelain` is empty again.

Never push `ghsa-<issue-no>` and never post anything to GitHub — both are
visible-to-others, hard-to-reverse actions the user takes manually.

---

## Hand back to the user

Print:

1. Confirmation the fix, mitigation test, and remediation report are committed,
   with the commit sha on `ghsa-<issue-no>`.
2. The Step 3 verification results inline (three pass/fail lines) — proof,
   not just a pointer to the file.
3. Confirmation `$ORIGINAL_REF` is checked out again with a clean tree.
