#!/usr/bin/env python3
"""Select a batch of PRs from the latest /pr-backlog-report output by running a named filter.

Deterministic and local only: reads markdown files, never calls GitHub, never runs git.
The only write it can perform is `--tick`, which flips `- [ ]` to `- [x]` in the queue files.

  select_batch.py --list
  select_batch.py <filter-id> [--limit N] [--include-reviewed] [--json]
  select_batch.py --tick 123 456
  select_batch.py --selftest

Layout (same convention as backlog_report.py): <reports-dir>/<repo>/latest/NN-*.md
and <reports-dir>/<repo>/reviews/<date>/PR-<n>.md (written by /pr-review).
"""
import argparse
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FILTERS = os.path.join(HERE, "filters.md")
DEFAULT_ROOT = os.path.expanduser("~/pr-backlog-reports")

QUEUE_BY_PREFIX = {
    "01": "bots", "02": "close-decisions", "03": "untriaged-issue", "04": "ready-to-merge",
    "05": "needs-review", "06": "waiting-on-author", "07": "stale", "08": "drafts-blocked",
}
# Queue files are 01-.. ; 00-index.md is an index in a different format, not a queue.
QUEUE_GLOB = "0[1-9]-*.md"
SIZES = ["trivial", "small", "moderate", "large", "huge"]
KNOWN_KEYS = {"queue", "size", "type", "module", "base", "flags_include", "flags_exclude",
              "max_idle_days", "min_idle_days", "max_age_days", "min_age_days", "author", "sort",
              "authors_over_cap", "only_over_cap"}

LINE_RE = re.compile(r"^- \[( |x)\] \[#(\d+)\]\((\S+?)\) (.*) \(@([^)]*)\) — (Size: .*)$")
SIZE_RE = re.compile(r"^Size: (\w+) \((\d+) files?, \+(\d+)/-(\d+)(…)?\)$")


def parse_line(text, queue, fname):
    m = LINE_RE.match(text)
    if not m:
        return None
    box, number, url, title, author, rest = m.groups()
    note = ""
    if "⚑ note:" in rest:
        rest, note = rest.split("⚑ note:", 1)
        note = note.strip()
        rest = rest.rstrip(" —")
    head, _, flags = rest.partition(" — ")
    parts = head.split(" · ")
    if len(parts) < 4:
        return None
    sm = SIZE_RE.match(parts[0])
    if not sm:
        return None
    act = " · ".join(parts[3:])
    idle = re.search(r"idle (\d+)d", act)
    age = re.search(r"age (\d+)d", act)
    base = re.search(r"⚠ base (\S+?)(?:,|$)", flags)
    return {
        "number": int(number), "url": url, "title": title, "author": author,
        "ticked": box == "x", "queue": queue, "file": fname,
        "size": sm.group(1), "files": int(sm.group(2)), "adds": int(sm.group(3)), "dels": int(sm.group(4)),
        "type": parts[1], "module": parts[2],
        "idle": int(idle.group(1)) if idle else 0,
        "age": int(age.group(1)) if age else (int(idle.group(1)) if idle else 0),
        "flags": flags.strip(), "base": base.group(1) if base else "",
        "milestone": "📌" in flags, "note": note,
    }


def load_prs(latest):
    prs = []
    bad = []
    for path in sorted(glob.glob(os.path.join(latest, QUEUE_GLOB))):
        fname = os.path.basename(path)
        queue = QUEUE_BY_PREFIX.get(fname[:2], fname[3:-3])
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.rstrip("\n")
                if not ln.startswith("- ["):
                    continue
                pr = parse_line(ln, queue, fname)
                if pr is None:
                    bad.append((fname, ln[:120]))
                else:
                    prs.append(pr)
    return prs, bad


