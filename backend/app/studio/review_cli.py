"""Local, read-only comparison of two committed Git trees."""

import argparse
from collections import Counter, defaultdict, deque
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import sqlite3
from .store import ROOT
from .trace import locate
from . import patches

from . import analyze, verify, worker


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=60,
        check=True,
    ).stdout


def resolve(repo, ref):
    return (
        git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
        .decode()
        .strip()
    )


def snapshot(repo, sha):
    entries = git(repo, "ls-tree", "-rlz", sha).split(b"\0")[:-1]
    sizes = [entry.partition(b"\t")[0].split()[-1] for entry in entries]
    if len(entries) > 25000 or sum(int(n) for n in sizes if n != b"-") > 192 * 1024**2:
        raise ValueError("Git tree exceeds 25k entries or 192 MiB")
    data = git(repo, "archive", "--format=zip", "--prefix=src/", sha)
    rows = worker.inventory(io.BytesIO(data))
    paths = {r["path"] for r in rows}
    for entry in entries:
        path = entry.partition(b"\t")[2].decode()
        if path not in paths:
            rows.append(
                dict(
                    path=path,
                    status="Absent from archive",
                    source="",
                    symbols=[],
                    issues=[],
                    imports=[],
                )
            )
    return rows


def scan(rows):
    for f in rows:
        if f["status"] != "Pending":
            continue
        try:
            f["symbols"], f["imports"], f["issues"] = analyze.inspect_file(
                f["path"], f["source"], f
            )
            f["status"] = "Checked"
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            f["status"] = "Analyzer failed"
    analyze.database_checks(rows)
    analyze.link(rows)
    analyze.review(rows)
    for f in rows:
        if f.get("limited"):
            f["status"] = "Limited parser"
    return {f["path"]: f for f in rows}


def findings(tree, renames):
    result = defaultdict(list)
    for path, f in tree.items():
        lines = f["source"].splitlines()
        for issue in f["issues"]:
            n = issue["line"]
            text = lines[n - 1].strip() if 0 < n <= len(lines) else ""
            scope = tuple(
                s["name"]
                for s in f.get("symbols", [])
                if s["line"] <= n <= s.get("end", s["line"])
            )
            key = (renames.get(path, path), scope, issue["rule"], issue["title"], text)
            result[key].append(dict(path=path, **issue))
    return result


def impact(tree, changed):
    reverse = defaultdict(set)
    for path, f in tree.items():
        for module in f["imports"]:
            target = locate(tree, path, module)
            if target and target != path:
                reverse[target].add(path)
        for s in f["symbols"]:
            for target, _, _ in s["targets"]:
                if target != path:
                    reverse[target].add(path)
    seen = set(changed)
    queue = deque(sorted(seen))
    edges = []
    while queue:
        target = queue.popleft()
        for caller in sorted(reverse[target] - seen):
            edges.append(dict(caller=caller, depends_on=target))
            seen.add(caller)
            queue.append(caller)
    return edges


def compare(old, new, renames, changed):
    prior = findings(old, renames)
    added = []
    existing = []
    for key, items in findings(new, {}).items():
        for item in items:
            if prior[key]:
                prior[key].pop()
                existing.append(item)
            else:
                added.append(item)
    coverage = {}
    for label, tree in (("base", old), ("head", new)):
        coverage[label] = dict(
            counts=dict(Counter(f["status"] for f in tree.values())),
            skipped={
                p: f["status"] for p, f in tree.items() if f["status"] != "Checked"
            },
        )
    missing = [
        p
        for p in changed
        if (p not in old and p not in new)
        or any(p in t and t[p]["status"] != "Checked" for t in (old, new))
    ]
    incomplete = any(
        not any(f["status"] == "Checked" for f in t.values())
        or any(f["status"] in ("Analyzer failed", "Limited parser") for f in t.values())
        for t in (old, new)
    )
    return dict(
        introduced=added,
        existing=existing,
        no_longer_reported=[v for vs in prior.values() for v in vs],
        coverage=coverage,
        changed=changed,
        unchecked_changes=missing,
        possible_callers=dict(base=impact(old, changed), head=impact(new, changed)),
        incomplete=incomplete or bool(missing),
    )


def sources(rows):
    return {
        f["path"]: f["source"]
        for f in rows
        if f["status"] in ("Pending", "Checked", "Limited parser")
    }


def trial(files, script, runner, image):
    output = verify.execute(files, script, runner, image)
    if output["code"] == 0:
        return "pass"
    if output["code"] == 1 and re.search(
        r"(?m)^AssertionError(?:$|:| \[ERR_ASSERTION\])", output["output"]
    ):
        return "assertion"
    return "inconclusive"


