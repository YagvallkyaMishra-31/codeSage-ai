"""Exercise the installed action entrypoint on disposable local commits."""

from pathlib import Path
import subprocess
import tempfile
import unittest
from review import run


class HostedReview(unittest.TestCase):
    def test_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "target"
            repo.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", str(repo), *args], text=True
                ).strip()

            def commit():
                git("add", ".")
                git(
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "user.email=fixture@example.invalid",
                    "commit",
                    "-qm",
                    "fixture",
                )
                return git("rev-parse", "HEAD")

            git("init", "-q")
            (repo / "file.py").write_text("def total(): return 1\n")
            (repo / "sample.ts").write_text("export const n: number = 1\n")
            base = commit()
            (repo / "file.py").write_text("def total(): return missing_value\n")
            broken = commit()
            env = dict(
                BASE_SHA=base,
                HEAD_SHA=broken,
                SAGE_POLICY="report",
                GITHUB_WORKSPACE=str(repo),
                GITHUB_STEP_SUMMARY=tmp + "/summary",
                GITHUB_OUTPUT=tmp + "/out",
            )
            self.assertEqual(run(env), 0)
            self.assertIn("introduced=1", Path(tmp + "/out").read_text())
            self.assertIn("Checked 2", Path(tmp + "/summary").read_text())
            env.update(SAGE_POLICY="findings")
            self.assertEqual(run(env), 1)
            (repo / "notes.md").write_text("changed")
            env.update(BASE_SHA=broken, HEAD_SHA=commit())
            self.assertEqual(run(env), 0)
            env.update(SAGE_POLICY="strict")
            self.assertEqual(run(env), 2)
            env.update(HEAD_SHA="--help")
            with self.assertRaises(ValueError):
                run(env)


if __name__ == "__main__":
    unittest.main()
