import unittest
from unittest.mock import patch
from app.studio import behavior, publish, review_mcp


class Integrations(unittest.TestCase):
    def test_tools(self):
        listed = review_mcp.dispatch(".", "tools/list", {})["tools"]
        self.assertEqual([t["name"] for t in listed], ["review_changes"])
        with self.assertRaises(LookupError):
            review_mcp.dispatch(".", "tools/call", {"name": "publish"})

    def test_pr_guard(self):
        report = dict(
            base="a",
            head="b",
            decision="Review required",
            introduced=[{"title": "private data"}],
            existing=[],
            no_longer_reported=[],
            unchecked_changes=[],
            tests=[],
        )
        with (
            patch.object(publish.subprocess, "run") as send,
            patch.object(publish.subprocess, "check_output") as read,
        ):
            read.return_value = '{"state":"open","head":{"sha":"different"}}'
            with self.assertRaises(ValueError):
                publish.post("one/repo", 1, report)
            send.assert_not_called()
            read.side_effect = [
                '{"state":"open","head":{"sha":"b"},"base":{"sha":"c"}}',
                '{"merge_base_commit":{"sha":"a"}}',
            ]
            publish.post("one/repo", 1, report)
            self.assertNotIn("private data", send.call_args.kwargs["input"])

    def test_unstable_baseline(self):
        with (
            patch.object(behavior.subprocess, "check_output", return_value="image"),
            patch.object(
                behavior.verify,
                "execute",
                side_effect=[
                    dict(code=0, output="SAGE_RESULT=3"),
                    dict(code=1, output="AssertionError"),
                ],
            ),
        ):
            with self.assertRaisesRegex(ValueError, "repeated"):
                behavior.generate({"x.py": "pass"}, "x.py", "sample", [])
