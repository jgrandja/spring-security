---
name: ghsa-validate
description: >-
  Analyze a Spring Advisory issue and determine whether the reported
  vulnerability is valid (CVE-worthy) or not, against a specific local source
  checkout — and prove the verdict with an executed PoC/test rather than prose
  reasoning alone. For a VALID_CVE verdict, also drafts external-facing CVE
  report content (title, high-level description, CWEs, CVSS 3.1 base vector +
  rationale). Writes a validation report (and CVE report draft) and commits
  them together with the PoC to a long-lived `ghsa-<issue-no>` branch. Use when asked to "validate
  this advisory", "check if this GHSA is a real CVE", or given a
  security-advisory-issues URL plus a source checkout.
argument-hint: "<security-advisory-issue-url> [--source-dir <path>]"
allowed-tools:
  - Read
  - Write
  - Glob
  - Grep
  - Edit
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
  - WebFetch
  - WebSearch
---

# ghsa-validate

**Invocation:**
`/ghsa-validate <security-advisory-issue-url> [--source-dir <path>]`

---

## Inputs

Parse `$ARGUMENTS`:

- `<security-advisory-issue-url>` (positional, required): an issue in
  https://github.com/spring-projects/security-advisory-issues/issues.
  **This issue is a synced mirror** of a draft advisory in
  https://github.com/spring-projects/security-advisories/security/advisories
  — the `<security-advisory-url>`, linked from the issue body. Both must be
  fetched: the issue for the triage-facing summary/discussion, the advisory
  for the authoritative CWE/CVSS/affected-version/patch data GitHub tracks on
  the advisory object itself.
- `--source-dir <path>` (optional): local checkout of the source repo the
  advisory concerns. Defaults to the current working directory if omitted.
  Must be a git checkout with a working Maven (`pom.xml`) or Gradle
  (`build.gradle[.kts]`) build, since Step 4 actually runs a test against it.
  Git commit authorship (`user.name`/`user.email`) must already be configured
  for this checkout, since Step 7 commits to it.

If the resolved `--source-dir` (explicit or defaulted to the current working
directory) isn't a git checkout with a Maven/Gradle build, or the positional
issue URL is missing, stop and ask rather than guessing.

---

## Prerequisites / safety preamble

State these before doing anything else:

1. `gh` must be authenticated with access to
   `spring-projects/security-advisory-issues` and
   `spring-projects/security-advisories` — the latter is typically private
   pre-publication; draft advisories 404 for an unauthenticated or
   under-scoped token.
2. **This skill executes code.** Step 4 builds `--source-dir` and runs one
   test against it. Before touching anything, `git -C <source-dir> status`
   and stop if it has uncommitted changes — otherwise a PoC's own edits get
   conflated with the user's in-progress work.
