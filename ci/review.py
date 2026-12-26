"""Hosted, static-only PR review. Never import code from the target checkout."""

import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.studio import review_cli as cli


def run(env):
    base, head, policy = (env[k] for k in ("BASE_SHA", "HEAD_SHA", "SAGE_POLICY"))
    if not all(re.fullmatch("[a-f0-9]{40}", ref) for ref in (base, head)):
        raise ValueError("Expected full GitHub commit IDs")
    if policy not in ("report", "findings", "strict"):
        raise ValueError("Unknown CodeSage policy")
    repo = Path(env["GITHUB_WORKSPACE"])
    # Compare to the common ancestor, avoiding unrelated base branch updates.
    ancestor = cli.git(repo, "merge-base", base, head).decode().strip()
    r, _, _ = cli.report(repo, ancestor, head)
    code = cli.decide(r, "review")
    failed = any(
        side["counts"].get("Analyzer failed") for side in r["coverage"].values()
    )
    if failed:
        r["decision"] = "Analyzer error"
    with Path(env["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        summary.write(cli.markdown(r) + "\n\n")
        summary.write(
            f"Policy · {policy} · Static review only. A successful advisory job does not establish correctness.\n"
        )
    with Path(env["GITHUB_OUTPUT"]).open("a") as out:
        print("decision=" + r["decision"], file=out)
        print("introduced=" + str(len(r["introduced"])), file=out)
        print("incomplete=" + str(r["incomplete"]).lower(), file=out)
    if failed:
        return 2
    if policy == "report" or (policy == "findings" and code == 2):
        return 0
    return code


if __name__ == "__main__":
    sys.exit(run(os.environ))
