"""Conservative Python checks. Inspect syntax and primitive literals only."""

import ast
import inspect
import re
from collections import defaultdict
from .analyze import finding
from .trace import locate

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
UNKNOWN = object()


def literal(n):
    if isinstance(n, ast.Constant):
        return n.value
    if (
        isinstance(n, ast.UnaryOp)
        and isinstance(n.op, ast.USub)
        and isinstance(n.operand, ast.Constant)
        and type(n.operand.value) in (int, float)
    ):
        return -n.operand.value
    return UNKNOWN


def bound_names(tree):
    names = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            names.add(n.id)
        elif isinstance(n, ast.arg):
            names.add(n.arg)
        elif isinstance(n, ast.alias):
            names.add(n.asname or n.name.split(".")[0])
        elif isinstance(n, (*FUNCTIONS, ast.ClassDef)):
            names.add(n.name)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            names.add(n.name)
    return names


def caught(parent, node, error):
    """Don't count a failure explicitly expected by a test or handled locally."""
    while node in parent:
        child, node = node, parent[node]
        if isinstance(node, FUNCTIONS):
            break
        if isinstance(node, ast.If) and isinstance(node.test, ast.Constant):
            if child in (node.orelse if node.test.value else node.body):
                return "Unreachable branch"
        if (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Name)
            and node.test.id == "TYPE_CHECKING"
            and child in node.body
        ):
            return "Type-only branch"
        if isinstance(node, ast.Try) and child in node.body:
            for handler in node.handlers:
                if handler.type and any(
                    isinstance(t, ast.Name) and t.id == error
                    for t in ast.walk(handler.type)
                ):
                    return "Exception explicitly handled"
        if isinstance(node, ast.With):
            for item in node.items:
                ctx = item.context_expr
                if (
                    isinstance(ctx, ast.Call)
                    and ast.unparse(ctx.func).split(".")[-1]
                    in ("raises", "assertRaises", "assertRaisesRegex", "suppress")
                    and any(
                        isinstance(t, ast.Name)
                        and t.id in (error, "Exception", "BaseException")
                        for t in ast.walk(ctx)
                    )
                ):
                    return "Expected exception"
        if isinstance(node, ast.BoolOp):
            for val in node.values:
                if val is child:
                    break
                if isinstance(val, ast.Constant) and bool(val.value) == isinstance(
                    node.op, ast.Or
                ):
                    return "Short-circuited expression"
    return None


def exception(issue):
    return {
        "zero": "ZeroDivisionError",
        "F821": "NameError",
        "F823": "UnboundLocalError",
        "missing-key": "KeyError",
        "index-range": "IndexError",
        "invalid-int": "ValueError",
        "empty-reduction": "ValueError",
        "null-access": "AttributeError",
        "missing-method": "AttributeError",
    }.get(issue["rule"], "TypeError")


