"""Controlled retry benchmark. Both versions receive identical incomplete initial edits."""

import json
import sys
import time
from pathlib import Path
from evaluate import CASES, snapshot
from app.studio.analyze import inspect_file
from app.studio.reason import diagnose
from app.studio.patches import preview
from app.studio.verify import verify


def run():
    results = []
    for repo, sha, _, path, runner, query, script in CASES:
        files = snapshot(repo, sha)
        symbols, _, issues = inspect_file(path, files[path])
        info = {
            path: dict(path=path, source=files[path], symbols=symbols, issues=issues)
        }
        answer = diagnose(info, query)
        if runner == "python":
            n = 65
            replacement = (
                "_punct_re = re.compile('[' + _punct_ws_str + ']+', re.UNICODE)"
            )
        else:
            n = 11
            replacement = "  return n !== null && n !== undefined && !Array.isArray(n)"
        edits = [dict(path=path, start=n, end=n, text=replacement)]
        start = time.perf_counter()
        diff, changed = preview(files, edits)
        baseline = verify(files, changed, runner, script)
        assert baseline["state"] == "Patch failed", baseline
        trials = [baseline["state"]]
        if Path("app/studio/agent.py").exists():
            from app.studio.agent import investigate

            result = investigate(
                files, answer, runner, script, "", diff, baseline, allow_ai=False
            )
            trials.extend(t["state"] for t in result["attempts"][1:])
        results.append(
            dict(
                repo=repo,
                sha=sha,
                seed=edits,
                trials=trials,
                image=baseline["image"],
                seconds=round(time.perf_counter() - start, 2),
            )
        )
    return results


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(json.dumps(run(), indent=2) + "\n")
