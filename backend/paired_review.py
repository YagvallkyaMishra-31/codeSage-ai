"""Score frozen, file-level upstream fixes without importing project code."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

from app.studio import analyze


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, default=Path("data/accuracy/paired"))
    args = parser.parse_args()
    args.cache.mkdir(exist_ok=True, parents=True)
    rows = json.loads(Path(__file__).with_name("paired_cases.json").read_text())
    results = []
    for i, row in enumerate(rows):
        result = dict(repo=row["repo"], rule=row["rule"])
        for key in ("bad", "fix"):
            target = args.cache / f"{i}{key}.py"
            if not target.exists():
                url = f"https://raw.githubusercontent.com/{row['repo']}/{row[key]}/{row['path']}"
                with urlopen(url, timeout=30) as response:
                    data = response.read(512001)
                if hashlib.sha256(data).hexdigest() != row[key + "_hash"]:
                    raise ValueError(url)
                target.write_bytes(data)
            raw = target.read_bytes()
            if hashlib.sha256(raw).hexdigest() != row[key + "_hash"]:
                raise ValueError(target)
            issues = analyze.inspect_file(row["path"], raw.decode())[2]
            result[key] = [dict(line=d["line"], rule=d["rule"]) for d in issues]
        lo, hi = row["window"]

        def matches(side):
            return any(
                d["rule"] == row["rule"] and lo <= d["line"] <= hi for d in result[side]
            )

        result["hit"] = matches("bad") and not matches("fix")
        results.append(result)
        print(
            row["repo"],
            result["hit"],
            [(d["rule"], d["line"]) for d in result["bad"]][:6],
            len(result["fix"]),
        )
    args.output.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