def load_filters(path):
    """## <id> sections: first paragraph is the description; a ```filter fence holds key: value lines."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    filters = {}
    for sec in re.split(r"^## ", text, flags=re.M)[1:]:
        fid, _, body = sec.partition("\n")
        fid = fid.strip()
        fence = re.search(r"```filter\n(.*?)```", body, re.S)
        if not fence:
            continue
        desc = body[:fence.start()].strip().replace("\n", " ")
        crit = {}
        for ln in fence.group(1).splitlines():
            ln = ln.split("#", 1)[0].strip()
            if not ln:
                continue
            k, _, v = ln.partition(":")
            k = k.strip()
            if k not in KNOWN_KEYS:
                sys.exit("filter %r: unknown key %r (known: %s)" % (fid, k, ", ".join(sorted(KNOWN_KEYS))))
            crit[k] = v.strip()
        filters[fid] = {"description": desc, "criteria": crit}
    return filters


def lst(v):
    return [x.strip().lower() for x in v.split(",") if x.strip()]


def size_ok(spec, size):
    idx = SIZES.index(size.lower())
    spec = spec.strip().lower()
    for op in ("<=", ">="):
        if spec.startswith(op):
            lim = SIZES.index(spec[2:].strip())
            return idx <= lim if op == "<=" else idx >= lim
    return size.lower() in lst(spec)


def matches(pr, c):
    if "queue" in c and pr["queue"] not in lst(c["queue"]):
        return False
    if "size" in c and not size_ok(c["size"], pr["size"]):
        return False
    if "type" in c and pr["type"].lower() not in lst(c["type"]):
        return False
    if "module" in c and pr["module"].lower() not in lst(c["module"]):
        return False
    if "author" in c and pr["author"].lower() not in lst(c["author"]):
        return False
    if "base" in c:
        b = c["base"].strip().lower()
        if b == "default" and pr["base"]:
            return False
        if b == "non-default" and not pr["base"]:
            return False
        if b not in ("default", "non-default") and pr["base"].lower() != b:
            return False
    fl = pr["flags"].lower()
    if any(x not in fl for x in lst(c.get("flags_include", ""))):
        return False
    if any(x in fl for x in lst(c.get("flags_exclude", ""))):
        return False
    if "max_idle_days" in c and pr["idle"] > int(c["max_idle_days"]):
        return False
    if "min_idle_days" in c and pr["idle"] < int(c["min_idle_days"]):
        return False
    if "max_age_days" in c and pr["age"] > int(c["max_age_days"]):
        return False
    if "min_age_days" in c and pr["age"] < int(c["min_age_days"]):
        return False
    return True


def sort_prs(prs, key):
    """Default is oldest submitted first. The report lines carry no creation date, but PR numbers
    increase with submission time, so the number is the exact submission order. Every other sort is
    stable on top of that, so ties are also broken oldest first. `report` keeps the report's order."""
    key = (key or "oldest").strip().lower()
    if key == "report":
        return prs
    keys = {
        "oldest": None, "submitted": None,  # submission date ascending (alias)
        "newest": lambda p: -p["number"], "submitted-desc": lambda p: -p["number"],
        "idle": lambda p: p["idle"], "idle-desc": lambda p: -p["idle"],
        "size": lambda p: (SIZES.index(p["size"].lower()), p["adds"] + p["dels"]),
        "number": None, "number-desc": lambda p: -p["number"],
        "milestone-first": lambda p: not p["milestone"],
    }
    if key not in keys:
        sys.exit("unknown sort %r (use: %s)" % (key, ", ".join(sorted(keys))))
    prs = sorted(prs, key=lambda p: p["number"])
    return sorted(prs, key=keys[key]) if keys[key] else prs


def review_status(repo_root):
    """Return (done, errored) PR-number sets from the review reports on the report branch.
    A report whose verdict is ERROR (no verdict was reached) counts as errored, not done: the PR
    stays selectable and a later run retries it."""
    done, errored = set(), set()
    for p in glob.glob(os.path.join(repo_root, "reviews", "*", "PR-*.md")):
        m = re.match(r"PR-(\d+)\.md$", os.path.basename(p))
        if not m:
            continue
        with open(p, encoding="utf-8") as fh:
            head = [next(fh, "") for _ in range(20)]
        if any(line.strip() == "- Verdict: ERROR" for line in head):
            errored.add(int(m.group(1)))
        else:
            done.add(int(m.group(1)))
    return done, errored


def tick(latest, numbers):
    changed, found = {}, set()
    for path in sorted(glob.glob(os.path.join(latest, QUEUE_GLOB))):
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().split("\n")
        dirty = False
        for i, ln in enumerate(lines):
            for n in numbers:
                if ln.startswith("- [ ] [#%d](" % n):
                    lines[i] = "- [x]" + ln[5:]
                    dirty = True
                    found.add(n)
                    changed.setdefault(path, []).append(n)
                elif ln.startswith("- [x] [#%d](" % n):
                    found.add(n)  # already ticked
        if dirty:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines))
    return changed, found


