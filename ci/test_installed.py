"""Exercise the installed entry points without importing from the source checkout."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def smoke():
    with TemporaryDirectory() as tmp:
        repo = Path(tmp)

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()

        def commit():
            git("add", ".")
            git(
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-qm",
                "snapshot",
            )
            return git("rev-parse", "HEAD")

        git("init", "-q")
        (repo / "lib.ts").write_text("export const size: number = 2\n")
        (repo / "lib.py").write_text(
            "def build(items): return [lambda i=i: i for i in items]\n"
        )
        base = commit()
        (repo / "lib.py").write_text(
            "def build(items): return [lambda: i for i in items]\n"
        )
        commit()
        run = subprocess.run(
            ["codesage", "review", "--base", base, "--json"],
            cwd=repo,
            text=True,
            capture_output=True,
        )
        if run.returncode != 1:
            raise RuntimeError(run.stderr or run.stdout)
        report = json.loads(run.stdout)
        assert not report["incomplete"], report["coverage"]
        assert [d["rule"] for d in report["introduced"]] == ["B023"]
        request = dict(
            jsonrpc="2.0",
            id=1,
            method="tools/call",
            params=dict(name="review_changes", arguments=dict(base=base)),
        )
        output = subprocess.check_output(
            ["codesage", "mcp", "--repo", tmp],
            cwd=tmp,
            input=json.dumps(request) + "\n",
            text=True,
        )
        assert "B023" in json.loads(output)["result"]["content"][0]["text"]
        beta = subprocess.run(
            ["codesage", "beta"], cwd=repo, capture_output=True, text=True
        )
        assert (
            beta.returncode == 1
            and "B023" in beta.stdout
            and "template=beta.yml" in beta.stdout
        )
        assert "lib.py" not in beta.stdout.split("Optional feedback")[-1]
        no_diff = subprocess.run(
            ["codesage", "beta", "--base", "HEAD"],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        assert no_diff.returncode == 2 and "No branch commits" in no_diff.stderr
        (repo / "private-notes.md").write_text("private project information")
        commit()
        docs = subprocess.run(
            ["codesage", "beta"], cwd=repo, text=True, capture_output=True
        )
        assert docs.returncode == 2 and "No changed source" in docs.stdout
        assert "private-notes.md" not in docs.stdout.split("Optional feedback")[-1]
        assert "An analyzer failed" not in docs.stdout
        print("Installed CLI and MCP passed on Python and TypeScript")


if __name__ == "__main__":
    smoke()
