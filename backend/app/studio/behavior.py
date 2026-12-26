"""Opt-in, container-only characterization of a named function."""

import json
import subprocess
from . import verify


def generate(files, path, name, arguments):
    if path not in files or not name.isidentifier() or not isinstance(arguments, list):
        raise ValueError(
            "Expected a checked source path, function name and JSON argument array"
        )
    args = json.dumps(arguments, allow_nan=False)
    if len(args) > 2000:
        raise ValueError("Shorten the sample input")
    if path.endswith(".py"):
        runtime = "python"
        code = f"""import asyncio, inspect, json, runpy
fn = runpy.run_path({path!r})[{name!r}]
value = fn(*json.loads({args!r}))
if inspect.isawaitable(value):
    value = asyncio.run(value)
actual = json.dumps(value, sort_keys=True, allow_nan=False)
"""
        probe = code + "print('SAGE_RESULT=' + actual)\n"
    elif path.endswith((".js", ".cjs")):
        runtime = "node"
        code = f"""const assert = require('node:assert/strict')
const fn = require({json.dumps("./" + path)})[{json.dumps(name)}]
process.exitCode = 2
Promise.resolve(fn(...JSON.parse({json.dumps(args)}))).then(value => {{
  const actual = JSON.stringify(value)
  process.exitCode = 0
"""
        probe = code + "  console.log('SAGE_RESULT=' + actual)\n})\n"
    else:
        raise ValueError("Choose Python or CommonJS")
    image = subprocess.check_output(
        ["docker", "image", "inspect", verify.IMAGES[runtime], "--format", "{{.Id}}"],
        text=True,
        timeout=8,
        stderr=subprocess.DEVNULL,
    ).strip()
    result = verify.execute(files, probe, runtime, image)
    lines = result["output"].splitlines()
    if result["code"] or not lines or not lines[-1].startswith("SAGE_RESULT="):
        raise ValueError(
            "Could not capture a JSON result. Check dependencies and input."
        )
    expected = lines[-1].split("=", 1)[1]
    json.loads(expected)
    if runtime == "python":
        test = code + f"assert actual == {expected!r}, actual\n"
    else:
        test = code + f"  assert.equal(actual, {json.dumps(expected)})\n}})\n"
    if verify.execute(files, test, runtime, image)["code"] != 0:
        raise ValueError("Baseline behavior could not be repeated.")
    return test
