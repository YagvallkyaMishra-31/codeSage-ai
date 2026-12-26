import unittest
from app.studio import analyze, reason


def run(sources):
    files = []
    for path, code in sources.items():
        f = dict(path=path, source=code, status="Checked")
        f["symbols"], f["imports"], f["issues"] = analyze.inspect_file(path, code, f)
        files.append(f)
    analyze.database_checks(files)
    analyze.link(files)
    analyze.review(files)
    return {f["path"]: f for f in files}


def check(code):
    return [d["rule"] for d in run({"x.py": code})["x.py"]["issues"]]


class Detection(unittest.TestCase):
    def test_scope_and_signature(self):
        self.assertEqual(check("def f(x): pass\ndef g(f): f()"), [])
        self.assertEqual(check("def f(x): pass\nf=lambda: 1\nf()"), [])
        self.assertEqual(check("def f(a,/,b=2,*,c=3): pass\nf(1,c=7)"), [])
        self.assertEqual(check("def f(x,*,y):pass\nf(1)"), ["arity"])
        self.assertEqual(check("def f(x):pass\nf(z=1)"), ["arity"])
        self.assertEqual(check("def f(a): pass\nf(*[])"), [])

    def test_no_guessing_through_decorators(self):
        self.assertEqual(check("def d(f):return f\n@d\ndef f(x):pass\nf()"), [])

    def test_handled_exceptions(self):
        self.assertEqual(
            check("try:\n    1/0\nexcept ZeroDivisionError:\n    pass"), []
        )
        self.assertEqual(
            check("import pytest\nwith pytest.raises(TypeError):\n    list(None)"), []
        )
        self.assertEqual(check("if False:\n    1/0"), [])
        self.assertEqual(check("try:\n    1/0\nexcept KeyError:\n    pass"), ["zero"])

    def test_inferred_values(self):
        src = {
            "pkg/lib.py": "def load():return None\ndef count():return 0",
            "pkg/use.py": "from .lib import load, count as size\ndef process():\n    x=load()\n    return x.id\ndef average():return 5/size()",
        }
        files = run(src)
        self.assertEqual(
            [d["rule"] for d in files["pkg/use.py"]["issues"]],
            ["null-flow", "zero-flow"],
        )
        a = reason.diagnose(files, "pkg/use.py:3")
        self.assertTrue(any(r["path"] == "pkg/lib.py" for r in a["refs"]))
        src["pkg/use.py"] = (
            "from .lib import load\nx=load()\nif x is not None:\n    print(x.id)"
        )
        self.assertFalse(run(src)["pkg/use.py"]["issues"])

    def test_async(self):
        src = {
            "db.py": "async def read():return 2\nasync def stream():yield 1",
            "app.py": "import db\nasync def main():\n    db.read()\n    await db.read()\n    db.stream()",
        }
        self.assertEqual(
            [d["rule"] for d in run(src)["app.py"]["issues"]], ["unawaited"]
        )

    def test_api_contract(self):
        files = run(
            {
                "app.py": "from fastapi import FastAPI\napp=FastAPI()\n@app.post('/api/orders')\ndef create():pass",
                "client.js": "fetch('/api/orders')\nfetch('/api/orders',{method:'POST'})\nfetch('/api/orders',opts)\nfetch('/api/unknown')",
            }
        )
        matches = files["client.js"]["issues"]
        self.assertEqual([(i["rule"], i["line"]) for i in matches], [("api-method", 1)])
        self.assertEqual(matches[0]["related"][0]["line"], 3)

    def test_false_positive_guards(self):
        self.assertEqual(check("min = lambda _: 0\nmin([])"), [])
        self.assertEqual(check('a = [1,2][-2]\nb = "%s" % 0\nc = {**dict()}["x"]'), [])
        self.assertEqual(check("async def save():pass\nx=save()"), [])
        self.assertFalse(
            run(
                {
                    "x.js": "// return n !== null && !Array.isArray(n) && +n\nconst value=null?.x;"
                }
            )["x.js"]["issues"]
        )

    def test_sqlite_same_connection(self):
        setup = "import sqlite3\ndb=sqlite3.connect(':memory:')\n"
        self.assertNotIn(
            "sqlite-returning",
            check(
                setup
                + "cursor=other.execute('insert into t values (1) returning id')\nother.commit()"
            ),
        )
        self.assertIn(
            "sqlite-returning",
            check(
                setup
                + "cursor=db.execute('insert into t values (1) returning id')\ndb.commit()"
            ),
        )

    def test_dedup(self):
        self.assertEqual(check("1/0;1/0"), ["zero"])

    def test_parser_limit(self):
        f = run({"x.py": "type Pair = tuple[int,int]"})["x.py"]
        self.assertFalse(f["issues"])

    def test_syntax(self):
        self.assertEqual(check("def x(:"), ["syntax"])

    def test_standard_async(self):
        self.assertEqual(check("import asyncio as a\na.sleep(1)"), ["unawaited"])
        self.assertEqual(
            check("from asyncio import sleep as pause\nasync def f(): await pause(1)"),
            [],
        )
        self.assertEqual(check("import asyncio\ndef f(asyncio):asyncio.sleep(1)"), [])
        self.assertEqual(
            check("import asyncio\nasyncio.create_task(asyncio.sleep(1))"), []
        )

    def test_typed_dependency(self):
        client = "from .remote import Store as S\nclass Client:\n    def __init__(self, db: S):\n        self.store = db\n    async def send(self):\n        self.store.save()"
        sources = {
            "pkg/a.py": client,
            "pkg/remote.py": "class Store:\n    async def save(self): pass",
        }
        issues = run(sources)["pkg/a.py"]["issues"]
        self.assertEqual(issues[0]["related"][0]["line"], 2)
        sources["pkg/a.py"] = client.replace(
            "self.store.save()", "await self.store.save()"
        )
        self.assertFalse(run(sources)["pkg/a.py"]["issues"])
        sources["pkg/a.py"] = client.replace("db: S", "db")
        self.assertFalse(run(sources)["pkg/a.py"]["issues"])


