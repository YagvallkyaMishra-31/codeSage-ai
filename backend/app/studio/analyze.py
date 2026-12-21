"""Read-only analyzers. Never import target code or load its tooling configuration."""

import ast
import re
import json
import subprocess
import sys
from pathlib import Path
from collections import defaultdict

JS = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
FRONT = Path(__file__).resolve().parents[3] / "frontend"


def finding(line, title, fix, rule, level="Likely", reason="", test=""):
    return dict(
        line=line,
        title=title,
        fix=fix,
        rule=rule,
        level=level,
        reason=reason or title,
        test=test
        or "Reproduce this path with a focused test, then rerun the check after the change.",
    )


def python_info(code):
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return (
            [],
            [],
            [
                finding(
                    max(1, min(exc.lineno or 1, len(code.splitlines()))),
                    exc.msg,
                    "Correct the syntax around this statement and reparse.",
                    "syntax",
                    "Confirmed",
                )
            ],
        )
    symbols, imports, issues = [], [], []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imports.extend(i.name for i in n.names)
        if isinstance(n, ast.ImportFrom):
            imports.append("." * n.level + (n.module or ""))
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            calls = []
            for call in ast.walk(n):
                if isinstance(call, ast.Call) and isinstance(
                    call.func, (ast.Name, ast.Attribute)
                ):
                    calls.append(getattr(call.func, "id", None) or call.func.attr)
            routes = [
                ast.unparse(d)
                for d in n.decorator_list
                if isinstance(d, ast.Call)
                and isinstance(d.func, ast.Attribute)
                and d.func.attr in ("get", "post", "patch", "put", "delete")
            ]
            symbols.append(
                dict(
                    name=n.name,
                    line=n.lineno,
                    end=n.end_lineno,
                    calls=sorted(set(calls)),
                    routes=routes,
                )
            )
        if (
            isinstance(n, ast.BinOp)
            and isinstance(n.op, (ast.Div, ast.FloorDiv, ast.Mod))
            and isinstance(n.right, ast.Constant)
            and n.right.value == 0
            and not (
                isinstance(n.left, ast.Constant)
                and isinstance(n.left.value, (str, bytes))
            )
        ):
            issues.append(
                finding(
                    n.lineno,
                    "Literal zero divisor",
                    "Validate the denominator and handle zero explicitly before dividing.",
                    "zero",
                    "Likely",
                    "A numeric operand reaching this expression raises ZeroDivisionError.",
                    "Exercise the zero case and assert the expected validation result.",
                )
            )
    exe = Path(sys.executable).parent / "ruff"
    r = subprocess.run(
        [
            str(exe) if exe.exists() else "ruff",
            "check",
            "--isolated",
            "--no-cache",
            "--output-format=json",
            "--select=F821,F823,F706,B012,B016",
            "-",
        ],
        input=code,
        text=True,
        capture_output=True,
        timeout=8,
    )
    if r.returncode not in (0, 1):
        raise RuntimeError("Ruff unavailable")
    for d in json.loads(r.stdout):
        tips = {
            "F821": "Check spelling and import or define the symbol before use.",
            "F823": "Initialize the local variable on every path before reading it.",
            "F706": "Move the return into a function.",
            "B012": "Move control flow out of finally to avoid swallowing an exception.",
            "B016": "Raise an exception instance instead of a literal.",
        }
        issues.append(
            finding(
                d["location"]["row"],
                d["message"],
                tips.get(d["code"], "Correct this expression."),
                d["code"],
            )
        )
    functions = {
        n.name: n
        for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not n.decorator_list
    }
    for n in ast.walk(tree):
        if (
            not isinstance(n, ast.Call)
            or not isinstance(n.func, ast.Name)
            or n.func.id not in functions
        ):
            continue
        fn = functions[n.func.id]
        args = fn.args
        if n.keywords or args.vararg or any(isinstance(a, ast.Starred) for a in n.args):
            continue
        maximum = len(args.args) + len(args.posonlyargs)
        minimum = maximum - len(args.defaults)
        if not minimum <= len(n.args) <= maximum:
            issues.append(
                finding(
                    n.lineno,
                    f"Argument count mismatch for {fn.name}",
                    "Align the arguments with the function signature.",
                    "arity",
                    "Likely",
                    f"The definition on line {fn.lineno} takes {minimum} to {maximum} positional arguments. This call supplies {len(n.args)}. Check for shadowing or reassignment.",
                )
            )
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and ast.unparse(n.func) == "re.compile" and n.args:
            expr = ast.unparse(n.args[0])
            match = re.match(r"""['"]\[['"]\s*\+\s*(\w+)\s*\+""", expr)
            if match and re.search(
                r"(?m)^" + re.escape(match[1]) + r"\s*=.*string\.punctuation", code
            ):
                issues.append(
                    finding(
                        n.lineno,
                        "Punctuation interpreted as regex syntax",
                        "Escape punctuation with re.escape before building a character class.",
                        "regex-class",
                        "Likely",
                        "Raw punctuation includes backslashes and brackets that change character class behavior.",
                        "Split input containing a literal backslash as well as an ordinary comma.",
                    )
                )
    return symbols, imports, issues


