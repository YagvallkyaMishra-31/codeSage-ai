"""Unscheduled calls with import evidence or an explicit constructor type."""

import ast
from collections import Counter
from .analyze import finding
from .trace import locate

COROUTINES = frozenset(
    (
        "sleep",
        "wait",
        "wait_for",
        "to_thread",
        "open_connection",
        "open_unix_connection",
        "start_server",
        "start_unix_server",
        "create_subprocess_exec",
        "create_subprocess_shell",
    )
)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def discarded(line, name, source, related=None):
    issue = finding(
        line,
        f"Discarded coroutine from {name}",
        "Await the coroutine or explicitly schedule the work.",
        "unawaited",
        reason=f"{source} The return value is discarded without awaiting or scheduling it.",
        test="Run the caller and check the expected side effect before it returns.",
    )
    if related:
        issue["related"] = [related]
    return issue


def bindings(tree):
    """Count possible rebindings across scopes, preferring abstention on ambiguity."""
    counts = Counter()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            counts[n.id] += 1
        elif isinstance(n, ast.arg):
            counts[n.arg] += 1
        elif isinstance(n, ast.alias):
            counts[n.asname or n.name.split(".")[0]] += 1
        elif isinstance(n, (*FUNCTIONS, ast.ClassDef)):
            counts[n.name] += 1
    return counts


def stdlib(tree):
    names = {}
    counts = bindings(tree)
    for n in tree.body:
        if isinstance(n, ast.Import):
            for item in n.names:
                if item.name == "asyncio" and counts[item.asname or item.name] == 1:
                    names.update(
                        {(item.asname or item.name) + "." + m: m for m in COROUTINES}
                    )
        elif isinstance(n, ast.ImportFrom) and n.module == "asyncio" and not n.level:
            for item in n.names:
                if item.name in COROUTINES and counts[item.asname or item.name] == 1:
                    names[item.asname or item.name] = item.name
    if not names:
        return
    for stmt in ast.walk(tree):
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            ref = ast.unparse(stmt.value.func)
            if ref in names:
                yield discarded(
                    stmt.lineno, ref, f"asyncio.{names[ref]} returns a coroutine."
                )


def typed_receivers(tree, path, trees):
    """Track a unique self.field = parameter whose annotation resolves to source."""
    imports = {}
    counts = bindings(tree)
    for n in tree.body:
        if isinstance(n, ast.ImportFrom):
            mod = locate(trees, path, "." * n.level + (n.module or ""))
            if not mod:
                continue
            for item in n.names:
                if counts[item.asname or item.name] == 1:
                    imports[item.asname or item.name] = (mod, item.name)
    if not imports:
        return
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef):
            continue
        methods = [n for n in cls.body if isinstance(n, FUNCTIONS)]
        ctor = [n for n in methods if n.name == "__init__"]
        if len(ctor) != 1:
            continue
        init = ctor[0]
        params = {
            a.arg: imports[a.annotation.id]
            for a in [*init.args.args, *init.args.kwonlyargs]
            if isinstance(a.annotation, ast.Name) and a.annotation.id in imports
        }
        if not params:
            continue
        writes = Counter(
            ast.unparse(n)
            for n in ast.walk(cls)
            if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del))
        )
        targets = {}
        for stmt in init.body:
            if not (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.value, ast.Name)
                and stmt.value.id in params
            ):
                continue
            obj = ast.unparse(stmt.targets[0])
            if not obj.startswith("self.") or writes[obj] != 1:
                continue
            mod, typename = params[stmt.value.id]
            definitions = [
                n
                for n in trees[mod].body
                if isinstance(n, ast.ClassDef) and n.name == typename
            ]
            if len(definitions) != 1:
                continue
            members = definitions[0].body
            unique = Counter(n.name for n in members if isinstance(n, FUNCTIONS))
            for member in members:
                if (
                    not isinstance(member, ast.AsyncFunctionDef)
                    or member.decorator_list
                    or unique[member.name] != 1
                ):
                    continue
                if any(isinstance(n, ast.Yield) for n in ast.walk(member)):
                    continue
                targets[obj + "." + member.name] = (typename, mod, member)
        if not targets:
            continue
        for method in methods:
            if not method.args.args or method.args.args[0].arg != "self":
                continue
            for stmt in method.body:
                if not isinstance(stmt, ast.Expr) or not isinstance(
                    stmt.value, ast.Call
                ):
                    continue
                name = ast.unparse(stmt.value.func)
                if name not in targets:
                    continue
                typename, mod, member = targets[name]
                yield discarded(
                    stmt.lineno,
                    name,
                    f"The constructor annotation resolves to {typename}.{member.name}, an async method.",
                    dict(path=mod, line=member.lineno, symbol=member.name),
                )


def delays(tree):
    """Yield direct sleep calls in async bodies, excluding nested sync scopes."""
    counts = bindings(tree)
    targets = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for item in node.names:
                name = item.asname or item.name
                if item.name in ("asyncio", "time") and counts[name] == 1:
                    targets[name + ".sleep"] = item.name
        if (
            isinstance(node, ast.ImportFrom)
            and not node.level
            and node.module in ("asyncio", "time")
        ):
            for item in node.names:
                name = item.asname or item.name
                if item.name == "sleep" and counts[name] == 1:
                    targets[name] = node.module
    if not targets:
        return
    parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    for stmt in ast.walk(tree):
        if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
            continue
        call = stmt.value
        name = ast.unparse(call.func)
        if (
            name not in targets
            or len(call.args) != 1
            or call.keywords
            or isinstance(call.args[0], ast.Starred)
        ):
            continue
        owner = parents[stmt]
        while owner in parents and not isinstance(owner, (*FUNCTIONS, ast.ClassDef)):
            owner = parents[owner]
        if isinstance(owner, ast.AsyncFunctionDef):
            yield (
                stmt,
                targets[name],
                next((k for k, v in targets.items() if v == "asyncio"), None),
            )


def delay_edit(source, number):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    line = source.splitlines()[number - 1]
    for stmt, module, target in delays(tree):
        if stmt.lineno != number or stmt.value.func.end_lineno != number:
            continue
        indent = line[: len(line) - len(line.lstrip())]
        if stmt.col_offset != len(indent) or source.splitlines()[
            stmt.end_lineno - 1
        ].encode()[stmt.end_col_offset :].strip()[:1] not in (b"", b"#"):
            continue
        if module == "asyncio":
            return indent + "await " + line.lstrip()
        prefix = ""
        if not target:
            if (
                any(
                    isinstance(n, ast.Name) and n.id == "asyncio"
                    for n in ast.walk(tree)
                )
                or bindings(tree)["asyncio"]
            ):
                return None
            prefix = indent + "import asyncio\n"
            target = "asyncio.sleep"
        suffix = line.encode()[stmt.value.func.end_col_offset :].decode()
        return prefix + indent + "await " + target + suffix
