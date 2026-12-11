---
name: ghsa-draft-cve
description: >-
  Generate the Spring CVE advisory files (advisory.yml, description.md,
  optional mitigation.md, optional credit.md) for a populated GitHub Security
  Advisory and commit them to a local branch of a local checkout of
  https://github.com/spring-io/spring-website-content under
  cve/<year>/<month>/cve-<year>-<number>/. Reads title, CVE ID, affected
  products, CVSS vector, CWEs and reporter from the GHSA (so manual edits are
  honored), the issue milestone, and the
  description from the CVE report /ghsa-validate generated. Run
  /ghsa-populate-advisory first (or populate the GHSA manually). Shows every
  file and submits nothing until the user confirms. Never pushes or opens a PR.
  Use when asked to "generate/draft the CVE advisory", "write the
  spring-website-content files", or given a security-advisory-issues URL plus
  a spring-website-content checkout.
argument-hint: "<security-advisory-issue-url> --website-dir <path> [--source-dir <path>]"
allowed-tools:
  - Read
  - Write
  - Grep
  - AskUserQuestion
  - Bash(gh issue view:*)
  - Bash(gh api:*)
  - Bash(git:*)
  - Bash(curl https://api.spring.io/*)
  - Bash(ls:*)
  - Bash(find:*)
  - Bash(python3:*)
---

# ghsa-draft-cve

**Invocation:**
`/ghsa-draft-cve <security-advisory-issue-url> --website-dir <path> [--source-dir <path>]`

Format references (read them from the actual website repo on GitHub, `main`
branch, not the local checkout, which may be stale; e.g.
`gh api repos/spring-io/spring-website-content/contents/cve/README.adoc -H 'Accept: application/vnd.github.raw'`;
no `base64` needed. For Step 7, redirect `cve/advisory-schema.json` into the
scratchpad directory, never into `--website-dir`):
`cve/README.adoc`, `cve/advisory-format.adoc`, `cve/advisory-faq.adoc`,
`cve/advisory-schema.json`.

---

## Inputs

Parse `$ARGUMENTS` (same as `/ghsa-populate-advisory`, minus `--config`):

- `<security-advisory-issue-url>` (positional, required): the issue in
  https://github.com/spring-projects/security-advisory-issues/issues already
  passed to `/ghsa-validate` (and normally `/ghsa-remediate`,
  `/ghsa-populate-advisory`).
- `--website-dir <path>` (required): local checkout of
  https://github.com/spring-io/spring-website-content. Generated files go here.
- `--source-dir <path>` (optional): local checkout of the source repo holding
  the `ghsa-<issue-no>` branch with the CVE report. Defaults to the current
  working directory.

If the issue URL or `--website-dir` is missing, either directory isn't a git
checkout, none of the `--website-dir` remotes points at
`spring-io/spring-website-content`, or its working tree is dirty, stop and ask
rather than guessing.

Remote names are never assumed (`origin` is not special). Whenever a remote is
needed, resolve it by URL: list `git -C <dir> remote -v` and pick the remote
whose fetch URL, normalized (https or ssh/scp form, optional `.git` suffix,
case-insensitive host and path), equals the wanted `owner/repo`. If none
matches, stop and print `git remote add <name> <url>`; if several match, prefer
the one whose name the user confirms.

---

## Prerequisites / safety preamble

State these before doing anything else:

1. `gh` must be authenticated with access to
   `spring-projects/security-advisory-issues` and
   `spring-projects/security-advisories`.
2. The GHSA should already be populated (`/ghsa-populate-advisory` or by hand).
   `/ghsa-validate` MUST have produced `reports/CVE-REPORT-<ghsa-id>.md` on
   branch `ghsa-<issue-no>` in `--source-dir`; otherwise stop with
   `ERROR: no CVE report found — run /ghsa-validate <issue-url> first.`
3. The GHSA, the issue and `--source-dir` are **read-only** (`git show`, no
   checkout, no commits there). The only writes are files in `--website-dir`
   and one commit on a local branch there.
4. Never push, open a PR, or change the GHSA/issue.
5. Never invent data. If a required value can't be resolved, stop and say which
   one (and which skill/step would populate it), or ask the user.
6. Nothing is written until the user accepts the shown files (Step 6).

---

## Step 1 — Resolve issue, advisory, milestone

1. `gh issue view <n> --repo spring-projects/security-advisory-issues --json title,body,url,number,milestone`;
   extract `<ghsa-id>` from the body as in `/ghsa-validate` Step 1.
2. `gh api repos/spring-projects/security-advisories/security-advisories/<ghsa-id>`.
   Ignore `state`/withdrawal metadata.
3. Require `git -C <source-dir> cat-file -e ghsa-<issue-no>:reports/CVE-REPORT-<ghsa-id>.md`.

---

## Step 2 — Required fields from the GHSA

All of these must be present and non-empty:

| Field | GHSA source |
|---|---|
| title | `summary` |
| CVE ID | `cve_id` — must match `^CVE-\d{4}-\d{5,}$` |
| affected products | `vulnerabilities[]`: `package.ecosystem`, `package.name`, `vulnerable_version_range`, `patched_versions` |
| CVSS vector | `cvss_vector_string`, else `cvss.vector_string` — `CVSS:3.1/...` |
| CWEs | `cwes[].cwe_id` (normalize `CWE-<n>`, keep order) |
| reporter | `credits_detailed[]`/`credits[]` entry of type `reporter` (login); if none, look at the advisory collaborators; if still none or ambiguous, ask the user (an internal report with no external reporter means no `credit.md`) |

Never read these from the CVE report instead — the GHSA is authoritative so
manual edits are honored. If anything is missing, stop and list it.

The one exception is the prose description (Step 3): the GHSA `description`
field is not read or required, and `description.md` always comes from the CVE
report.

---

## Step 3 — Other required fields

- **publishedAt**: the title of the milestone the issue is assigned to, which
  must match `^\d{4}[.-]\d{2}[.-]\d{2}$` in one of two formats:
  `YYYY.MM.DD` or `YYYY-MM-DD` (separators not mixed). Either way the
  disclosure date is that date, e.g. milestone `2026.12.17` or `2026-12-17` →
  `publishedAt: "2026-12-17"`. The format also decides `<base-branch>`, the
  base branch in the website repo:
  - `YYYY.MM.DD` → `<base-branch>` = `YYYY.MM.DD`
  - `YYYY-MM-DD` → `<base-branch>` = `publication/YYYY-MM-DD`

  If the issue has no milestone, ask the user (`AskUserQuestion`) for the
  milestone in either format (do not guess, and do not change the issue). A
  non-matching milestone title → ask as well. Show the date and
  `<base-branch>` in Step 6. The directory is
  `cve/<YYYY>/<MM>/cve-<year>-<number>/` (lowercase CVE id), with
  `<YYYY>/<MM>` taken from `publishedAt`; if the website repo's existing
  layout suggests otherwise, flag it in Step 6.
- **description.md**: the body of the `## Proposed description` section of
  `git show ghsa-<issue-no>:reports/CVE-REPORT-<ghsa-id>.md` (the text between
  that heading and the next `##` heading), without the heading itself. Plain
  prose, **no heading**. Keep it external-facing (no PoC details, no internal
  notes). If the section is missing or empty, stop and say so. The report is
  the only source: do not use the GHSA `description`, and show in Step 6 that
  the text is the report's draft, so the user can edit it there.
- **mitigation.md** (optional): **omitted by default.** Neither report has a
  section for workarounds (`/ghsa-validate`'s CVE report and
  `/ghsa-remediate`'s remediation report cover the fix, not interim
  mitigations), so do not derive one from them. Create it only if the user
  supplies a workaround/config change *beyond upgrading* when asked in Step 6
  (the gate lists "mitigation.md: omitted" as an assumption and offers to add
  one). Never restate "upgrade to X". Use only the user's text; never invent
  a workaround.
- **credit.md** (optional): one sentence, e.g.
  `This issue was identified and responsibly reported by [<name>](https://github.com/<login>).`
  Use the login unless the user prefers the display name. Omit for internal
  reports.

---

## Step 4 — Map to advisory.yml

Schema: `id`, `title`, `publishedAt`, `project`, `weakness`, `assessment.cvss`,
`affected.artifacts`, `affected.versions`. Format (2-space YAML, double-quoted
strings, final newline):

```yaml
id: "CVE-YYYY-N"
title: "<title>"
publishedAt: "YYYY-MM-DD"
project: spring-security
weakness:
  - CWE-362
assessment:
  cvss: "CVSS:3.1/..."
affected:
  artifacts:
    - group:artifact
  versions:
    - introduced: "7.1.0"
      last-affected: "7.1.3"
      fixes:
        - version: "7.1.4"
          availability: oss
        - version: "7.1.3.1"
          availability: enterprise
```

Rules:

- `id`: the CVE ID, uppercase. `title`: single line, no `CVE-…:` prefix, no
  trailing period.
- `project`: resolve the api.spring.io slug (candidates in order: the project
  named in the issue's title, body or labels, then the repo name of the
  `--source-dir` remote matching `spring-projects/*` by URL; verify with
  `curl https://api.spring.io/projects/<slug>`, which must return the project,
  not 404; if none verifies, ask the user), then
  confirm a directory of that name exists under `project/` in `--website-dir`.
  One project only.
- `artifacts`: the GHSA package names (`group:artifact`), deduplicated. If
  ranges differ per package, use the range-level `artifacts` override.
- `versions`: one entry per GHSA vulnerability range, newest first. Parse
  `>= A, <= B` → `introduced: A`, `last-affected: B`. A range with no lower
  bound → omit `introduced` (oldest range only). GA versions only: reject
  `-M`/`-RC`/`-SNAPSHOT` and ask.
- `fixes`: decide `availability` per `patched_versions` entry. This mirrors the
  model `/ghsa-populate-advisory` uses to write those versions ("Version
  resolution": OSS branches ship `X.Y.(Z+1).1` plus `X.Y.(Z+2)`; enterprise-only
  branches ship `X.Y.(Z+1)`), but the rules below are self-contained: this
  skill reads neither that skill nor `ghsa-config.yml`, so if the model
  changes there, update these rules to match. The version shape
  alone is NOT enough: a 3-component version on an enterprise-only generation
  is `enterprise`. Apply rules 1–4 below **in order, per range; the first rule
  that matches decides** (later rules are not consulted):
  1. Any 4-component hotfix (`X.Y.Z.N`) → `enterprise`, regardless of
     anything else in the range.
  2. A 3-component version in a range whose `patched_versions` **also** lists a
     4-component hotfix → `oss` (the range is an OSS-supported branch). For
     a worked example, see `cve/advisory-faq.adoc`, or any existing
     advisory under `cve/` in the website repo with both an `oss` and an
     `enterprise` fix in one range.
  3. A range with a **single** 3-component version (no hotfix): look up the generation
     (`X.Y.x`) via `curl https://api.spring.io/projects/<project>/generations`.
     Compare against the disclosure date (`publishedAt`, from the milestone),
     never today's date: if `ossSupportEndDate >= publishedAt` it is an
     OSS-supported branch → `oss`; if `ossSupportEndDate < publishedAt` (OSS
     support has ended by disclosure, only `commercialSupportEndDate`
     remains) it is an enterprise-only branch → `enterprise`.
  4. If the generation is missing from the API or the data is ambiguous, ask
     the user; never guess.
  Show the `ossSupportEndDate` used for each range in the Step 6 mapping
  table. Order within a range: oss first, then enterprise.
- Do not emit `assessment.severity` (CVSS present), `references`, or `history`.
- If the GHSA ranges leave gaps between fixed generations, follow
  `advisory-faq.adoc` ("a vulnerable generation never got its own fix") and
  flag it for the user in Step 6 instead of silently changing ranges.

---

## Step 5 — Prepare the website branch

In `--website-dir`:

1. Record the current ref (`git rev-parse --abbrev-ref HEAD`, or the sha if
   detached) so it can be restored at the end.
2. Resolve `<website-remote>` by URL (see the argument rules; the remote
   pointing at `spring-io/spring-website-content`, whatever it is named), then
   `git fetch <website-remote>
   refs/heads/<base-branch>:refs/remotes/<website-remote>/<base-branch>`.
   If the branch doesn't exist, stop: the `<base-branch>` branch must be
   created by the team first.
3. Branch name is `ghsa-<issue-no>` (same as `/ghsa-validate`). If it already
   exists locally, show `git log`/diff against `<website-remote>/<base-branch>`
   and ask: reuse (add a new commit) or reset to
   `<website-remote>/<base-branch>` (only with explicit consent). Otherwise
   create it from `<website-remote>/<base-branch>`.
4. If the target directory already exists on that base, stop and ask — never
   overwrite silently.

---

## Step 6 — Confirm (the gate)

Print the target directory and the exact content of each file, the
version-mapping table (GHSA range → introduced / last-affected / fixes with
availability), and any assumptions (reporter choice, omitted optional files,
gaps). Ask via `AskUserQuestion` with self-contained wording (the user may not
see the output while the dialog is open): **Write and commit as shown** /
**Make changes**.

- *Make changes*: apply the edits, re-validate, show again, ask again.
- Anything other than explicit acceptance: stop; write nothing.

---

## Step 7 — Write, validate, commit

1. Check out `ghsa-<issue-no>` in `--website-dir` (after Step 5), write the
   files.
2. Validate `advisory.yml` against the `cve/advisory-schema.json` fetched from GitHub `main` (python3
   `jsonschema` + `yaml` if importable; otherwise check required fields,
   patterns and no extra keys by hand). Fix and re-confirm if anything fails; never commit invalid files.
3. Commit only these files:
   `git add cve/<YYYY>/<MM>/cve-<year>-<number>/` then
   `git commit` (no `-s`) with the message exactly `Add CVE-YYYY-N` — subject
   only: no body, no `Signed-off-by` trailer, no `Co-Authored-By` or other
   attribution/signature lines, even if the session's attribution guidance
   says otherwise.
4. Restore the ref recorded in Step 5.1.

---

## Step 8 — Hand back

Print the branch, commit sha, and files created. State that nothing was pushed
or opened. Next steps for the user: push the branch and open a PR against
`<base-branch>` (**not** `main`); merge once checks pass — the `<base-branch>`
branch is merged to `main` centrally on disclosure day.