class AsyncRepair(unittest.TestCase):
    def test_delay(self):
        from app.studio.patches import suggest, preview

        for imports, call, expected in [
            ("import asyncio as a", "a.sleep(1)", "await a.sleep(1)"),
            (
                "from time import sleep",
                "sleep(2)",
                "import asyncio\n    await asyncio.sleep(2)",
            ),
            ("import time, asyncio as a", "time.sleep(3)", "await a.sleep(3)"),
        ]:
            code = imports + "\nasync def f():\n    " + call + " # wait\n"
            self.assertIn(
                "unawaited" if call.startswith("a.") else "blocking-sleep", check(code)
            )
            files = {"a.py": code}
            edits, _ = suggest(
                files, dict(refs=[dict(path="a.py", line=3, kind="Trace frame")])
            )
            changed = preview(files, edits)[1]["a.py"]
            self.assertIn(expected + " # wait", changed)
            self.assertEqual(check(changed), [])

    def test_abstain(self):
        from app.studio.async_checks import delay_edit

        for code in [
            "def f():\n    time.sleep(1)",
            "async def f(time):\n    time.sleep(1)",
            "async def f():\n    time.sleep(1); other()",
            "async def f():\n    await asyncio.sleep(1)",
            "async def f():\n    def inner():\n        time.sleep(1)",
        ]:
            code = "import time, asyncio\n" + code
            self.assertIsNone(delay_edit(code, len(code.splitlines())))

    def test_multiline_delay(self):
        from app.studio.async_checks import delay_edit

        code = "import time, asyncio\nasync def f():\n    time.sleep(\n        30\n    ) # retry"
        self.assertEqual(delay_edit(code, 3), "    await asyncio.sleep(")
        self.assertIsNone(delay_edit(code.replace(" # retry", "; other()"), 3))


class ClosureTests(unittest.TestCase):
    def test_deferred_callbacks(self):
        self.assertIn(
            "B023",
            check("def build(items):\n    return [lambda: item for item in items]"),
        )
        self.assertNotIn(
            "B023",
            check(
                "def build(items):\n    return [lambda item=item: item for item in items]"
            ),
        )

    def test_immediate_callback(self):
        self.assertNotIn(
            "B023",
            check(
                "def f(groups):\n    for group in groups:\n        sorted(group, key=lambda x: x * len(group))"
            ),
        )