3. `<issue-no>` (from `<security-advisory-issue-url>`) names the persistent
   `ghsa-<issue-no>` branch Step 7 commits the PoC and reports to;
   `<ghsa-id>` (the advisory's own identifier) names the files on it.
   Re-validating the same advisory a second time is expected, not an error
   — see Step 7.
4. No network access from inside the PoC test itself. The vulnerability must
   be demonstrable via the checkout's own build/test tooling, not by
   reaching out to external services.
5. This skill never pushes `ghsa-<issue-no>` (or anything else) to a
   remote, and never posts the verdict to GitHub. Both are visible/hard-to-
   reverse actions left to the user.
6. If any git step fails unexpectedly, stop and surface the exact `git
   status`/`git diff` output rather than attempting further recovery — never
   force through a git conflict, except the one case Step 7 item 5 handles.
7. Step 4's PoC run has a hard 3-minute wall-clock timeout, handled as its
   own `RESULT: ERROR` outcome, not folded into `NOT_A_CVE` — see Step 4.

---

## Step 1 — Fetch and parse the advisory

**No-verdict-peeking rule:** Steps 1–3 must never read, quote, or retain any
signal of the issue/advisory's *disposition* — open/closed state, close
reason, triage labels (e.g. `valid`, `invalid`, `duplicate`), or maintainer
comments discussing the verdict — so Step 3's conclusion is independent
validation, not confirmation of a verdict it already saw. Concretely:

- `gh issue view` calls must pass an explicit `--json` field list containing
  only content fields (`title,body,url,number` — add `comments` only if the
  reporter's own repro/PoC lives there, and if so read only the reporter's/
  reporter-provided comments, skipping any maintainer replies). Never request
  or read `state`, `stateReason`, `closed`, `closedAt`, or `labels`.
- `gh api .../security-advisories/<ghsa-id>` calls must similarly ignore the
  GHSA's own `state` field (`draft`/`published`/`closed`/`withdrawn`) and any
  `withdrawn_at`/`ghsa_id`-status metadata — extract only CWE, CVSS, affected
  version range, and patch/fix references.
- If disposition information appears unavoidably alongside content that must
  be read (e.g. an inline label mention inside the issue body text itself),
  do not carry it into Step 3's reasoning or the eventual report — treat it
  as noise, not evidence.

1. Resolve `<security-advisory-issue-url>` -> issue number/repo:
   `gh issue view <n> --repo spring-projects/security-advisory-issues --json title,body,url,number`
2. Extract the linked `<security-advisory-url>` from the issue body and fetch
   it: `gh api repos/spring-projects/security-advisories/security-advisories/<ghsa-id>`.
   `gh` has no `advisory` subcommand, so this raw `gh api` call is the only
   path; it works directly against a live `draft`-state advisory given the
   token's `repo` scope plus admin/triage access on
   `spring-projects/security-advisories`. Extract CWE (`.cwes[].cwe_id`),
   CVSS (`.cvss`), affected version range, and any patch/fix reference
   already on file — discarding the response's `state`/withdrawal metadata
   per the no-verdict-peeking rule above.
3. Summarize: reported component, claimed weakness class (CWE), claimed
   severity, affected version range, reporter-supplied repro steps/PoC (if
   any), any patch commit referenced.

---

## Step 2 — Resolve source & scope

1. Record the checkout's current ref before doing anything else — a branch
   name (`git -C <source-dir> rev-parse --abbrev-ref HEAD`) or, if that
   returns `HEAD` (detached), the commit sha
   (`git -C <source-dir> rev-parse HEAD`). This is `$ORIGINAL_REF`; Step 7
   returns the checkout here at the end.
2. Confirm `--source-dir`'s checked-out version falls inside (or just
   outside) the claimed affected range. If it's checked out at a version
   already containing a referenced fix commit, note this up front — it
   shapes whether the eventual verdict is `already-fixed`.
3. Detect build tool (Maven vs Gradle) by presence of `pom.xml` /
   `build.gradle[.kts]`; this determines the Step 4 test-invocation command.

---

## Step 3 — Investigate

- Read the reported class(es) and trace the claimed data/control flow from
  entry point to sink, exactly as the advisory describes it.
- Check for existing protections (validation, auth gates, framework
  defaults) the advisory may have missed.
- Investigate related/sibling classes **only for variants of the same
  reported weakness** — e.g. if the bug is a missing check in one component,
  check sibling components for the identical omission. This is validation of
  one advisory, not a general audit; unrelated vulnerabilities noticed
  incidentally are out of scope for this skill's verdict (do not silently
  drop them from the user's awareness — mention once, briefly, at the very
  end, but they do not affect this advisory's verdict).
- If a patch/fix commit was referenced in Step 1, diff it against
  `--source-dir` to see whether it's present, partially applied, or absent.
