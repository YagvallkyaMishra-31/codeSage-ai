"""Opt-in, pinned public regression suite. Requires Docker with local images."""

import json
from app.studio.worker import download, inventory
from app.studio.analyze import inspect_file
from app.studio.reason import diagnose
from app.studio.patches import suggest, preview
from app.studio.verify import verify, execute

CASES = [
    (
        "mahmoud/boltons",
        "6e0ab7b09acb71ba9d8f2412d6a01a3bda98af5f",
        "f387b64c4b7c4267ea94bcfcd229923ab2f598ea",
        "boltons/strutils.py",
        "python",
        "split_punct_ws _punct_re backslash punctuation string.punctuation",
        r"""from boltons.strutils import split_punct_ws
assert split_punct_ws('one,two') == ['one','two']
assert split_punct_ws(r'one\two') == ['one','two']
""",
    ),
    (
        "jonschlinkert/is-number",
        "222706136b9cae1d11aaf8173f5ce8fbaa32c70e",
        "98e8ff1da1a89f93d1397a24d7413ed15421c139",
        "index.js",
        "node",
        "isNumber accepts boolean after numeric coercion Array.isArray",
        """const assert=require('node:assert/strict')
const number=require('./index.js')
assert.equal(number(0), true)
assert.equal(number('42'), true)
assert.equal(number(true), false)
assert.equal(number(new Date()), false)
""",
    ),
]


def snapshot(name, sha):
    return {
        f["path"]: f["source"]
        for f in inventory(download(name, sha))
        if f["status"] == "Pending"
    }


def run():
    for name, sha, control, path, runner, query, script in CASES:
        files = snapshot(name, sha)
        indexed = {}
        for filename, source in files.items():
            symbols, _, issues = inspect_file(filename, source)
            indexed[filename] = dict(
                path=filename, source=source, symbols=symbols, issues=issues
            )
        rule = "regex-class" if runner == "python" else "numeric-coercion"
        if not any(d["rule"] == rule for d in indexed[path]["issues"]):
            raise ValueError("Automatic check missed the defect")
        answer = diagnose(indexed, query)
        edits, _ = suggest(files, answer)
        if edits[0]["path"] != path:
            raise ValueError("Wrong target file")
        diff, patched = preview(files, edits)
        if any(d["rule"] == rule for d in inspect_file(path, patched[path])[2]):
            raise ValueError("Diagnostic persisted after fix")
        result = verify(files, patched, runner, script)
        positive = execute(snapshot(name, control), script, runner, result["image"])
        print(name, sha, diff, json.dumps(result), positive, flush=True)
        if result["state"] != "Regression passed" or positive["code"] != 0:
            raise SystemExit(1)


if __name__ == "__main__":
    run()
