# PR batch filters

Edit freely. Each `## <id>` section defines one filter that `/pr-review-batch <id>` runs against the
latest `/pr-backlog-report` output. The first paragraph is the description shown by `--list`; the
fenced `filter` block holds `key: value` criteria (a `#` starts a comment). All criteria are AND-ed;
omitted keys match everything. Unknown keys are rejected.

| Key | Values |
|---|---|
| `queue` | comma list: `bots`, `close-decisions`, `untriaged-issue`, `ready-to-merge`, `needs-review`, `waiting-on-author`, `stale`, `drafts-blocked` |
| `size` | comma list of `Trivial, Small, Moderate, Large, Huge`, or `<=Small` / `>=Moderate` |
| `type` | comma list: `bug fix`, `enhancement`, `docs`, `other` |
| `module` | comma list, e.g. `oauth2-client`, `config`, `web`, `core` |
| `base` | `default`, `non-default`, or a branch such as `7.0.x` |
| `flags_include` / `flags_exclude` | comma list of substrings of the PR's flags text, e.g. `high risk`, `no tests`, `CI failing`, `overlaps`, `no linked issue`, `DCO missing`, `issue milestone` |
| `max_idle_days` / `min_idle_days` / `max_age_days` / `min_age_days` | integer |
| `author` | comma list of GitHub logins |
| `authors_over_cap` | integer N (3 if left empty): select every author with **more than** N open PRs in the whole backlog (all queues except bots, regardless of the other criteria) and return **all** of that author's PRs that match the other criteria, grouped by author (author with the oldest PR first), oldest first within an author. Each PR is annotated `[author k/total]` and `OVER CAP` when it is beyond that author's N oldest. Reviewed/ticked PRs still count while open. |
| `only_over_cap` | `true` to return only the PRs beyond each author's N oldest (default `false`: whole set, over-cap ones flagged). Only used with `authors_over_cap`. |
| `sort` | `oldest` (default: oldest submitted first), `newest`, `submitted` / `submitted-desc` (aliases of oldest/newest), `idle`, `idle-desc`, `size`, `number`, `number-desc`, `milestone-first`, `report` (the report file order). Every sort breaks ties oldest first. The reports carry no creation date, so submission order is the PR number, which increases with submission time. |

How many PRs one run reviews is not a filter property; it is `--limit N` on the batch run.

## ready-small
Ready-to-merge queue, tiny or small, no high-risk flag. Fast spot-check candidates.

```filter
queue: ready-to-merge
size: <=Small
flags_exclude: high risk
```

## bugfixes-small
Small bug fixes in any review-type queue; each needs a POC, so keep them small.

```filter
queue: ready-to-merge, needs-review
type: bug fix
size: <=Small
sort: milestone-first
```

## milestoned
Anything attached to a milestoned issue, ready or needing review.

```filter
queue: ready-to-merge, needs-review
flags_include: issue milestone
sort: milestone-first
```

## oauth2-review
Everything needing review in the OAuth2 modules, oldest first.

```filter
queue: needs-review, ready-to-merge
module: oauth2-client, oauth2-resource-server, oauth2-authorization-server, oauth2-jose, oauth2-core
```

## config-review
Needs-review PRs in the `config` module (Java/Kotlin DSL).

```filter
queue: needs-review
module: config
```

## docs-only
Documentation PRs, quick to confirm.

```filter
queue: ready-to-merge, needs-review
type: docs
```

## stale-bugfixes
Bug fixes that have gone quiet for a long time; decide merge vs close.

```filter
queue: stale, needs-review
type: bug fix
min_idle_days: 90
```

## no-tests
Everything flagged "no tests" that is not already a close decision. Expect NEEDS_CHANGES verdicts.

```filter
queue: ready-to-merge, needs-review
flags_include: no tests
size: <=Moderate
```

## release-branches
PRs targeting a non-default base branch.

```filter
queue: ready-to-merge, needs-review
base: non-default
```

## author-over-cap
Authors with more than 3 open PRs: all of each such author's PRs, grouped by author, oldest first, over-cap ones flagged. Review a prolific author's submissions together; the PRs beyond the cap are the likely closes.

```filter
authors_over_cap: 3
```

## author-over-cap-only
Only the PRs that exceed the 3-per-author cap (each such author's 4th and later PRs, oldest first within the author).

```filter
authors_over_cap: 3
only_over_cap: true
```
