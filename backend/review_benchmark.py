import subprocess
import json
import tempfile
import hashlib
import pathlib
import sys

P = pathlib.Path
root = P(__file__).resolve().parents[1]
cache = P(sys.argv[1])
pins = json.loads((root / "backend/delay_cases.json").read_text())
with tempfile.TemporaryDirectory() as tmp:
    repo = P(tmp)

    def git(*args):
        return subprocess.check_output(["git", "-C", tmp, *args], text=True).strip()

    git("init", "-q")

    def commit(label):
        git("add", ".")
        git(
            "-c",
            "user.name=Tester",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            label,
        )
        return git("rev-parse", "HEAD")

    def put(key):
        for i, row in enumerate(pins):
            raw = (cache / f"{i}{key}.py").read_bytes()
            assert hashlib.sha256(raw).hexdigest() == row[key + "_hash"]
            p = repo / row["path"]
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(raw)

    put("fix")
    base = commit("Corrected")
    (repo / "empty.py").write_text("")
    commit("Unrelated")
    put("bad")
    head = commit("Historical failures")
    test = root / "backend/tests/heartbeat_check.py"
    candidate = None
    for action, a, b in [
        ("investigate", base, head),
        ("verify", head, base),
        ("verify", head, None),
    ]:
        generated = b is None
        if generated:
            assert candidate
            subprocess.run(
                ["git", "-C", tmp, "apply", "-"], input=candidate, text=True, check=True
            )
            b = commit("Apply generated delay patch")
        run = subprocess.run(
            [
                str(root / "codesage"),
                action,
                "--repo",
                tmp,
                "--base",
                a,
                "--head",
                b,
                "--test",
                str(test),
                "--json",
                "--suggest",
            ],
            capture_output=True,
            text=True,
        )
        if not run.stdout:
            sys.exit(run.stderr)
        r = json.loads(run.stdout)
        print(
            action,
            run.returncode,
            len(r["introduced"]),
            len(r["no_longer_reported"]),
            r["tests"],
            flush=True,
        )
        if action == "investigate":
            assert run.returncode == 1 and r["tests"][0]["origin"] == head
            assert sum(d["rule"] == "blocking-sleep" for d in r["introduced"]) == 14
            assert sum("unverified_diff" in d for d in r["introduced"]) == 14
            candidate = next(
                d["unverified_diff"]
                for d in r["introduced"]
                if d["path"] == pins[5]["path"]
            )
        else:
            assert (
                run.returncode == 0 and r["tests"][0]["state"] == "targeted fix passed"
            )
            assert len(r["no_longer_reported"]) == (1 if generated else 14)
