from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from app.studio import review_cli as cli


class Review(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name)
        cli.git(self.repo, "init", "-q")

    def commit(self, **files):
        for path, code in files.items():
            (self.repo / path).write_text(code)
        cli.git(self.repo, "add", ".")
        cli.git(
            self.repo,
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "fixture",
        )
        return cli.resolve(self.repo, "HEAD")

    def test_rename_duplicate_and_shift(self):
        a = self.commit(**{"x.py": "missing()\n" * 10})
        (self.repo / "x.py").rename(self.repo / "y.py")
        b = self.commit(**{"y.py": "# line shift\n" + "missing()\n" * 11})
        r = cli.report(self.repo, a, b)[0]
        self.assertEqual(len(r["existing"]), 10)
        self.assertEqual(len(r["introduced"]), 1)
        self.assertEqual(r["no_longer_reported"], [])

    def test_untouched_caller(self):
        a = self.commit(
            **{
                "lib.py": "def foo(x): return x",
                "use.py": "from lib import foo\nfoo(1)",
            }
        )
        b = self.commit(**{"lib.py": "def foo(x,y): return x+y"})
        r = cli.report(self.repo, a, b)[0]
        self.assertEqual(r["introduced"][0]["path"], "use.py")
        self.assertEqual(r["changed"], ["lib.py"])
        self.assertEqual(r["possible_callers"]["head"][0]["caller"], "use.py")

    def test_coverage_and_memory(self):
        a = self.commit(**{"a.py": "pass", "file.txt": "a"})
        b = self.commit(**{"a.py": "oops()", "file.txt": "b"})
        r = cli.report(self.repo, a, b)[0]
        self.assertTrue(r["incomplete"])
        self.assertEqual(r["unchecked_changes"], ["file.txt"])
        cli.remember(self.repo, r, self.repo / ".git")
        c = self.commit(**{"a.py": "# shifted\noops()"})
        r = cli.report(self.repo, a, c)[0]
        cli.remember(self.repo, r, self.repo / ".git")
        self.assertEqual(r["introduced"][0]["similar_revision"], b)

    def test_missing_runtime_error_is_inconclusive(self):
        with patch.object(
            cli.verify, "execute", return_value=dict(code=1, output="ImportError")
        ):
            self.assertEqual(
                cli.trial({}, "assert True", "python", "image"), "inconclusive"
            )

    def test_invalid_revision(self):
        with self.assertRaises(cli.subprocess.CalledProcessError):
            cli.resolve(self.repo, "--help")

    def test_same_statement_different_function(self):
        a = self.commit(**{"x.py": "def first():\n    missing()\n"})
        b = self.commit(**{"x.py": "def second():\n    missing()\n"})
        r = cli.report(self.repo, a, b)[0]
        self.assertEqual(len(r["introduced"]), 1)
        self.assertEqual(len(r["no_longer_reported"]), 1)
