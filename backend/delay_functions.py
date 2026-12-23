"""Run only five manually reviewed, hash-pinned function bodies on Python 3.12."""

import ast
import asyncio
import hashlib
import json
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from app.studio import patches

approved = {
    "sendCmd": "fbefb598ce31b4b88f983e478846f7084c460bf30bada8e7c3e5f6e61cebc1da",
    "turn_on": "97254f6e55e2b92eddd79f1cea4d5c492b580974c34ba302b9b1f01bd0049d82",
    "turn_off": "704b9ccec7e4ac94e09b1532a24865c97a694e710dabaa5434bdb453da8cf014",
    "wait_random": "dafe5a52a2be9e3f034e38d59b57507a09a5fe15c36dd36e2fbcd6fcd0164c4a",
    "async_generator": "f665fec7e01bbcc2e85462ff578be9ed6c55a57cd944caa35c5d40f6b52347e6",
}


def body(code, line):
    return next(
        n
        for n in ast.walk(ast.parse(code))
        if isinstance(n, ast.AsyncFunctionDef) and n.lineno <= line <= n.end_lineno
    )


async def check(code, name):
    env = dict(time=time, asyncio=asyncio, random=random.Random(1))
    exec(code, env)
    f = env[name]
    send = AsyncMock()
    device = SimpleNamespace(
        address=1,
        _ser=SimpleNamespace(write_async=send),
        _controller=SimpleNamespace(sendCmd=send),
    )
    ticks = []
    asyncio.get_running_loop().call_soon(ticks.append, True)
    if name == "sendCmd":
        await f(device, b"x")
        send.assert_awaited_once_with(b"x")
    elif name.startswith("turn"):
        await f(device)
        send.assert_awaited_once_with(
            bytearray([1, 3, 5 if name == "turn_on" else 0, 193])
        )
    elif name == "wait_random":
        assert await f(1) == random.Random(1).uniform(0, 1)
    else:
        gen = f()
        assert await anext(gen) == random.Random(1).uniform(0, 10)
        await gen.aclose()
    return bool(ticks)


rows = json.loads(Path(__file__).with_name("delay_cases.json").read_text())
out = {}
for i in (2, 3, 5, 7):
    path = rows[i]["path"]
    src = (Path(sys.argv[1]) / f"{i}bad.py").read_text()
    for line in rows[i]["lines"]:
        node = body(src, line)
        name = node.name
        original = ast.unparse(node)
        if (
            hashlib.sha256(original.encode()).hexdigest() != approved[name]
            or node.decorator_list
        ):
            raise ValueError("Unreviewed function")
        edits, _ = patches.suggest(
            {path: src}, dict(refs=[dict(path=path, line=line, kind="Trace frame")])
        )
        new = patches.preview({path: src}, edits)[1][path]
        updated = ast.unparse(body(new, line))
        expected = original.replace("time.sleep(", "await asyncio.sleep(")
        if updated != expected and updated != expected.replace(
            "await asyncio.sleep(", "import asyncio\n    await asyncio.sleep("
        ):
            raise ValueError("Unexpected edit")
        out[name] = [asyncio.run(check(code, name)) for code in (original, updated)]
        assert out[name] == [False, True]
print(json.dumps(out, indent=2))