def check(repo, base, head, old, new, script, runner, history):
    if not re.search(r"\bassert\b", script):
        raise ValueError("Include an assertion in the reviewed test")
    image = subprocess.check_output(
        ["docker", "image", "inspect", verify.IMAGES[runner], "--format", "{{.Id}}"],
        timeout=8,
        stderr=subprocess.DEVNULL,
        text=True,
    ).strip()
    result = dict(
        image=image,
        test_sha256=hashlib.sha256(script.encode()).hexdigest(),
        runner=runner,
    )
    a = trial(sources(old), script, runner, image)
    b = trial(sources(new), script, runner, image)
    result.update(
        base=a,
        head=b,
        state={
            ("pass", "assertion"): "reproduced regression",
            ("assertion", "pass"): "targeted fix passed",
            ("pass", "pass"): "control passed",
        }.get((a, b), "inconclusive"),
    )
    if history and result["state"] == "reproduced regression":
        commits = (
            git(repo, "rev-list", "--first-parent", "--max-count=33", head)
            .decode()
            .splitlines()
        )
        if base not in commits:
            result["origin"] = "inconclusive outside 32 first-parent commits"
        else:
            for sha in reversed(commits[: commits.index(base)]):
                status = (
                    b
                    if sha == head
                    else trial(sources(snapshot(repo, sha)), script, runner, image)
                )
                if status != "pass":
                    result["origin"] = sha if status == "assertion" else "inconclusive"
                    break
    return result


def report(repo, base, head):
    a, b = resolve(repo, base), resolve(repo, head)
    old, new = snapshot(repo, a), snapshot(repo, b)
    fields = (
        git(
            repo,
            "diff",
            "--no-ext-diff",
            "--name-status",
            "-z",
            "-M",
            "--diff-filter=R",
            a,
            b,
        )
        .decode()
        .split("\0")
    )
    renames = dict(zip(fields[1::3], fields[2::3]))
    changed = (
        git(repo, "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", a, b)
        .decode()
        .split("\0")[:-1]
    )
    result = compare(scan(old), scan(new), renames, changed)
    result.update(base=a, head=b, tests=[])
    return result, old, new


def remember(repo, r, root=ROOT):
    """Keep only hashed issue identities, commit IDs and test outcomes per checkout."""
    identity = git(repo, "rev-parse", "--show-toplevel").strip()
    project = hashlib.sha256(identity).hexdigest()
    root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(root / "reviews.sqlite")
    try:
        with conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS seen(project TEXT, signature TEXT, revision TEXT, PRIMARY KEY(project,signature))"
            )
            for issue in r["introduced"]:
                signature = hashlib.sha256(
                    json.dumps([issue[k] for k in ("path", "rule", "title")]).encode()
                ).hexdigest()
                prior = conn.execute(
                    "SELECT revision FROM seen WHERE project=? AND signature=?",
                    (project, signature),
                ).fetchone()
                if prior and prior[0] != r["head"]:
                    issue["similar_revision"] = prior[0]
                conn.execute(
                    "INSERT OR IGNORE INTO seen VALUES(?,?,?)",
                    (project, signature, r["head"]),
                )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS outcomes(project TEXT, revision TEXT, test TEXT, image TEXT, outcome TEXT, PRIMARY KEY(project,revision,test,image))"
            )
            for t in r["tests"]:
                if "test_sha256" in t:
                    for side in ("base", "head"):
                        conn.execute(
                            "INSERT OR REPLACE INTO outcomes VALUES(?,?,?,?,?)",
                            (project, r[side], t["test_sha256"], t["image"], t[side]),
                        )
    finally:
        conn.close()


def markdown(r):
    def safe(value):
        return re.sub(r"[^\w ./:+=-]", "?", str(value))[:220]

    lines = [
        "## CodeSage · " + r["decision"],
        "",
        f"`{r['base'][:12]}` → `{r['head'][:12]}`",
        "",
        f"{len(r['introduced'])} new static findings · {len(r['existing'])} existing · {len(r['no_longer_reported'])} no longer reported",
        f"{len(r['changed'])} changed paths · {len(r['unchecked_changes'])} unchecked changes",
        "",
    ]
    for d in r["introduced"][:50]:
        lines.append(
            f"- **{safe(d['severity'])}** `{safe(d['path'])}:{d['line']}` {safe(d['title'])} ({safe(d['rule'])})"
        )
        if "similar_revision" in d:
            lines.append(
                f"  - Similar diagnostic first seen at `{d['similar_revision'][:12]}`"
            )
    lines += ["", "### Possible callers (imports and name matches)"]
    for side, edges in r["possible_callers"].items():
        for edge in edges[:20]:
            lines.append(
                f"- {side} · `{safe(edge['caller'])}` → `{safe(edge['depends_on'])}`"
            )
    lines += ["", "### Coverage"]
    for side, details in r["coverage"].items():
        lines.append(
            f"- {side} · " + ", ".join(f"{k} {v}" for k, v in details["counts"].items())
        )
    lines += ["", "### Runtime evidence"]
    for test in r["tests"]:
        lines.append("- " + json.dumps(test))
    if not r["tests"]:
        lines.append("No tests run. Static analysis only.")
    return "\n".join(lines)


