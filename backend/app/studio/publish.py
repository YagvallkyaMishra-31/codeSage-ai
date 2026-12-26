"""Publish one sanitized summary only after explicit opt-in and revision checks."""

import json
import re
import subprocess


def post(slug, pr, report):
    if not re.fullmatch(r"[\w-]+/[\w.-]+", slug) or not pr or pr < 1:
        raise ValueError("Use --pr NUMBER --post-to OWNER/REPO")

    def read(path):
        return json.loads(
            subprocess.check_output(["gh", "api", f"repos/{slug}/" + path], timeout=30)
        )

    current = read(f"pulls/{pr}")
    if current["state"] != "open" or current["head"]["sha"] != report["head"]:
        raise ValueError("PR head differs or is closed. Fetch again.")
    base = current["base"]["sha"]
    if (
        read(f"compare/{base}...{report['head']}")["merge_base_commit"]["sha"]
        != report["base"]
    ):
        raise ValueError("PR base changed. Fetch again.")
    counts = {
        k: len(report[k])
        for k in ("introduced", "existing", "no_longer_reported", "unchecked_changes")
    }
    body = f"### CodeSage · {report['decision']}\n\nReviewed {report['base']} → {report['head']}\n\n"
    body += "\n".join(f"- {k.replace('_', ' ')} · {n}" for k, n in counts.items())
    body += "\n\nRuntime checks · " + (
        ", ".join(t["state"] for t in report["tests"]) or "none"
    )
    body += "\n\nStatic findings require review. Results cover checked sources only."
    subprocess.run(
        [
            "gh",
            "api",
            "--method",
            "POST",
            f"repos/{slug}/issues/{pr}/comments",
            "--input",
            "-",
        ],
        input=json.dumps({"body": body}),
        text=True,
        stdout=subprocess.DEVNULL,
        timeout=30,
        check=True,
    )