- **If the advisory concerns behavior defined by an external standard**
  (an IETF RFC, an OASIS/W3C spec, or any other named protocol/format
  specification the codebase implements), the spec text — not sibling
  code, not intuition about what "should" be secure — is the only source
  of truth for the verdict. Investigate in this order:
  1. Fetch and read the actual governing spec text (via `WebFetch`/
     `WebSearch`) for the exact mechanism the advisory disputes, before
     looking at any sibling class and before forming any verdict.
  2. Classify what the spec text says about that mechanism, in its own
     terms, as exactly one of:
     - a **normative requirement** (MUST/SHALL) — the reported behavior
       either violates it or doesn't;
     - **explicit deference** to implementation/deployment policy
       (MAY/SHOULD, "out of scope", "implementation-defined", "left to
       local/application policy"); or
     - **silence** — the spec simply never addresses the mechanism. This is
       common when an advisory concerns the *composition* of two specs
       (e.g. spec A defines a credential-binding mechanism, spec B defines
       an unrelated exchange/delegation mechanism that can consume
       credentials spec A produces, and neither spec's text contemplates
       the other; or a serialization format spec that says nothing about
       the access-control semantics of a protocol layered on top of it).
       Silence and explicit deference are different findings — note which
       one you actually found; see Step 5 for why both lead to the same
       verdict regardless.
  3. Only once that classification is settled, look at sibling classes —
     solely to check for **regressions or internal inconsistency**: does
     this class skip a check that the spec *does* mandate, that a sibling
     correctly performs? A sibling merely *having* a similar control is
     never itself evidence the reported class needs one; that question is
     already answered by item 2 alone. If the sibling's control is
     conditioned on something (a participant role, a capability, a
     specific precondition), find the spec's **own stated rationale** for
     that condition and test whether it applies to the advisory's
     mechanism too — "it's gated to X" is an observation, not an analysis,
     until you've checked whether X's rationale transfers. A transfer that
     holds is corroboration that the codebase already matches the spec's
     distinction; it never overrides item 2's classification.
  4. If the advisory's own text raises the spec question as ambiguous or
     unresolved rather than asserting a clear violation, treat that as a
     signal the reporter could not find a normative requirement either —
     resolve it yourself with extra scrutiny for deference/silence, not by
     defaulting to `VALID_CVE` because the behavior is surprising.

  See Step 5 for how this classification determines the verdict.

---

## Step 4 — Prove it: write and execute a PoC (on `$ORIGINAL_REF`)

1. Write a single JUnit test (or the project's existing test idiom) into a
   scratch location inside `--source-dir` — e.g. a test class under the
   closest existing test source root, named so it's obviously produced by
   this skill and unique per advisory (include the GHSA id in the
   filename/package to avoid collisions across runs, e.g.
   `GhsaValidatePocTest_<ghsa-id>`).
2. Run only that test via the detected build tool (`mvn -pl <module> test -Dtest=...`,
   or the Gradle equivalent), under a hard **3-minute (180s) wall-clock
   timeout** — invoke the build command via the Bash tool with
   `timeout: 180000` (milliseconds) rather than relying on a shell-level
   `timeout` command that may not exist on every runner. Capture pass/fail
   and output.
3. **On a timeout (Prerequisites item 7), fail fast:**
   - Delete the PoC test file written in item 1 — with no completed run
     there's no evidence to preserve, and leaving a stray untracked file
     behind would trip a later run's clean-checkout gate (Prerequisites
     item 2).
   - Confirm `git -C <source-dir> status --porcelain` is empty again (the
     deletion should be the only change, and it undoes item 1 completely).
   - Stop the skill entirely and report the error status back to the
     caller — e.g. `ERROR: PoC execution timed out after 180s: <command>` —
     instead of proceeding to Step 5–7. No report is written and nothing is
     committed for this run.
4. A **passing** test that reproduces the reported behavior is evidence for
   `VALID_CVE`. A test that cannot be made to trigger the claimed behavior
   (after genuinely trying the reporter's steps, not a strawman) is evidence
   for `NOT_A_CVE` / `not-reproducible`. This applies only to a run that
   completed within the 3-minute limit — see item 3 for timeouts.
5. Do **not** delete the test file — it's the evidence, and Step 7 commits it
   permanently to `ghsa-<issue-no>`. (This applies to a completed run, per
   item 4 — a timed-out run's test file was already deleted in item 3.)

---

## Step 5 — Verdict

If Step 3 identified the advisory as concerning standard-defined behavior,
Step 3 item 2's classification of the spec text *is* the verdict, by this
fixed mapping:

| Spec text says...                                    | Verdict                          |
|-------------------------------------------------------|-----------------------------------|
| Normative MUST/SHALL, and the behavior violates it     | `VALID_CVE`                       |
| Normative MUST/SHALL, and the behavior complies        | `NOT_A_CVE` / `intended-behavior` |
| Explicit deference to policy (MAY/SHOULD/"out of scope") | `NOT_A_CVE` / `intended-behavior` |
| Silence — spec never addresses the mechanism           | `NOT_A_CVE` / `intended-behavior` |

The verdict **must quote the specific spec section/requirement** relied on,
in the language the spec itself uses. A verdict that does not quote spec
text for a standards-based advisory is incomplete — go back to Step 3.

Two substitutes for a missing MUST/SHALL that must never appear in `Reason`
as support for `VALID_CVE`:

- **The absence of a config flag, extension point, or hook** that would let
  an application enable stricter-than-spec behavior — however framed ("no
  policy mechanism exists," "the framework picks the less-safe default").
  A spec deferring to policy doesn't require the framework to expose a
  switch; not exposing one is at most a hardening feature request for
  `Related variants checked / incidental findings`, never a security defect.
- **"A sibling class enforces a similar control."** Never evidence of a
  spec violation, in either direction. If Step 3 item 3 found a sibling's
  narrower control whose spec rationale transfers to the reported scenario,
  that's supporting color for `NOT_A_CVE` — never a basis for `VALID_CVE`.

Exactly one top-level outcome, plus a disposition:

- **`NOT_A_CVE`** — disposition one of: `not-reproducible`, `already-fixed`,
  `duplicate-of-existing-cve` (cite the prior GHSA/CVE id),
  `intended-behavior`, `insufficient-information` (state exactly what's
  missing and what would resolve it; this is a forced low-confidence
  verdict, not a stalling tactic).
- **`VALID_CVE`** — disposition one of: `novel`, `regression` (cite the prior
  GHSA/CVE id it re-introduces).

For `VALID_CVE`, also state as discrete facts, not left implicit in the PoC
narrative, and phrased as framework-level facts ("requires X mechanism
enabled," not "requires the demo app's Config"): the **entry point** (the
concrete API/endpoint/configuration surface the PoC drives the exploit
through), the **trust boundary crossed**, the **mechanism** and **impact**,
and every **precondition** for an application to be exploitable
(configuration/mechanism enablement, required dependencies/versions,
attacker prerequisites such as a valid session, a specific role, or network
position).

For `NOT_A_CVE`, the reason must be as rigorous as a `VALID_CVE`
justification — cite the specific protection, fix commit, or reproduction
failure, not just "could not reproduce."

---

## Step 6 — Draft CVE report content (`VALID_CVE` only)

Skip this step entirely for `NOT_A_CVE` — no CVE report is written. Written
to `reports/CVE-REPORT-<ghsa-id>.md` in Step 7 — a persisted draft/audit
record, not the authoritative advisory (the user publishes the real one
elsewhere).

1. **Proposed title**: component + weakness class, terse, matching the style
   of published Spring Security advisories, e.g. "Spring Security's `X`
   Allows Attackers To Bypass `Y` Via `Z`".
2. **Proposed description**: 2-4 sentences, high level. States the affected
   component, the weakness class (CWE, from Step 1 item 2), and the impact
   category (e.g. authentication bypass, information disclosure, privilege
   escalation). Draft strictly from the Step 5 entry point/mechanism/impact
   facts **at the category level** — never from the PoC's literal
   assertions or inputs. Explicitly exclude: exact trigger steps, request or
   configuration specifics, or anything that would let a reader reproduce
   the attack from the description alone. This exclusion is a hazard to
   actively guard against while drafting, not a wording preference.
3. **Applicable CWE(s)**: list every CWE that applies, not just the primary
   one from Step 1 item 2 — root-cause weaknesses and resulting-impact
   weaknesses are often distinct (e.g. a missing-authorization root cause,
   CWE-862, that results in information disclosure, CWE-200). For each CWE
   listed, give the ID, its official name, and one sentence tying it to a
   concrete Step 5 fact (mechanism or impact). Order from root cause to
   resulting impact.
4. **CVSS 3.1 vector + base-metric rationale**: derive each metric from a
   concrete Step 5 fact — preconditions drive AV/AC/PR/UI, the trust
   boundary crossed drives Scope, and the impact drives C/I/A. Use the
   reference table below; justify each metric in one sentence citing the
   specific fact (e.g. "PR:N — the report's entry point sits before the
   authentication filter"), never generic CVSS boilerplate. Include the
   vector string and a direct NVD CVSS v3 calculator link with that vector
   pre-filled:
   `https://nvd.nist.gov/vuln-metrics/cvss/v3-calculator?vector=<vector-string>&version=3.1`
   (NVD's calculator takes the vector without the leading `CVSS:3.1/`
   prefix in the query param, e.g.
   `?vector=AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N&version=3.1`).

### CVSS 3.1 base-metric reference

Base metrics only (no Temporal/Environmental), per the standard model:

| Metric | Abbrev | Values | What it captures for a Spring Security fix |
|---|---|---|---|
| Attack Vector | AV | N(etwork)/A(djacent)/L(ocal)/P(hysical) | Almost always **N** for a web-framework filter/endpoint weakness — reachable over the network the app already serves on. **A/L/P** only if the advisory's precondition explicitly requires local/adjacent access. |
| Attack Complexity | AC | L(ow)/H(igh) | **L** if the attacker just sends a crafted request through normal application flow; **H** if it needs a race condition, non-default config, or timing beyond attacker's control. |
| Privileges Required | PR | N(one)/L(ow)/H(igh) | From the Step 5 preconditions — **N** unauthenticated, **L** any authenticated role suffices, **H** requires an already-elevated/admin role. |
| User Interaction | UI | N(one)/R(equired) | **N** unless the exploit needs a victim to click/submit something (e.g. CSRF-shaped issues). |
| Scope | S | U(nchanged)/C(hanged) | **C** only if the vulnerable component can impact resources beyond its own security scope (e.g. a bypass granting access to a different authorization domain than the one attacked). **U** for most single-component bugs. |
| Confidentiality | C | N/L(ow)/H(igh) | From the impact category — **H** full data exposure, **L** partial/limited disclosure, **N** none. |
| Integrity | I | N/L/H | **H** if attacker can modify data/state they shouldn't (forge auth, escalate role); **L** limited tampering; **N** none. |
| Availability | A | N/L/H | Usually **N** for auth/authorization-class bugs unless the mechanism itself is a DoS vector (e.g. unbounded resource consumption via a bypassed check). |

Vector string format: `CVSS:3.1/AV:_/AC:_/PR:_/UI:_/S:_/C:_/I:_/A:_`.

---

## Step 7 — Write output and persist everything in one commit

1. Write the report to `<source-dir>/reports/` (a directory at the
   **root of `--source-dir`**, created if absent) —
   `GHSA-VALIDATION-<ghsa-id>.md`. This still happens on `$ORIGINAL_REF`,
   alongside the PoC test file from Step 4. Structure it per the shape below,
   as plain markdown sections — no YAML frontmatter. For `VALID_CVE`, also
   write `CVE-REPORT-<ghsa-id>.md` there with the Step 6 content, structured
   per the CVE report shape below.
2. Confirm `git -C <source-dir> status --porcelain` shows exactly the
   expected new/untracked paths (the Step 4 test file and the new
   `reports/` files — `GHSA-VALIDATION-<ghsa-id>.md`, plus
   `CVE-REPORT-<ghsa-id>.md` for `VALID_CVE`) and nothing else. Anything
   else present is unexpected — stop.
3. Set aside those exact paths without touching anything tracked:
   `git -C <source-dir> stash push -u -m "ghsa-validate:<ghsa-id>" -- <poc-test-path> reports/`.
4. Check whether the `ghsa-<issue-no>` branch already exists
   (`git -C <source-dir> show-ref --verify --quiet refs/heads/ghsa-<issue-no>`):
   - **Doesn't exist** → create it from `$ORIGINAL_REF`:
     `git -C <source-dir> checkout -b ghsa-<issue-no>`.
   - **Exists** → `git -C <source-dir> checkout ghsa-<issue-no>`. Never
     recreate, rebase, or force-push this branch — it's an append-only audit
     trail across every past run against this issue.
5. `git -C <source-dir> stash pop`. A conflict here means this issue was
   already validated on this branch by an earlier run — that's an expected
   re-validation, not a failure, and the fresh evidence wins: resolve every
   conflicting path in favor of the stash (this run's just-generated
   content), e.g.
   `git -C <source-dir> checkout --theirs -- <poc-test-path> reports/GHSA-VALIDATION-<ghsa-id>.md`
   (plus `reports/CVE-REPORT-<ghsa-id>.md` when this run wrote one),
   then `git -C <source-dir> add` those same paths, then
   `git -C <source-dir> stash drop` (the pop's conflict leaves the stash
   entry undropped). If the conflict touches any path outside this run's own
   `ghsa-id` output, don't auto-resolve it — stop and surface it per the
   Prerequisites' general git-failure rule instead.
6. Stage and commit the PoC and the report(s) in a single commit:
   `git -C <source-dir> add <poc-test-path> reports/` then
   `git -C <source-dir> commit -m "ghsa-validate: <ghsa-id> — <outcome> (<disposition>)"`
   — append ` [re-validation]` to the message when item 5 resolved a
   conflict, so `git log` on `ghsa-<issue-no>` distinguishes first-time
   validations from updates at a glance.
   Add a trailer carrying the exact model ID of the model running this skill
   (taken from this session's environment, never guessed), as a second `-m`:
   `-m "Co-Authored-By: <model name> (<model-id>) <noreply@anthropic.com>"`,
   e.g. `Co-Authored-By: Claude Sonnet 5.5 (claude-sonnet-5-5) <noreply@anthropic.com>`.
   This replaces any name-only attribution line the harness suggests.
   Its sha is reported in the terminal summary, not stored in the report —
   `git log` against `ghsa-<issue-no>` is the source of truth for that.
7. Return the checkout to where the user had it:
   `git -C <source-dir> checkout $ORIGINAL_REF`. Confirm
   `git -C <source-dir> status --porcelain` is empty again — the user's
   checkout is exactly as they left it; only `ghsa-<issue-no>` gained a
   commit.

Never push `ghsa-<issue-no>` and never post the verdict back to GitHub —
both are visible-to-others, hard-to-reverse actions the user takes manually
if they choose to.

Report shape (`GHSA-VALIDATION-<ghsa-id>.md`), each as its own heading/labeled
line rather than folded into narrative prose:

```markdown
# GHSA-VALIDATION-<ghsa-id>

- Issue: <issue_url>
- Advisory: <advisory_url>
- Source: <source_dir> @ <source_commit>
- Outcome: VALID_CVE | NOT_A_CVE
- Disposition: novel|regression|not-reproducible|already-fixed|duplicate-of-existing-cve|intended-behavior|insufficient-information

## Reason
...

## PoC
- Test file: ...
- Command: ...
- Result: pass|fail
- Output: ...

## Entry point, trust boundary, mechanism, impact, preconditions (VALID_CVE only)
...

## Related variants checked / incidental findings
...
```

CVE report shape (`CVE-REPORT-<ghsa-id>.md`, `VALID_CVE` only):

```markdown
# CVE-REPORT-<ghsa-id>

- Issue: <issue_url>
- Advisory: <advisory_url>

## Proposed title
...

## Proposed description
...

## Applicable CWE(s)
- CWE-<id> <official name> — <one sentence tied to a Step 5 fact>

## CVSS 3.1
- Vector: CVSS:3.1/AV:_/AC:_/PR:_/UI:_/S:_/C:_/I:_/A:_
- Calculator: <NVD link>
- Rationale: one line per metric (AV, AC, PR, UI, S, C, I, A)
```

---

## Hand back to the user

Print:

1. `outcome` / `disposition`, one line.
2. The path to the `.md` report(s) (validation report, and CVE report for
   `VALID_CVE`).
3. For `VALID_CVE`: entry point, trust boundary, mechanism, impact,
   preconditions — the same facts from Step 5, restated so they're visible
   without opening the file.
4. For `VALID_CVE`: the full CVE report draft content, inline — proposed
   title, proposed description, applicable CWEs, CVSS 3.1 vector string,
   per-metric rationale, and the NVD calculator link — visible without
   opening `reports/CVE-REPORT-<ghsa-id>.md`.
5. The commit sha on `ghsa-<issue-no>` (see Step 7, item 6) and confirmation
   that `$ORIGINAL_REF` is checked out again with a clean tree.
6. Any incidental findings from Step 3, flagged as out of scope for this
   advisory's verdict.
