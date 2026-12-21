"""Resolve imported call sites against one snapshot. Ambiguous edges stay unresolved."""

import ast
import posixpath as path
import re
from .analyze import JS


def unique(items):
    return items[0] if len(items) == 1 else None


def locate(files, caller, module):
    if caller.endswith(".py"):
        dots = len(module) - len(module.lstrip("."))
        base = module[dots:].replace(".", "/")
        if dots:
            base = path.normpath(
                path.join(path.dirname(caller), "../" * (dots - 1), base)
            )
        options = [base + ".py", base + "/__init__.py"]
        return unique(
            [
                p
                for p in files
                if p in options
                or (not dots and any(p.endswith("/" + x) for x in options))
            ]
        )
    if not module.startswith("."):
        return None
    base = path.normpath(path.join(path.dirname(caller), module))
    if base in files:
        return base
    return unique(
        [p for ext in JS for p in (base + ext, base + "/index" + ext) if p in files]
    )


def py_calls(source, line):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return
    imports = {}
    for n in tree.body:
        if isinstance(n, ast.ImportFrom):
            for alias in n.names:
                imports[alias.asname or alias.name] = (
                    "." * n.level + (n.module or ""),
                    alias.name,
                )
        if isinstance(n, ast.Import):
            for alias in n.names:
                imports[alias.asname or alias.name] = (alias.name, None)
    scope = min(
        (
            n
            for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and n.lineno <= line <= n.end_lineno
        ),
        key=lambda n: n.end_lineno - n.lineno,
        default=tree,
    )
    nodes = [n for n in ast.walk(scope) if getattr(n, "lineno", line) <= line]
    used = {n.id for n in nodes if isinstance(n, ast.Name) and n.lineno == line}
    relevant = {line}
    for n in sorted(nodes, key=lambda n: -getattr(n, "lineno", 0)):
        if isinstance(n, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in used for t in n.targets
        ):
            relevant.add(n.lineno)
            used.update(t.id for t in ast.walk(n.value) if isinstance(t, ast.Name))
    for call in nodes:
        if not isinstance(call, ast.Call) or call.lineno not in relevant:
            continue
        name = ast.unparse(call.func)
        if name in imports:
            mod, symbol = imports[name]
            if symbol:
                yield mod, symbol, call.lineno
        elif "." in name:
            obj, member = name.rsplit(".", 1)
            if obj in imports:
                mod, symbol = imports[obj]
                yield (
                    mod
                    + (("" if mod.endswith(".") else ".") + symbol if symbol else ""),
                    member,
                    call.lineno,
                )
        else:
            yield None, name, call.lineno


def js_calls(source, line):
    lines = source.splitlines()
    relevant = [(line, lines[line - 1])]
    for i in range(line - 2, max(-1, line - 40), -1):
        binding = re.search(r"\b(?:let|var|const)\s+(\w+)\s*=", lines[i])
        if binding and any(
            re.search(r"\b" + re.escape(binding[1]) + r"\b", text)
            for _, text in relevant
        ):
            relevant.append((i + 1, lines[i]))
    for m in re.finditer(
        r"""import\s+([^;'"\n]+?)\s+from\s+['"]([^'"]+)['"]|(?:const|let|var)\s+([\w$]+|\{[^}]+\})\s*=\s*require\(['"]([^'"]+)['"]\)""",
        source,
    ):
        names, mod = m[1] or m[3], m[2] or m[4]
        for part in names.strip("{} ").split(","):
            pair = re.split(r"\s+as\s+|\s*:\s*", part.strip())
            for at, current in relevant:
                called = re.search(
                    r"\b" + re.escape(pair[-1]) + r"(?:\.(\w+))?\s*\(", current
                )
                if called:
                    yield mod, called[1] or pair[0], at


def expand(files, refs, add):
    """Bounded backward slice through assignments and return expressions."""
    queue = [(r["path"], r["line"], 0) for r in refs[:4]]
    seen = set()
    edges = []
    while queue and len(seen) < 20 and len(refs) < 16:
        caller, line, depth = queue.pop(0)
        if (caller, line) in seen or depth >= 4:
            continue
        seen.add((caller, line))
        source = files[caller]["source"]
        fn = py_calls if caller.endswith(".py") else js_calls
        for mod, name, at in fn(source, line):
            if len(refs) >= 16:
                break
            target = locate(files, caller, mod) if mod else caller
            if not target:
                continue
            syms = files[target]["symbols"]
            sym = unique([s for s in syms if s["name"] == name])
            if not sym:
                continue
            dest = sym["line"]
            edge = dict(caller=caller, line=at, target=target, start=dest, name=name)
            if edge in edges:
                continue
            edges.append(edge)
            if at != line:
                add(files[caller], at, "Value assignment")
            add(
                files[target],
                dest,
                "Imported definition" if mod else "Local definition",
            )
            for idx, text in enumerate(
                files[target]["source"].splitlines()[dest - 1 : sym["end"]], dest
            ):
                if len(refs) >= 16:
                    break
                if re.search(r"\breturn\b", text):
                    add(files[target], idx, "Possible return")
                    queue.append((target, idx, depth + 1))
            if len(edges) >= 8:
                return edges
    return edges
