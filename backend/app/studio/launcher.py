"""CLI wheel entrypoint. Keep user state outside the installation."""

import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    home = Path(
        os.environ.setdefault("SAGE_HOME", str(Path.home() / ".codesage"))
    ).resolve()
    js = home / "typescript-5.8.3"
    from . import beta

    if sys.argv[1:] == ["--version"]:
        print("CodeSage", beta.VERSION)
        return 0
    if sys.argv[1:] == ["setup-js"]:
        js.mkdir(parents=True, exist_ok=True)
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(Path(__file__).with_name(name), js / name)
        npm = shutil.which("npm")
        if not npm:
            print("Install Node 22 with npm first.", file=sys.stderr)
            return 2
        return subprocess.run(
            [npm, "ci", "--ignore-scripts", "--no-fund", "--no-audit"], cwd=js
        ).returncode
    os.environ["NODE_PATH"] = str(js / "node_modules")
    if sys.argv[1:2] == ["mcp"]:
        from . import review_mcp

        sys.argv.pop(1)
        return review_mcp.main()
    from . import review_cli

    try:
        if sys.argv[1:2] == ["beta"]:
            return beta.main()
        if sys.argv[1:] in ([], ["-h"], ["--help"]):
            print(
                "Getting started: codesage beta [--base origin/main] | codesage setup-js | codesage mcp --repo PATH | codesage --version"
            )
            if len(sys.argv) == 1:
                sys.argv.append("--help")
        return review_cli.main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print("Review unavailable:", exc, file=sys.stderr)
        return 2
