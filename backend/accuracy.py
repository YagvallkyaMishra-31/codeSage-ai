"""Frozen evaluation protocol for public, read-only snapshots and paired source mutations."""

import argparse
import ast
import io
import json
import hashlib
import time
from pathlib import Path
from collections import Counter
from app.studio.worker import inventory, download
from app.studio import analyze

REPOS = {
    "encode/httpx": "e347fb5e93b91f7cf63a575f595f33db8d90fe20",
    "encode/starlette": "a82d6354056b4a4e6454d95868677077b7fbb60d",
    "pallets/flask": "49943b5a94413a530761350f04e896f76e8d620e",
    "sindresorhus/p-limit": "a8a6fbec4e0e866d6d779b10889bb4f5567e70eb",
    "vercel/ms": "4ff48cec099f0514c3e9bbca18706c9c21122bfb",
}
# Mutations replace the expression of an existing return, preserving line numbers.
# Twins are locally valid expressions, not claims about the behavior of the enclosing app.
PAIRS = [
    ("undefined", "missing_fixture_value", "None", {"F821"}),
    ("division", "10 // 0", "10 // 2", {"zero"}),
    ("null", "None.value", 'getattr(None,"value",None)', {"null-access"}),
    ("index", "(1, 2)[3]", "(1, 2)[1]", {"index-range"}),
    ("empty", "min([])", "min([],default=0)", {"empty-reduction"}),
    ("absent-key", '{"x":2}["y"]', '{"x":2}.get("y")', {"missing-key"}),
    ("integer", 'int("n/a")', 'int("12")', {"invalid-int"}),
    ("format", '"%d" % "bad"', '"%d" % 0', {"format-type"}),
    ("mapping", "dict(42)", "dict()", {"invalid-dict"}),
    ("unknown-method", '"abc".does_not_exist()', '"abc".upper()', {"missing-method"}),
]


def candidates(files):
    for f in files:
        if not f["path"].endswith(".py") or any(
            t in f["path"].split("/") for t in ("tests", "test", "docs", "examples")
        ):
            continue
        try:
            tree = ast.parse(f["source"])
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Return)
                and node.value
                and node.lineno == node.end_lineno
            ):
                yield f, node.lineno


def scan(f):
    f["symbols"], f["imports"], f["issues"] = analyze.inspect_file(
        f["path"], f["source"]
    )
    f["status"] = "Checked"


def finish(files):
    analyze.database_checks(files)
    analyze.link(files)
    if hasattr(analyze, "review"):
        analyze.review(files)


def trial(files, sha):
    sites = sorted(
        candidates(files),
        key=lambda x: hashlib.sha256(f"{sha}:{x[0]['path']}:{x[1]}".encode()).digest(),
    )
    results = []
    used = set()
    for key, bad, good, expected in PAIRS:
        for f, n in sites:
            lines = f["source"].splitlines(True)
            line = lines[n - 1]
            if (f["path"], n) in used or not line.lstrip().startswith("return "):
                continue
            used.add((f["path"], n))
            row = dict(case=key, path=f["path"], line=n)
            for label, expr in [("mutant", bad), ("control", good)]:
                lines[n - 1] = (
                    line[: len(line) - len(line.lstrip())] + "return " + expr + "\n"
                )
                copy = dict(f, source="".join(lines))
                scan(copy)
                finish([copy])
                row[label] = [str(i["rule"]) for i in copy["issues"] if i["line"] == n]
            row["hit"] = bool(
                set(row["mutant"]) & expected and not set(row["control"]) & expected
            )
            results.append(row)
            break
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--cache", type=Path, default=Path("data/accuracy"))
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    results = []
    for repo, sha in REPOS.items():
        path = args.cache / (sha + ".zip")
        if not path.exists():
            path.write_bytes(download(repo, sha).getvalue())
        data = path.read_bytes()
        files = inventory(io.BytesIO(data))
        start = time.monotonic()
        for f in files:
            if f["status"] == "Pending":
                scan(f)
        finish(files)
        elapsed = round(time.monotonic() - start, 2)
        findings = [
            dict(path=f["path"], line=d["line"], rule=d["rule"], title=d["title"][:160])
            for f in files
            for d in f["issues"]
        ]
        results.append(
            dict(
                repo=repo,
                sha=sha,
                archive=hashlib.sha256(data).hexdigest(),
                coverage=Counter(f["status"] for f in files),
                seconds=elapsed,
                findings=findings,
                pairs=trial(files, sha),
            )
        )
        args.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
