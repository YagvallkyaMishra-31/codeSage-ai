"""Historical single-file evaluation. Fetch only pinned source. Never import target code."""

import argparse
import json
from pathlib import Path
import httpx
from app.studio import analyze

CASES = [
    (
        "home-assistant/core",
        "homeassistant/components/tado/climate.py",
        "1a5b8cf854d094aabb2af20f0fb1c1800f20a8f1",
        "1c8ced2c2d307787854990ea6d5b2f3c2ca8ad8b",
        509,
        "unawaited",
    ),
    (
        "ansible/ansible",
        "lib/ansible/modules/cloud/amazon/iam_policy.py",
        "5850591d14fcf97f9293e05d176f8263e2e7be1a",
        "14bc625c2ce7602f861bff21fff992d8f2f36f87",
        305,
        "F821",
    ),
    (
        "mitmproxy/mitmproxy",
        "test/mitmproxy/proxy/test_server.py",
        "1f6635c1fc5ebc9a629a4b5b572aef73e749bae1",
        "aa0cb2ba2f7a6169746f7086937223d83eae3be0",
        790,
        "unawaited",
    ),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--cache", type=Path, default=Path("data/accuracy/history"))
    parser.add_argument("--include-dependencies", action="store_true")
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    results = []
    for repo, path, bad, fix, line, rule in CASES:
        row = dict(repo=repo, path=path, bad=bad, fix=fix, line=line, rule=rule)
        for label, sha in [("original", bad), ("corrected", fix)]:
            file = args.cache / (sha + ".txt")
            if not file.exists():
                r = httpx.get(
                    f"https://raw.githubusercontent.com/{repo}/{sha}/{path}", timeout=30
                )
                r.raise_for_status()
                file.write_bytes(r.content)
            source = file.read_text()
            print(repo, line, source.splitlines()[line - 1].strip()[:90])
            sources = {path: source}
            if args.include_dependencies and repo == "home-assistant/core":
                dependency = "homeassistant/components/tado/coordinator.py"
                dep = args.cache / (sha + "-coordinator.txt")
                if not dep.exists():
                    r = httpx.get(
                        f"https://raw.githubusercontent.com/{repo}/{sha}/{dependency}",
                        timeout=30,
                    )
                    r.raise_for_status()
                    dep.write_bytes(r.content)
                sources[dependency] = dep.read_text()
            files = []
            for filename, code in sources.items():
                symbols, imports, issues = analyze.inspect_file(filename, code)
                files.append(
                    dict(
                        path=filename,
                        source=code,
                        symbols=symbols,
                        imports=imports,
                        issues=issues,
                        status="Checked",
                    )
                )
            if hasattr(analyze, "review"):
                analyze.review(files)
            issues = files[0]["issues"]
            row[label] = [i["rule"] for i in issues if i["line"] == line]
        row["hit"] = rule in row["original"] and rule not in row["corrected"]
        results.append(row)
    args.out.write_text(json.dumps(results, indent=2) + "\n")
    print([r["hit"] for r in results])


if __name__ == "__main__":
    main()