def suggestions(r, new):
    files = sources(new)
    for issue in r["introduced"][:20]:
        path, number = issue["path"], issue["line"]
        try:
            edits, _ = patches.suggest(
                files,
                dict(
                    question=issue["title"],
                    refs=[dict(path=path, line=number, kind="Trace frame")],
                ),
            )
            if len(edits) != 1 or edits[0]["start"] != number:
                continue
            diff, edited = patches.preview(files, edits)
            if any(
                d["rule"] == issue["rule"] and d["line"] == number
                for d in analyze.inspect_file(path, edited[path])[2]
            ):
                continue
            issue["unverified_diff"] = diff
        except (ValueError, RuntimeError, subprocess.SubprocessError):
            continue


def decide(r, command):
    states = {t["state"] for t in r["tests"]}
    blocked = "reproduced regression" in states or bool(r["introduced"])
    unknown = (
        r["incomplete"]
        or "inconclusive" in states
        or (command == "verify" and "targeted fix passed" not in states)
    )
    r["decision"] = (
        "Review required"
        if blocked
        else "Incomplete"
        if unknown
        else "No new issues observed in checked scope"
    )
    return 1 if blocked else 2 if unknown else 0


def main():
    parser = argparse.ArgumentParser(prog="codesage", description=__doc__)
    parser.add_argument("command", choices=["review", "verify", "investigate"])
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--base", required=True)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--head", default="HEAD")
    target.add_argument(
        "--pr",
        type=int,
        help="Review a locally fetched refs/pull/N/head against its merge base",
    )
    parser.add_argument(
        "--remember",
        action="store_true",
        help="Store local finding fingerprints and test results",
    )
    parser.add_argument("--test", action="append", type=Path, default=[])
    parser.add_argument(
        "--suggest",
        action="store_true",
        help="Include unverified rule-based diffs in local JSON",
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--post-to",
        metavar="OWNER/REPO",
        help="Publish a summary to the specified GitHub PR",
    )
    parser.add_argument(
        "--generate",
        nargs=3,
        metavar=("SOURCE", "FUNCTION", "JSON_ARGS"),
        help="Execute a baseline function twice in Docker and print a characterization test",
    )
    args = parser.parse_args()
    if args.post_to and not args.pr:
        parser.error("--post-to requires --pr")
    if args.generate:
        from .behavior import generate

        if (
            args.command != "review"
            or args.post_to
            or args.pr
            or args.test
            or args.json
        ):
            parser.error(
                "Use review --base REF --generate PATH FUNCTION JSON_ARGS alone"
            )
        path, name, arguments = args.generate
        repo = Path(git(args.repo, "rev-parse", "--show-toplevel").decode().strip())
        print(
            generate(
                sources(snapshot(repo, resolve(repo, args.base))),
                path,
                name,
                json.loads(arguments),
            ),
            end="",
        )
        return 0
    if args.suggest and not args.json:
        parser.error("--suggest requires --json")
    args.repo = Path(git(args.repo, "rev-parse", "--show-toplevel").decode().strip())
    if args.command != "review" and not args.test:
        parser.error("supply --test with a reviewed assertion script")
    if args.pr is not None:
        args.head = f"refs/pull/{args.pr}/head"
        args.base = (
            git(
                args.repo,
                "merge-base",
                resolve(args.repo, args.base),
                resolve(args.repo, args.head),
            )
            .decode()
            .strip()
        )
    r, old, new = report(args.repo, args.base, args.head)
    if args.suggest:
        suggestions(r, new)
    for path in args.test:
        if path.suffix not in (".py", ".js", ".cjs"):
            parser.error("choose Python or Node tests")
        try:
            evidence = check(
                args.repo,
                r["base"],
                r["head"],
                old,
                new,
                path.read_text(),
                "python" if path.suffix == ".py" else "node",
                args.command == "investigate",
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            evidence = dict(
                state="inconclusive",
                reason="Check Docker, local runtime image, source size and assertion script",
            )
        r["tests"].append(evidence)
    if args.remember:
        remember(args.repo, r)
    status = decide(r, args.command)
    if args.post_to:
        from .publish import post

        post(args.post_to, args.pr, r)
    print(json.dumps(r, indent=2) if args.json else markdown(r))
    return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print("Review unavailable:", exc, file=sys.stderr)
        sys.exit(2)