def local(tree, issues):
    from .async_checks import delays, stdlib

    for stmt, module, _ in delays(tree):
        if module == "time":
            issues.append(
                finding(
                    stmt.lineno,
                    "Blocking sleep in async code",
                    "Use await asyncio.sleep for a cooperative delay.",
                    "blocking-sleep",
                    reason="time.sleep blocks the event loop thread and delays other tasks.",
                    test="Check that another task runs during the delay.",
                )
            )

    issues.extend(stdlib(tree))
    names = bound_names(tree)
    parent = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    byline = defaultdict(list)
    for n in ast.walk(tree):
        if hasattr(n, "lineno"):
            byline[n.lineno].append(n)

        def emit(rule, title, fix, why):
            issues.append(
                finding(
                    n.lineno,
                    title,
                    fix,
                    rule,
                    reason=why,
                    test=f"Exercise line {n.lineno} with the failing input and check the intended result.",
                )
            )

        if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load):
            obj = n.value
            key = literal(n.slice)
            value = literal(obj)
            if value is None:
                emit(
                    "null-index",
                    "None cannot be indexed",
                    "Handle missing values before indexing.",
                    "The indexed expression is always None.",
                )
            if isinstance(obj, ast.Dict) and key is not UNKNOWN:
                keys = [literal(k) for k in obj.keys]
                if UNKNOWN not in keys and key not in keys:
                    emit(
                        "missing-key",
                        "Key absent from literal mapping",
                        "Use a declared key or handle the missing value.",
                        "The key is absent and the dictionary has no dynamic keys or expansions.",
                    )
            size = None
            if isinstance(obj, (ast.List, ast.Tuple)) and not any(
                isinstance(e, ast.Starred) for e in obj.elts
            ):
                size = len(obj.elts)
            if isinstance(value, (str, bytes)):
                size = len(value)
            if type(key) is int and size is not None and not -size <= key < size:
                emit(
                    "index-range",
                    "Index outside sequence",
                    "Check the length or correct the index.",
                    f"Index {key} cannot address a sequence of length {size}.",
                )
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load):
            obj = literal(n.value)
            if (
                obj is not UNKNOWN
                and not hasattr(type(obj), n.attr)
                and not hasattr(obj, n.attr)
            ):
                emit(
                    "null-access" if obj is None else "missing-method",
                    f"{type(obj).__name__} has no attribute {n.attr}",
                    "Check the receiver and attribute name.",
                    "The receiver is a built-in literal whose type does not provide this attribute.",
                )
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod):
            fmt = literal(n.left)
            if (
                isinstance(fmt, str)
                and re.fullmatch(r"[^%]*%[diouxXeEfFgG][^%]*", fmt)
                and isinstance(literal(n.right), (str, bytes))
            ):
                emit(
                    "format-type",
                    "Numeric format received text",
                    "Use a string placeholder or convert the input.",
                    "A numeric percent placeholder requires a number.",
                )
        if (
            not isinstance(n, ast.Call)
            or not isinstance(n.func, ast.Name)
            or n.func.id in names
            or len(n.args) != 1
        ):
            continue
        name = n.func.id
        arg = n.args[0]
        v = literal(arg)
        if (
            name in ("min", "max")
            and isinstance(arg, (ast.Tuple, ast.List, ast.Set))
            and not arg.elts
            and not any(k.arg in ("default", None) for k in n.keywords)
        ):
            emit(
                "empty-reduction",
                f"{name} has no elements",
                "Supply a default or check for empty input.",
                "The iterable is empty and no default was supplied.",
            )
        if (
            name == "int"
            and isinstance(v, (str, bytes))
            and len(v) < 128
            and not n.keywords
        ):
            try:
                int(v)
            except ValueError:
                emit(
                    "invalid-int",
                    "Invalid base-ten integer",
                    "Validate the input or specify the intended base.",
                    "The literal cannot be parsed as a base-ten integer.",
                )
        if name in ("dict", "tuple", "list", "set", "sorted", "sum", "iter") and (
            v is None or isinstance(v, (int, float, complex))
        ):
            emit(
                "invalid-" + name,
                f"{name} expects an iterable",
                "Pass an iterable instead of a scalar.",
                f"The supplied {type(v).__name__} value cannot be iterated.",
            )
    selected = []
    for issue in issues:
        nodes = byline[issue["line"]]
        if nodes and all(caught(parent, n, exception(issue)) for n in nodes):
            continue
        selected.append(issue)
    return selected


def signature(fn):
    P = inspect.Parameter
    args = fn.args
    params = []
    pos = args.posonlyargs + args.args
    for i, arg in enumerate(pos):
        params.append(
            P(
                arg.arg,
                P.POSITIONAL_ONLY
                if i < len(args.posonlyargs)
                else P.POSITIONAL_OR_KEYWORD,
                default=None if i >= len(pos) - len(args.defaults) else P.empty,
            )
        )
    if args.vararg:
        params.append(P(args.vararg.arg, P.VAR_POSITIONAL))
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        params.append(
            P(arg.arg, P.KEYWORD_ONLY, default=P.empty if default is None else None)
        )
    if args.kwarg:
        params.append(P(args.kwarg.arg, P.VAR_KEYWORD))
    return inspect.Signature(params)


def definitions(tree):
    out = {}
    duplicate = set()
    for n in tree.body:
        if isinstance(n, FUNCTIONS) and not n.decorator_list:
            if n.name in out:
                duplicate.add(n.name)
            out[n.name] = n
        else:
            duplicate.update(
                bound_names(n)
                if not isinstance(n, (*FUNCTIONS, ast.ClassDef))
                else {n.name}
            )
    return {k: v for k, v in out.items() if k not in duplicate}