def table(prs):
    out = []
    for p in prs:
        cap = ""
        if "author_rank" in p:
            cap = " [%s %d/%d%s]" % (p["author"], p["author_rank"], p["author_open"], " OVER CAP" if p["over_cap"] else "")
        out.append("#%-6d %-9s %-15s %-9s %-26s idle %-4dd %s%s" % (
            p["number"], p["size"], p["type"], p["queue"][:15], p["module"][:26], p["idle"], p["title"][:60], cap))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("filter_id", nargs="?")
    ap.add_argument("--list", action="store_true", help="list filter ids and descriptions")
    ap.add_argument("--filters-file", default=DEFAULT_FILTERS)
    ap.add_argument("--repo", default="spring-security", help="repo name (not owner/repo); default spring-security")
    ap.add_argument("--reports-dir", default=DEFAULT_ROOT, help="root holding <repo>/ (default ~/pr-backlog-reports)")
    ap.add_argument("--limit", type=int, default=None, help="select at most N PRs (incremental batches)")
    ap.add_argument("--include-reviewed", action="store_true",
                    help="do not skip PRs that are ticked or already have a reviews/*/PR-<n>.md")
    ap.add_argument("--json", action="store_true", help="print JSON only")
    ap.add_argument("--tick", nargs="+", type=int, metavar="N", help="tick the to-do checkbox of these PR numbers")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    repo_root = os.path.join(os.path.expanduser(a.reports_dir), a.repo)
    latest = os.path.join(repo_root, "latest")

    if a.list:
        for fid, f in load_filters(a.filters_file).items():
            print("%-20s %s" % (fid, f["description"]))
        return
    if not os.path.isdir(latest):
        sys.exit("no reports at %s (run /pr-backlog-report first, or pass --reports-dir/--repo)" % latest)
    latest = os.path.realpath(latest)

    if a.tick:
        changed, found = tick(latest, a.tick)
        for path, ns in changed.items():
            print("ticked %s in %s" % (", ".join("#%d" % n for n in ns), os.path.basename(path)))
        missing = [n for n in a.tick if n not in found]
        if missing:
            print("not found in any queue file: %s" % ", ".join("#%d" % n for n in missing), file=sys.stderr)
            sys.exit(1)
        return

    prs, bad = load_prs(latest)
    if a.selftest:
        total = 0
        for path in glob.glob(os.path.join(latest, QUEUE_GLOB)):
            with open(path, encoding="utf-8") as fh:
                total += sum(1 for ln in fh if ln.startswith("- ["))
        nums = [p["number"] for p in prs]
        ok = not bad and total == len(prs) and len(nums) == len(set(nums))
        print("lines=%d parsed=%d unparsed=%d duplicates=%d -> %s" % (
            total, len(prs), len(bad), len(nums) - len(set(nums)), "OK" if ok else "FAIL"))
        for f, ln in bad[:10]:
            print("  unparsed in %s: %s" % (f, ln))
        sys.exit(0 if ok else 1)
    if bad:
        sys.exit("%d report lines could not be parsed (run --selftest)" % len(bad))

    if not a.filter_id:
        ap.error("filter id required (see --list)")
    filters = load_filters(a.filters_file)
    if a.filter_id not in filters:
        sys.exit("unknown filter %r; available: %s" % (a.filter_id, ", ".join(filters)))
    crit = filters[a.filter_id]["criteria"]

    over_authors = None
    if "authors_over_cap" in crit:
        # Author rate cap: count each author's open PRs over the WHOLE backlog (every queue except bots,
        # whatever the other criteria say). Authors with MORE than N are selected, with every one of their
        # PRs; a PR is flagged over_cap when it is beyond the author's N oldest. Reviewed/ticked PRs are
        # still open, so they keep counting until merged/closed and dropped from the next report.
        cap = int(crit["authors_over_cap"] or 3)
        by_author = {}
        for p in sorted((p for p in prs if p["queue"] != "bots"), key=lambda p: p["number"]):
            by_author.setdefault(p["author"], []).append(p)
        over_authors = {au for au, ps in by_author.items() if len(ps) > cap}
        for au, ps in by_author.items():
            for rank, p in enumerate(ps, 1):
                p["author_open"], p["author_rank"], p["over_cap"] = len(ps), rank, rank > cap
    only_over = crit.get("only_over_cap", "false").strip().lower() == "true"
    matched = [p for p in prs if matches(p, crit)
               and (over_authors is None or (p["author"] in over_authors and (p["over_cap"] or not only_over)))]
    matched = sort_prs(matched, crit.get("sort"))
    if over_authors is not None and (crit.get("sort") or "oldest").strip().lower() != "report":
        # group by author (author holding the oldest PR first); inside a group keep the chosen order
        first = {}
        for p in matched:
            first.setdefault(p["author"], p["number"])
        order = sorted(first, key=lambda au: first[au])
        matched = sorted(matched, key=lambda p: order.index(p["author"]))
    reviewed, errored = review_status(repo_root)
    skipped = [] if a.include_reviewed else [p for p in matched if p["ticked"] or p["number"] in reviewed]
    skip_ids = {p["number"] for p in skipped}
    pending = [p for p in matched if p["number"] not in skip_ids]
    selected = pending[:a.limit] if a.limit is not None else pending
    for p in selected:
        # An existing ERROR report makes /pr-review stop unless it is run with --redo.
        p["prior_error"] = p["number"] in errored and p["number"] not in reviewed
        if p["prior_error"]:
            p["flags"] = (p["flags"] + ", " if p["flags"] else "") + "retry: prior ERROR report (needs --redo)"

    result = {
        "filter": a.filter_id, "criteria": crit, "report_dir": latest,
        "report_date": os.path.basename(latest), "repo": a.repo,
        "matched": len(matched), "already_reviewed": len(skipped), "selected": len(selected),
        "remaining_after": len(pending) - len(selected), "limit": a.limit, "prs": selected,
    }
    if a.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    print("filter %s: matched %d, already reviewed/ticked %d, selected %d, remaining after this batch %d" % (
        a.filter_id, result["matched"], result["already_reviewed"], result["selected"], result["remaining_after"]))
    print(table(selected))
    if not matched:
        sys.exit(2)


if __name__ == "__main__":
    main()
