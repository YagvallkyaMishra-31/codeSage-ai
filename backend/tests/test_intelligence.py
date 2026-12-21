import tempfile
import unittest
import io
import zipfile
from pathlib import Path
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from app.studio import reason, store, worker, api, agent, semantic


class Intelligence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = patch.object(store, "ROOT", Path(tmp.name))
        root.start()
        self.addCleanup(root.stop)
        store.init()
        self.client = TestClient(api.app)
        with store.db() as c:
            c.executemany(
                "insert into projects(name,sha) values(?,?)",
                [("a/r", "v1"), ("a/r", "v2")],
            )
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as f:
            f.writestr("root/mathlib.py", "def plus(a,b):\n    return a+b\n")
            f.writestr(
                "root/cli.py",
                "from mathlib import plus\ndef total():\n    return plus(1,2)\n",
            )
        worker.run(store.project(1), archive)
        worker.run(store.project(2), archive)

    def test_cache_restart_and_version(self):
        client = MagicMock()
        client.__enter__.return_value = client
        client.get.return_value.json.return_value = {
            "models": [dict(name="nomic-embed-text:latest", digest="first")]
        }
        calls = []

        def embed(_, inputs):
            calls.append(len(inputs))
            return [semantic.array("f", [1.0, 0.0]) for _ in inputs]

        with (
            patch.object(semantic.httpx, "Client", return_value=client),
            patch.object(semantic, "embed", side_effect=embed),
        ):
            for pid in (1, 1, 2, 1):
                if pid == 1 and len(calls) > 4:
                    client.get.return_value.json.return_value["models"][0]["digest"] = (
                        "next"
                    )
                semantic.similarity(
                    [("a.py", 1, "a", "source", [])],
                    "question",
                    reason.URL,
                    reason.redact,
                    pid,
                    [],
                )
                store.init()
        self.assertEqual(len(calls), 7)
        api.remove(1)
        with store.db() as c:
            self.assertEqual(c.execute("select count(*) from vectors").fetchone()[0], 1)

    def test_history_scope_and_followup(self):
        first = api.debug(api.Query(repo_id=1, error="plus", ask=True))
        follow = api.debug(
            api.Query(repo_id=1, error="what calls it?", parent=first["id"], ask=True)
        )
        self.assertEqual(api.history(1, follow["id"])["previous"], "plus")
        self.assertIn("cli.py", [r["path"] for r in follow["refs"]])
        with self.assertRaises(api.HTTPException):
            api.debug(api.Query(repo_id=2, error="follow", parent=first["id"]))
        api.forget(1, first["id"])
        self.assertNotIn("previous", api.history(1, follow["id"]))

    def test_untrusted_citation(self):
        with patch.object(reason.httpx, "post") as model:
            model.return_value.json.return_value = {"response": "Claim [99]"}
            a = api.debug(api.Query(repo_id=1, error="cli.py:3", ai=True))
            self.assertFalse(a["explanation"])
            self.assertIn("citation", a["warnings"][0])
            model.return_value.json.return_value = {"response": "Claim [1]"}
            self.assertEqual(
                api.debug(api.Query(repo_id=1, error="cli.py:3", ai=True))[
                    "explanation"
                ],
                "Claim [1]",
            )

    def test_fallback(self):
        with (
            patch.object(semantic, "similarity", side_effect=ValueError),
            patch.object(
                reason.httpx, "post", side_effect=reason.httpx.ConnectError("offline")
            ),
        ):
            a = api.debug(api.Query(repo_id=1, error="plus", ai=True, ask=True))
            self.assertEqual(a["refs"][0]["symbol"], "plus")
            self.assertEqual(len(a["warnings"]), 2)

    def test_relevant_static_evidence_beats_model(self):
        files = {
            "index.js": dict(
                source="function check(x) { return x }",
                path="index.js",
                symbols=[],
                issues=[
                    dict(
                        line=1,
                        title="Boolean coercion",
                        reason="Check conversion",
                        level="Likely",
                    )
                ],
            )
        }
        with (
            patch.object(semantic, "similarity", return_value={}),
            patch.object(reason.httpx, "post") as model,
        ):
            answer = reason.diagnose(
                files,
                "How does it handle booleans?",
                ask=True,
                ai=True,
                context=[dict(question="check", symbols=["check"])],
            )
            self.assertIn("Check conversion [1]", answer["explanation"])
            model.assert_not_called()

    def test_cited_structured_response(self):
        with patch.object(reason.httpx, "post") as model:
            model.return_value.json.return_value = {
                "response": '{"answer":"Adds values","sources":["1"]}'
            }
            a = api.debug(api.Query(repo_id=1, error="cli.py:3", ai=True))
            self.assertEqual(a["explanation"], "Adds values [1]")


class Agent(unittest.TestCase):
    def run_loop(self, state):
        initial = dict(
            state=state,
            image="fixed",
            before={"code": 1, "output": "AssertionError"},
            after={"code": 1, "output": "AssertionError"},
        )
        return agent.investigate(
            {"x.py": "a=0\n"},
            dict(cause="cause", question="failure", refs=[{"path": "x.py"}]),
            "python",
            "assert a",
            "",
            "old",
            initial,
        )

    def test_stop_without_baseline(self):
        with patch.object(agent, "suggest") as generator:
            self.assertEqual(self.run_loop("Inconclusive")["stop"], "Inconclusive")
            self.assertEqual(
                self.run_loop("Regression passed")["stop"], "Regression passed"
            )
            generator.assert_not_called()

    def test_duplicate_limit(self):
        edits = [dict(path="x.py", start=1, end=1, text="a=1")]
        with (
            patch.object(agent, "suggest", return_value=(edits, "")) as generator,
            patch.object(agent, "preview", return_value=("old", {})),
            patch.object(agent, "verify") as execute,
        ):
            result = self.run_loop("Patch failed")
            self.assertEqual(len(result["attempts"]), 3)
            self.assertEqual(generator.call_count, 2)
            execute.assert_not_called()

    def test_guard_against_changed_runtime(self):
        edits = [dict(path="x.py", start=1, end=1, text="a=1")]
        with (
            patch.object(agent, "suggest", return_value=(edits, "")),
            patch.object(agent, "verify", return_value=dict(image="other")),
        ):
            result = self.run_loop("Patch failed")
            self.assertNotIn("winner", result)
            self.assertIn("Baseline changed", result["stop"])
