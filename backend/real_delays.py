"""Check pinned historical sleep regressions with the product's analyzer and patcher."""

import ast
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.request import urlopen

from app.studio import analyze, patches

ROOT = Path(__file__).parent
CACHE = Path(sys.argv[1])
CACHE.mkdir(exist_ok=True, parents=True)


def source(i, row, key):
    path = CACHE / f"{i}{key}.py"
    if not path.exists():
        with urlopen(
            f"https://raw.githubusercontent.com/{row['repo']}/{row[key]}/{row['path']}",
            timeout=60,
        ) as r:
            path.write_bytes(r.read())
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == row[key + "_hash"]
    return data.decode()


def sleeps(code):
    found = []
    for n in ast.walk(ast.parse(code)):
        if not isinstance(n, ast.Expr):
            continue
        call = n.value.value if isinstance(n.value, ast.Await) else n.value
        if isinstance(call, ast.Call) and ast.unparse(call.func) in (
            "time.sleep",
            "asyncio.sleep",
        ):
            found.append((n.lineno, ast.unparse(n), ast.unparse(call.args[0])))
    return sorted(found)


async def probe(statement, arg):
    # Compile only the allowlisted expression, never the project or a user string.
    headers = {"Retry-After": "1", "Retry-After-Seconds": "1", "X-Rate-Limit-Ip": "2:1"}
    env = dict(
        time=time,
        asyncio=asyncio,
        headers=headers,
        response=SimpleNamespace(headers=headers),
        skip_time=0.02,
        delay=0.03,
        int=int,
        __builtins__={},
    )
    allowed = [
        "0.1",
        "1.1",
        "0.5",
        "1",
        "30",
        "skip_time",
        "delay",
        "int(response.headers['Retry-After-Seconds'])",
        "int(headers['Retry-After'])",
        "int(headers['X-Rate-Limit-Ip'].split(':')[1])",
    ]
    if arg not in allowed or statement not in (
        f"time.sleep({arg})",
        f"await asyncio.sleep({arg})",
    ):
        raise ValueError(statement)
    expected = eval(arg, env)
    exec("async def check():\n    " + statement, env)
    ticks = []
    asyncio.get_running_loop().call_soon(ticks.append, True)
    start = time.monotonic()
    await env["check"]()
    elapsed = time.monotonic() - start
    return dict(
        seconds=round(elapsed, 4), yielded=bool(ticks), held=elapsed >= expected * 0.98
    )


def scan(path, code):
    return analyze.inspect_file(path, code)[2]


def evaluate(i, row):
    path = row["path"]
    before = source(i, row, "bad")
    fixed = source(i, row, "fix")
    issues = scan(path, before)
    controls = scan(path, fixed)
    results = []
    for line, stmt, arg in sleeps(before):
        if line not in row["lines"]:
            continue
        assert stmt == f"time.sleep({arg})"
        assert any(s == f"await asyncio.sleep({arg})" for _, s, _ in sleeps(fixed))
        hits = [d["rule"] for d in issues if d["line"] == line]
        case = dict(line=line, rules=hits, verified=False)
        results.append(case)
        if "blocking-sleep" not in hits:
            continue
        files = {path: before}
        try:
            edits, _ = patches.suggest(
                files,
                dict(
                    question="Investigate blocking sleep",
                    refs=[dict(path=path, line=line, kind="Trace frame")],
                ),
            )
            diff, changed = patches.preview(files, edits)
            if len(edits) != 1 or edits[0]["start"] != line:
                raise ValueError("off target")
            case["edit"] = edits[0]["text"]
            new = changed[path]
            new_line = line + case["edit"].count("\n")
            updated = next(s for n, s, a in sleeps(new) if n == new_line and a == arg)
            if updated != f"await asyncio.sleep({arg})":
                raise ValueError("different operation")
            if any(d["line"] == new_line for d in scan(path, new)):
                raise ValueError("residual finding")
            case["original"] = asyncio.run(probe(stmt, arg))
            case["patched"] = asyncio.run(probe(updated, arg))
            case["verified"] = (
                not case["original"]["yielded"]
                and case["original"]["held"]
                and case["patched"]["yielded"]
                and case["patched"]["held"]
            )
        except (ValueError, StopIteration) as e:
            case["error"] = str(e) or "missing operation"
    assert len(results) == len(row["lines"])
    print(
        row["repo"],
        [(c["line"], c["rules"], c["verified"], c.get("error")) for c in results],
        flush=True,
    )
    return dict(
        path=path,
        cases=results,
        control_alerts=[d["line"] for d in controls if d["rule"] == "blocking-sleep"],
    )


rows = json.loads((ROOT / "delay_cases.json").read_text())
Path(sys.argv[2]).write_text(
    json.dumps([evaluate(i, r) for i, r in enumerate(rows)], indent=2) + "\n"
)
