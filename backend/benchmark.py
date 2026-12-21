"""Fixed public retrieval cases. Run from backend with a local Ollama server."""

import argparse
import inspect
import io
import json
import statistics
import tempfile
import time
from pathlib import Path
from app.studio import store, worker, reason

CASES = {
    "pallets/click": (
        "656c391b60c93f2cb052967f7e9c66a8d678900d",
        [
            ("Where does the CLI ask a yes or no question?", "termui", 289, 345),
            ("Where is the current thread local context retrieved?", "globals", 20, 41),
            (
                "How does the test runner temporarily replace stdin and stdout?",
                "testing",
                428,
                623,
            ),
            (
                "Where are user configuration folders chosen per platform?",
                "utils",
                437,
                483,
            ),
            (
                "How are paragraphs wrapped to fit an output width?",
                "formatting",
                31,
                116,
            ),
            ("Where does resolve_command look up a subcommand?", "core", 2495, 2522),
            (
                "Which function reads an interactive prompt and converts input?",
                "termui",
                168,
                286,
            ),
            ("How does echo handle binary output streams?", "utils", 235, 329),
        ],
    ),
    "psf/requests": (
        "76dfda3dbbe33933fa68700320ad889a3b97aa6a",
        [
            (
                "Where does redirect handling remove credentials when the host changes?",
                "sessions",
                154,
                184,
            ),
            ("Where is a stream split into response lines?", "models", 994, 1032),
            (
                "Where are cookies extracted from HTTP responses into a jar?",
                "cookies",
                135,
                150,
            ),
            (
                "How does the library guess JSON encoding from byte order marks?",
                "utils",
                1008,
                1037,
            ),
            ("Where is a URL prepared before sending the request?", "models", 483, 563),
            ("How does raise_for_status report HTTP errors?", "models", 1144, 1171),
            (
                "Which function handles the redirect loop and yields responses?",
                "sessions",
                186,
                307,
            ),
            ("How are netrc credentials looked up?", "utils", 231, 280),
        ],
    ),
}


def run(cache):
    rows = []
    for name, (sha, queries) in CASES.items():
        archive = cache / ("sage-" + sha + ".zip")
        if not archive.exists():
            archive.write_bytes(worker.download(name, sha).getvalue())
        with store.db() as c:
            pid = c.execute(
                "insert into projects(name,sha) values(?,?)", (name, sha)
            ).lastrowid
        worker.run(store.project(pid), io.BytesIO(archive.read_bytes()))
        with store.db() as c:
            files = {
                p: dict(json.loads(info), source=s)
                for p, info, s in c.execute(
                    "select path,info,source from files where project=? and source!=''",
                    (pid,),
                )
            }
        for ai in (False, True):
            for query, mod, lo, hi in queries:
                target = f"src/{name.split('/')[-1]}/{mod}.py"
                assert any(
                    s["line"] == lo and s["end"] == hi for s in files[target]["symbols"]
                ), target
                start = time.perf_counter()
                kwargs = (
                    {"pid": pid}
                    if "pid" in inspect.signature(reason.choose).parameters
                    else {}
                )
                refs, warnings, _ = reason.choose(files, query, ai, **kwargs)
                elapsed = round((time.perf_counter() - start) * 1000, 1)
                rank = next(
                    (
                        i
                        for i, r in enumerate(refs, 1)
                        if r["path"] == target and lo <= r["line"] <= hi
                    ),
                    None,
                )
                rows.append(
                    dict(
                        repo=name,
                        sha=sha,
                        semantic=ai,
                        query=query,
                        target=[target, lo, hi],
                        rank=rank,
                        ms=elapsed,
                        warnings=warnings,
                        top=[f"{r['path']}:{r['line']}" for r in refs[:5]],
                    )
                )
                print(name, ai, rank, elapsed, warnings, flush=True)
    for ai in (False, True):
        group = [r for r in rows if r["semantic"] == ai]
        print(
            ai,
            [sum(0 < (r["rank"] or 99) <= k for r in group) for k in (1, 3, 5)],
            statistics.median(r["ms"] for r in group),
        )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, default=Path("data/bench"))
    args = parser.parse_args()
    args.cache.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        store.ROOT = Path(tmp)
        store.init()
        args.output.write_text(json.dumps(run(args.cache), indent=2) + "\n")
