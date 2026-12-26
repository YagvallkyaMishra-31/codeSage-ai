import unittest
from unittest.mock import patch
from app.studio.analyze import inspect_file
from app.studio.patches import reviewed_draft
from app.studio.reason import diagnose

SOURCE = """function validNumber(x) {
  return x !== null && !Array.isArray(x) && !isNaN(+x);
}
"""


class ReleaseChecks(unittest.TestCase):
    def test_logged_coercion_only(self):
        code = """console.log(!!(null), !!(undefined), !!({}), !!([]), !!(function() {}), !!('foo'));
if ([]) doSomething();
console.log(null ? 1 : 0);
if (!!({})) doSomething();
"""
        issues = inspect_file("benchmark/support.js", code)[2]
        self.assertEqual(
            [(i["line"], str(i["rule"])) for i in issues],
            [(2, "2872"), (3, "2873"), (4, "2872")],
        )

    def test_preserve_other_diagnostics_in_log(self):
        issues = inspect_file("src/main.ts", "console.log(!!(null.value));")[2]
        self.assertIn("null-access", [i["rule"] for i in issues])

    def test_rank_implementation_and_honor_explicit_benchmark_query(self):
        files = {}
        for path in ("src/index.js", "benchmark/validNumber.js"):
            symbols, _, issues = inspect_file(path, SOURCE)
            files[path] = dict(source=SOURCE, path=path, symbols=symbols, issues=issues)
        query = "validNumber accepts booleans after numeric coercion"
        self.assertEqual(diagnose(files, query)["refs"][0]["path"], "src/index.js")
        self.assertEqual(
            diagnose(files, "benchmark/validNumber.js:2")["refs"][0]["path"],
            "benchmark/validNumber.js",
        )

    def test_unusable_model_edit_has_explicit_fallback(self):
        answer = dict(
            question="numeric coercion",
            refs=[dict(path="index.js", line=2, kind="Trace frame")],
        )
        with patch("app.studio.patches.httpx.post") as post:
            for payload in (
                "{}",
                '{"edits":[{"label":"L2","text":"return true;"}],"test":"assert True"}',
                '{"edits":[{"label":"L1","text":"wrong"}]}',
            ):
                post.return_value.json.return_value = {"response": payload}
                edits, script, origin = reviewed_draft({"index.js": SOURCE}, answer)
                self.assertEqual(origin, "rule-fallback")
                self.assertIn("typeof x", edits[0]["text"])
                self.assertEqual(script, "")

    def test_abstain_without_supported_edit(self):
        answer = dict(
            question="help", refs=[dict(path="x.py", line=1, kind="Trace frame")]
        )
        with patch("app.studio.patches.httpx.post") as post:
            post.return_value.json.return_value = {"response": "{}"}
            with self.assertRaises(ValueError):
                reviewed_draft({"x.py": "x = 1\n"}, answer)

    def test_guarded_conversion(self):
        code = "def normalize(text, ascii=False):\n    if ascii:\n        text = convert(text)\n    return text"
        symbols, _, issues = inspect_file("text.py", code)
        files = {
            "text.py": dict(path="text.py", source=code, symbols=symbols, issues=issues)
        }
        result = diagnose(files, "How does normalize remove accents?", ask=True)
        self.assertIn("ascii defaults to False", result["explanation"])
        self.assertIn("convert(text)", result["refs"][-1]["excerpt"])
        self.assertNotIn(
            "ascii defaults",
            diagnose(files, "What does normalize return?", ask=True)["explanation"],
        )

    def test_commonjs_guard_fallback(self):
        code = "module.exports = " + SOURCE
        answer = dict(
            question="numeric coercion",
            refs=[dict(path="validator.js", line=2, kind="Trace frame")],
        )
        with patch("app.studio.patches.httpx.post") as post:
            post.return_value.json.return_value = {"response": "{}"}
            _, test, origin = reviewed_draft({"validator.js": code}, answer)
            self.assertEqual(origin, "rule-fallback")
            self.assertIn('require("./validator.js")', test)
            self.assertIn("valid(true), false", test)
            self.assertFalse(
                reviewed_draft({"validator.js": code}, answer, "python")[1]
            )