def direct_return(fn):
    body = fn.body
    if (
        len(body) > 1
        and isinstance(body[0], ast.Expr)
        and isinstance(literal(body[0].value), str)
    ):
        body = body[1:]
    if len(body) == 1 and isinstance(body[0], ast.Return):
        return None if body[0].value is None else literal(body[0].value)
    return UNKNOWN


def calls(tree, bindings, path):
    """Check only unambiguous function calls, never execute a signature or default."""
    result = []
    parent = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    scopes = {}
    generators = set()
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call) or not isinstance(
            call.func, (ast.Name, ast.Attribute)
        ):
            continue
        name = ast.unparse(call.func)
        if name not in bindings:
            continue
        target, fn = bindings[name]
        scope = parent[call]
        while not isinstance(
            scope,
            (
                *FUNCTIONS,
                ast.Module,
                ast.Lambda,
                ast.ClassDef,
                ast.ListComp,
                ast.SetComp,
                ast.GeneratorExp,
                ast.DictComp,
            ),
        ):
            scope = parent[scope]
        if not isinstance(scope, (*FUNCTIONS, ast.Module)):
            continue
        if isinstance(scope, FUNCTIONS):
            if scope not in scopes:
                scopes[scope] = bound_names(scope) - {scope.name}
            if name.split(".")[0] in scopes[scope]:
                continue

        def emit(rule, title, fix, reason, error):
            if caught(parent, call, error):
                return
            issue = finding(
                call.lineno,
                title,
                fix,
                rule,
                reason=reason,
                test=f"Call {name} from this branch and assert the expected return value.",
            )
            issue["related"] = [dict(path=target, line=fn.lineno, symbol=fn.name)]
            result.append(issue)

        if not any(isinstance(a, ast.Starred) for a in call.args) and all(
            k.arg for k in call.keywords
        ):
            try:
                signature(fn).bind(
                    *[None for _ in call.args], **{k.arg: None for k in call.keywords}
                )
            except (TypeError, ValueError) as exc:
                emit(
                    "arity",
                    f"Argument mismatch calling {name}",
                    "Align arguments with the linked definition.",
                    str(exc),
                    "TypeError",
                )
                continue
        owner = parent[call]
        if isinstance(fn, ast.AsyncFunctionDef):
            if fn not in generators and any(
                isinstance(x, ast.Yield) for x in ast.walk(fn)
            ):
                generators.add(fn)
            if fn not in generators and isinstance(owner, ast.Expr):
                emit(
                    "unawaited",
                    f"Discarded coroutine from {name}",
                    "Await the call inside an async function or schedule it explicitly.",
                    "Calling an async function constructs a coroutine. This statement discards it without scheduling it.",
                    "RuntimeWarning",
                )
            continue
        value = direct_return(fn)
        if value is UNKNOWN:
            continue
        uses = [owner]
        if (
            isinstance(owner, ast.Assign)
            and len(owner.targets) == 1
            and isinstance(owner.targets[0], ast.Name)
        ):
            var = owner.targets[0].id
            # Only follow the next statement. Do not guess through branches or reassignments.
            block = parent[owner]
            for body in (getattr(block, "body", []), getattr(block, "orelse", [])):
                if not isinstance(body, list) or owner not in body:
                    continue
                for stmt in body[body.index(owner) + 1 : body.index(owner) + 2]:
                    if not isinstance(stmt, (ast.Assign, ast.Expr, ast.Return)):
                        continue
                    x = stmt.value
                    if isinstance(x, ast.Call):
                        x = x.func
                    if (
                        isinstance(x, (ast.Attribute, ast.Subscript))
                        and isinstance(x.value, ast.Name)
                        and x.value.id == var
                    ):
                        uses.append(x)
                    if (
                        isinstance(x, ast.BinOp)
                        and isinstance(x.right, ast.Name)
                        and x.right.id == var
                    ):
                        uses.append(x)
        for use in uses:
            if (
                value is None
                and isinstance(use, (ast.Attribute, ast.Subscript))
                and (use.value is call or use is not owner)
            ):
                emit(
                    "null-flow",
                    f"{name} returns None before access",
                    "Handle the missing result before using it.",
                    f"The only return is None. Line {use.lineno} dereferences it.",
                    "AttributeError" if isinstance(use, ast.Attribute) else "TypeError",
                )
            if (
                type(value) in (float, int)
                and value == 0
                and isinstance(use, ast.BinOp)
                and isinstance(use.op, (ast.Div, ast.FloorDiv))
                and (use.right is call or use is not owner)
            ):
                emit(
                    "zero-flow",
                    f"{name} returns a zero divisor",
                    "Handle a zero result before division.",
                    f"The only return is zero and line {use.lineno} divides by it.",
                    "ZeroDivisionError",
                )
    return result


