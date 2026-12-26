import io
import tempfile
import zipfile
import unittest
import asyncio
import os
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.studio import store, worker, reason, api


def fixture(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for path, source in files.items():
            archive.writestr("revision/" + path, source)
    return out


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = patch.object(store, "ROOT", Path(tmp.name))
        root.start()
        self.addCleanup(root.stop)
        store.init()
        self.client = TestClient(api.app)

    def scan(self, files):
        with store.db() as c:
            pid = c.execute(
                "insert into projects(name,sha) values('owner/repo',lower(hex(randomblob(8))))"
            ).lastrowid
        worker.run(store.project(pid), fixture(files))
        return api.details(pid)

    def test_change_review(self):
        a = self.scan(
            {"app.py": "import asyncio\nasync def run():\n    await asyncio.sleep(1)\n"}
        )
        b = self.scan({"app.py": "import time\nasync def run():\n    time.sleep(1)\n"})
        payload = dict(head=b["id"], base=a["id"], suggest=True)
        r = self.client.post("/api/review", json=payload).json()
        self.assertIn("await asyncio.sleep", r["introduced"][0]["unverified_diff"])
        self.assertEqual(r["tests"], [])
        self.assertEqual(r["decision"], "Review required")
        with patch("app.studio.review_cli.check", side_effect=ValueError):
            r = self.client.post(
                "/api/review", json=dict(payload, script="assert False")
            ).json()
            self.assertEqual(r["tests"][0]["state"], "inconclusive")
        with store.db() as c:
            c.execute(
                "update projects set name='different/repo' where id=?", (b["id"],)
            )
        self.assertEqual(self.client.post("/api/review", json=payload).status_code, 422)

    def test_inventory_restart_and_isolation(self):
        p = self.scan(
            {
                "src/api.py": "\n" * 500 + "def compute(x):\n    return x / 0",
                "README.md": "notes",
                ".env": "token",
                "skip.go": "package main",
            }
        )
        self.assertEqual(p["state"], "Ready")
        self.assertEqual(len(p["files"]), 4)
        self.assertEqual(api.source(p["id"], ".env")["source"], "")
        q = self.scan({"src/api.py": "def compute(x):\n    return x / 2"})
        self.assertFalse(q["files"][0]["issues"])
        body = {
            "repo_id": p["id"],
            "error": 'File "/root/src/api.py", line 502\nZeroDivisionError\ntoken=sensitive',
        }
        a = self.client.post("/api/debug/analyze", json=body).json()
        self.assertEqual(a["refs"][0]["symbol"], "compute")
        self.assertIn("zero", a["fix"])
        self.assertNotIn("sensitive", a["question"])
        store.init()
        self.assertEqual(api.history(p["id"], a["id"]), a)
        self.assertEqual(
            self.client.get(f"/api/projects/{q['id']}/history/{a['id']}").status_code,
            404,
        )
        api.remove(p["id"])
        self.assertEqual(len(api.projects()), 1)

    def test_stale_and_ambiguous(self):
        files = {
            p: dict(path=p, source="pass", symbols=[], issues=[])
            for p in ("a/x.py", "b/x.py")
        }
        for frame in ("x.py:1", "a/x.py:400", "lib/z.py:1"):
            result = reason.diagnose(files, frame)
            self.assertFalse(result["refs"])
            self.assertTrue(result["warnings"])

    def test_js_and_python(self):
        p = self.scan(
            {
                "web/index.ts": "export function greet(){ return helper() }",
                "web/bad.js": "const = 1",
                "lib.py": "def helper():\n    return missing_name",
            }
        )
        files = {f["path"]: f for f in p["files"]}
        self.assertEqual(files["lib.py"]["issues"][0]["rule"], "F821")
        self.assertEqual(files["web/bad.js"]["issues"][0]["level"], "Confirmed")
        self.assertEqual(files["web/index.ts"]["symbols"][0]["name"], "greet")

    def test_call_signatures(self):
        p = self.scan(
            {
                "bad.ts": "function square(n:number){ return n*n }\nsquare('abc')",
                "bad.py": "def square(n): return n*n\nsquare()",
            }
        )
        self.assertEqual(
            [f["issues"][0]["rule"] for f in p["files"]], ["arity", "2345"]
        )

    def test_jsx_key_is_framework_metadata(self):
        p = self.scan(
            {
                "view.jsx": 'function Card({name}){return <p>{name}</p>}\nconst el=<Card key="a" name="test" />'
            }
        )
        self.assertEqual(p["files"][0]["issues"], [])
        self.assertEqual(p["state"], "Ready")

    def test_recovery(self):
        with store.db() as c:
            c.execute("insert into projects(state) values('Checking')")
        store.init()
        self.assertEqual(api.projects()[0]["state"], "Queued")

    def test_offline(self):
        files = {"a.py": dict(path="a.py", source="x = 1", symbols=[], issues=[])}
        with patch("httpx.post", side_effect=reason.httpx.ConnectError("offline")):
            a = reason.diagnose(files, "a.py:1", ai=True)
            self.assertEqual(a["title"], "Trace mapped")
            self.assertTrue(a["warnings"])

    def test_sqlite_rule_and_twin(self):
        code = """import sqlite3
db = sqlite3.connect(':memory:')
cursor = db.execute('insert into t(x) values(1) returning id')
db.commit()
"""
        f = self.scan({"main.py": code})["files"][0]
        self.assertIn("+cursor.fetchall()", f["issues"][0]["patch"])
        fixed = code.replace("db.commit()", "cursor.fetchall()\ndb.commit()")
        self.assertFalse(self.scan({"main.py": fixed})["files"][0]["issues"])

    def test_invalid_urls(self):
        for url in [
            "file:///root",
            "https://github.com/a/b/../../x",
            "https://example.com/a/b",
        ]:
            self.assertEqual(
                self.client.post(
                    "/api/repository/connect", json={"repo_url": url}
                ).status_code,
                400,
            )

    def test_returning(self):
        import aiosqlite

        with patch.dict(os.environ, {"DATABASE_URL": ""}):
            from app.database.db import SQLiteConnectionWrapper

        async def exercise():
            async with aiosqlite.connect(":memory:") as conn:
                c = SQLiteConnectionWrapper(conn)
                for table in ["repositories", "file_metadata"]:
                    await c.execute(f"create table {table}(id integer primary key)")
                    cursor = await c.execute(
                        f"insert into {table} default values returning id"
                    )
                    await c.commit()
                    self.assertEqual(cursor.lastrowid, 1)

        asyncio.run(exercise())