def inspect_file(path, code):
    if path.endswith(".py"):
        return python_info(code)
    r = subprocess.run(
        ["node", str(FRONT / "inspect.cjs"), path],
        input=code,
        text=True,
        capture_output=True,
        timeout=12,
    )
    if r.returncode:
        raise RuntimeError("TypeScript parser unavailable")
    obj = json.loads(r.stdout)
    extra = []
    for n, line in enumerate(code.splitlines(), 1):
        guard = re.search(r"return (\w+) !== null && !Array\.isArray\(\1\)", line)
        if guard and re.search(
            r"\+" + re.escape(guard[1]) + r"\b",
            " ".join(code.splitlines()[n - 1 : n + 2]),
        ):
            extra.append(
                finding(
                    n,
                    "Numeric coercion accepts booleans",
                    "Check for a number or string before numeric coercion.",
                    "numeric-coercion",
                    "Likely",
                    "Unary plus converts booleans to 0 or 1. A null and array check permits these values if this is a numeric validator.",
                    "Check true, false, zero and numeric strings.",
                )
            )

    return (
        obj["symbols"],
        obj["imports"],
        extra
        + [
            finding(
                d["line"],
                d["message"],
                "Check the indicated statement against the language syntax or declared types.",
                str(d["code"]),
                "Confirmed" if d["syntax"] else "Likely",
            )
            for d in obj["errors"]
        ],
    )


def link(files):
    """Only offer unique name matches as possible edges, never as observed calls."""
    names = defaultdict(list)
    for f in files:
        for s in f["symbols"]:
            names[(f["path"].endswith(".py"), s["name"])].append(
                [f["path"], s["line"], s["name"]]
            )
    for f in files:
        for s in f["symbols"]:
            s["targets"] = [
                names[key][0]
                for c in s["calls"]
                if len(names[key := (f["path"].endswith(".py"), c)]) == 1
                and c != s["name"]
            ]


def database_checks(files):
    """Find a live cursor crossing a commit in a SQLite-backed project."""
    import re

    adapters = []
    for f in files:
        if not f["path"].endswith(".py") or "aiosqlite" not in f["source"]:
            continue
        for s in f["symbols"]:
            if s["name"] == "execute":
                body = "\n".join(f["source"].splitlines()[s["line"] - 1 : s["end"]])
                if "lastrowid" in body and "fetch" not in body:
                    adapters.append((f["path"], s["line"]))
    for f in files:
        f["issues"] = [i for i in f["issues"] if i["rule"] != "sqlite-returning"]
        if (
            not f["path"].endswith(".py")
            or "RETURNING" not in f["source"].upper()
            or f["status"] != "Checked"
        ):
            continue
        if not adapters and "sqlite3.connect(" not in f["source"]:
            continue
        try:
            tree = ast.parse(f["source"])
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            for field, stmts in ast.iter_fields(node):
                if field not in ("body", "orelse", "finalbody") or not isinstance(
                    stmts, list
                ):
                    continue
                for assign, commit in zip(stmts, stmts[1:]):
                    if not isinstance(assign, ast.Assign) or not isinstance(
                        commit, ast.Expr
                    ):
                        continue
                    call = assign.value
                    if isinstance(call, ast.Await):
                        call = call.value
                    if (
                        not isinstance(call, ast.Call)
                        or not isinstance(call.func, ast.Attribute)
                        or call.func.attr != "execute"
                        or not call.args
                    ):
                        continue
                    sql = call.args[0]
                    if (
                        not isinstance(sql, ast.Constant)
                        or not isinstance(sql.value, str)
                        or not re.search(r"\bRETURNING\b", sql.value, re.I)
                    ):
                        continue
                    receiver = ast.unparse(call.func.value)
                    if ast.unparse(commit.value) not in (
                        receiver + ".commit()",
                        "await " + receiver + ".commit()",
                    ):
                        continue
                    evidence = ", ".join(f"{p}:{line}" for p, line in adapters)
                    f["issues"].append(
                        finding(
                            commit.lineno,
                            "Commit with a potentially unread SQLite result",
                            "Drain RETURNING rows and preserve the inserted ID before committing.",
                            "sqlite-returning",
                            "Likely",
                            f"Line {assign.lineno} retains the cursor. A returned row can leave the statement active at commit if SQLite is used. "
                            + ("Inspect adapter " + evidence if evidence else ""),
                            "Insert a row with RETURNING under SQLite and verify a second connection can read it after commit.",
                        )
                    )
                    if (
                        len(assign.targets) == 1
                        and isinstance(assign.targets[0], ast.Name)
                        and commit.lineno > assign.end_lineno
                    ):
                        cursor = assign.targets[0].id
                        prefix = "await " if isinstance(assign.value, ast.Await) else ""
                        f["issues"][-1]["patch"] = insert_diff(
                            f, commit.lineno, prefix + cursor + ".fetchall()"
                        )


def insert_diff(f, line, statement):
    """Only show suggestions that apply to the captured source and parse as Python."""
    import difflib

    before = f["source"].splitlines(keepends=True)
    after = before.copy()
    indentation = before[line - 1][
        : len(before[line - 1]) - len(before[line - 1].lstrip())
    ]
    after.insert(line - 1, indentation + statement + "\n")
    try:
        ast.parse("".join(after))
    except SyntaxError:
        return ""
    return "".join(
        difflib.unified_diff(before, after, "a/" + f["path"], "b/" + f["path"])
    )
