"""First review of a local checkout. No network requests or automatic feedback."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from . import review_cli as cli

VERSION = "0.2.1b1"
FEEDBACK = (
    "https://github.com/YagvallkyaMishra-31/codeSage-ai/issues/new?template=beta.yml"
)


def summary(r):
    # Never interpolate project-supplied strings into the shareable summary.
    return (
        f"CodeSage {VERSION} | new {len(r['introduced'])} | existing {len(r['existing'])}"
        f" | no longer reported {len(r['no_longer_reported'])}"
        f" | unchecked changes {len(r['unchecked_changes'])}"
        f" | incomplete {'yes' if r['incomplete'] else 'no'}"
    )


def main():
    parser = argparse.ArgumentParser(
        prog="codesage beta",
        description="Review the latest commit locally or compare HEAD to the common ancestor of a branch.",
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument(
        "--base",
        help="Branch or revision, e.g. origin/main. Defaults to HEAD's first parent.",
    )
    args = parser.parse_args(sys.argv[2:])
    try:
        root = Path(cli.git(args.repo, "rev-parse", "--show-toplevel").decode().strip())
        head = cli.resolve(root, "HEAD")
    except (OSError, subprocess.SubprocessError):
        parser.error(
            "Run inside a Git checkout with committed changes. Check that Git is installed."
        )
    try:
        base = (
            cli.git(root, "merge-base", cli.resolve(root, args.base), head)
            .decode()
            .strip()
            if args.base
            else cli.resolve(root, head + "^1")
        )
    except subprocess.SubprocessError:
        parser.error(
            "No comparison available. Check the base ref and fetch missing history. The default needs two commits."
        )
    if base == head:
        parser.error(
            "No branch commits to review. Run codesage beta without --base to check the latest commit."
        )
    print(
        "Reviewing committed snapshots only. Uncommitted edits are excluded.",
        file=sys.stderr,
    )
    r, _, _ = cli.report(root, base, head)
    status = cli.decide(r, "review")
    print(cli.markdown(r))
    if r["incomplete"]:
        print("\nCoverage is incomplete.")
        skipped = r["unchecked_changes"]
        for path in skipped[:10]:
            reasons = {
                side["skipped"][path]
                for side in r["coverage"].values()
                if path in side["skipped"]
            }
            print(" -", json.dumps(path), ", ".join(sorted(reasons)) or "Unavailable")
        if len(skipped) > 10:
            print(f" ... and {len(skipped) - 10} more")
        if skipped and len(skipped) == len(r["changed"]):
            print(
                "No changed source was fully checked. Try codesage beta --base HEAD~2 or a branch containing earlier source changes."
            )
        if any(
            side["counts"].get("Analyzer failed") for side in r["coverage"].values()
        ):
            print(
                "An analyzer failed. For JS/TS check Node 22 and run codesage setup-js."
            )
    print(
        "\nOptional feedback · copy only the following counts if comfortable sharing them:"
    )
    print(summary(r))
    print("Public GitHub form (nothing sent automatically):", FEEDBACK)
    return status