def contracts(path, tree):
    """Direct FastAPI/Flask application decorators with literal paths only."""
    constructors = {
        a.asname or a.name
        for stmt in tree.body
        if isinstance(stmt, ast.ImportFrom) and stmt.module in ("fastapi", "flask")
        for a in stmt.names
        if a.name in ("FastAPI", "Flask")
    }
    apps = {
        n.targets[0].id
        for n in tree.body
        if isinstance(n, ast.Assign)
        and len(n.targets) == 1
        and isinstance(n.targets[0], ast.Name)
        and isinstance(n.value, ast.Call)
        and isinstance(n.value.func, ast.Name)
        and n.value.func.id in constructors
    }
    for n in tree.body:
        if not isinstance(n, FUNCTIONS):
            continue
        for deco in n.decorator_list:
            if (
                not isinstance(deco, ast.Call)
                or not isinstance(deco.func, ast.Attribute)
                or not isinstance(deco.func.value, ast.Name)
                or deco.func.value.id not in apps
                or not deco.args
            ):
                continue
            url = literal(deco.args[0])
            method = deco.func.attr.upper()
            if (
                isinstance(url, str)
                and url.startswith("/api/")
                and not re.search("[{<]", url)
                and method in ("GET", "POST", "PUT", "DELETE", "PATCH")
            ):
                yield url, method, dict(path=path, line=deco.lineno, symbol=n.name)


def cross_file(files):
    from .async_checks import typed_receivers

    trees = {}
    exports = {}
    routes = defaultdict(list)
    sources = {f["path"]: f for f in files if f["status"] == "Checked"}
    for path, f in sources.items():
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(f["source"])
        except (SyntaxError, ValueError, RecursionError):
            continue
        trees[path] = tree
        exports[path] = definitions(tree)
        for url, method, ref in contracts(path, tree):
            routes[url].append((method, ref))
    for path, tree in trees.items():
        bindings = {}
        conflicts = set()
        for stmt in tree.body:
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                for alias in stmt.names:
                    module = (
                        "." * stmt.level + (stmt.module or "")
                        if isinstance(stmt, ast.ImportFrom)
                        else alias.name
                    )
                    resolved = locate(trees, path, module)
                    if not resolved:
                        continue
                    for name, fn in exports[resolved].items():
                        if isinstance(stmt, ast.ImportFrom) and name != alias.name:
                            continue
                        key = alias.asname or alias.name
                        if isinstance(stmt, ast.Import):
                            key += "." + name
                        if key in bindings:
                            conflicts.add(key)
                        bindings[key] = (resolved, fn)
            else:
                conflicts.update(
                    {stmt.name}
                    if isinstance(stmt, (*FUNCTIONS, ast.ClassDef))
                    else bound_names(stmt)
                )
        valid = {
            key: value
            for key, value in bindings.items()
            if key not in conflicts and key.split(".")[0] not in conflicts
        }
        sources[path]["issues"].extend(calls(tree, valid, path))
        sources[path]["issues"].extend(typed_receivers(tree, path, trees))
    for path, f in sources.items():
        for req in f.get("requests", []):
            options = routes.get(req["url"], [])
            if len(options) != 1 or options[0][0] == req["method"]:
                continue
            method, ref = options[0]
            issue = finding(
                req["line"],
                f"HTTP method mismatch on {req['url']}",
                "Check the server route and update the client method or handler.",
                "api-method",
                reason=f"The client uses {req['method']}. The only matching literal route declares {method}. Verify proxy routing before changing it.",
                test="Exercise the exact URL and method in an integration test.",
            )
            issue["related"] = [ref]
            f["issues"].append(issue)
