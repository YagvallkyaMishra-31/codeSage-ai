import unittest
from unittest.mock import patch
from app.studio.trace import locate
from app.studio.analyze import inspect_file
from app.studio.reason import diagnose
from app.studio.patches import preview, suggest
from app.studio.verify import verify, archive
from app.studio import api


def trace(sources, question):
    files = {}
    for path, source in sources.items():
        symbols, _, issues = inspect_file(path, source)
        files[path] = dict(path=path, source=source, symbols=symbols, issues=issues)
    return diagnose(files, question)


class Repair(unittest.TestCase):
    def test_upstream_none(self):
        answer = trace(
            {
                "pkg/web.py": "from .service import load as fetch\ndef endpoint():\n    user=fetch()\n    return user.name",
                "pkg/service.py": "from .db import lookup\ndef load():\n    return lookup()",
                "pkg/db.py": "def lookup():\n    return None",
                "other/db.py": "def lookup():\n    return 4",
            },
            'File "pkg/web.py", line 4\nAttributeError: NoneType',
        )
        self.assertEqual(
            [e["target"] for e in answer["edges"]], ["pkg/service.py", "pkg/db.py"]
        )
        self.assertIn("pkg/db.py:2", answer["cause"])

    def test_typescript_alias(self):
        answer = trace(
            {
                "ui.ts": "import { calculate as cost } from './tax';\nexport function total(){ return cost() }",
                "tax.ts": "export function calculate(){return 0}",
            },
            "at total (ui.ts:2:5)",
        )
        self.assertEqual(answer["edges"][0]["target"], "tax.ts")
        self.assertIsNone(locate({"lib/a.py": 1, "vendor/a.py": 2}, "web.py", "a"))

    def test_multi_file_patch(self):
        files = {"a.py": "x=0\n", "b.py": "y=1\n"}
        diff, changed = preview(
            files,
            [dict(path=p, start=1, end=1, text="import math\nx=2") for p in files],
        )
        self.assertEqual(diff.count("+++ b/"), 2)
        self.assertEqual(changed["a.py"], "import math\nx=2\n")
        self.assertEqual(files["a.py"], "x=0\n")

    def test_invalid_edits(self):
        for path, text in [("../x.py", "pass"), ("x.py", "return ("), ("x.py", "x=1")]:
            with self.assertRaises(ValueError):
                preview({path: "x=1\n"}, [dict(path=path, start=1, end=1, text=text)])
        with self.assertRaises(ValueError):
            archive({"../x": "bad"}, "pass", "python")

    def test_missing_import(self):
        files = {"a.py": "def round_up(x):\n    return math.ceil(x)\n"}
        a = trace(files, "a.py:2 NameError: name 'math' is not defined")
        edits, _ = suggest(files, a)
        self.assertIn("+    import math", preview(files, edits)[0])

    def test_no_false_pass_on_missing_dependencies(self):
        with (
            patch("app.studio.verify.subprocess.check_output", return_value="image"),
            patch(
                "app.studio.verify.execute",
                side_effect=[
                    dict(code=1, output="ModuleNotFoundError"),
                    dict(code=0, output=""),
                ],
            ),
        ):
            self.assertEqual(
                verify({}, {}, "python", "assert True")["state"], "Inconclusive"
            )

    def test_missing_docker(self):
        with (
            patch(
                "app.studio.verify.subprocess.check_output",
                side_effect=FileNotFoundError,
            ),
            self.assertRaises(ValueError),
        ):
            verify({}, {}, "node", "assert(true)")

    def test_stale_review(self):
        answer = {"refs": [{"path": "a.py"}]}
        with (
            patch.object(api, "require", return_value={"sha": "aaa"}),
            patch.object(api, "history", return_value=answer),
            patch.object(api, "db"),
            patch.object(api, "preview", return_value=("diff", {})),
            patch.object(api, "verify") as run,
        ):
            with self.assertRaises(api.HTTPException):
                api.patch_report(1, 1, api.Proposal(mode="verify", digest="old"))
            run.assert_not_called()

    def test_invalid_ai_anchor(self):
        files = {"x.py": "foo()\n"}
        answer = trace(files, "x.py:1")
        with patch("app.studio.patches.httpx.post") as post:
            post.return_value.json.return_value = {
                "response": '{"edits":[{"label":"L900","text":"wrong()"}],"test":""}'
            }
            with self.assertRaises(ValueError):
                suggest(files, answer, True)

    def test_failed_control_overrides_pass(self):
        success = {"code": 0, "output": ""}
        failed = {"code": 1, "output": "AssertionError: bad"}
        with (
            patch("app.studio.verify.subprocess.check_output", return_value="image"),
            patch(
                "app.studio.verify.execute",
                side_effect=[failed, success, success, failed],
            ),
        ):
            result = verify({}, {}, "python", "assert fixed()", "assert existing()")
            self.assertEqual(result["state"], "Regression introduced")

    def test_invalid_baseline_cannot_pass(self):
        success = {"code": 0, "output": ""}
        with (
            patch("app.studio.verify.subprocess.check_output", return_value="image"),
            patch("app.studio.verify.execute", side_effect=[success, success]),
        ):
            self.assertEqual(
                verify({}, {}, "python", "assert True")["state"], "Inconclusive"
            )

    def test_js_value_flow(self):
        answer = trace(
            {
                "a.js": "const { load } = require('./b')\nconst row = load()\nrow.id",
                "b.js": "function load() { return null }\nexports.load=load",
            },
            "at foo (a.js:3:3)",
        )
        self.assertEqual(answer["edges"][0]["target"], "b.js")

    def test_patch_from_static_finding(self):
        files = {
            "number.js": "function numeric(v){\n return v !== null && !Array.isArray(v)\n && +v > 0;\n}"
        }
        answer = trace(files, "number.js:2 Numeric coercion accepts booleans")
        edits, _ = suggest(files, answer)
        _, changed = preview(files, edits)
        self.assertNotIn(
            "numeric-coercion",
            [i["rule"] for i in inspect_file("number.js", changed["number.js"])[2]],
        )
