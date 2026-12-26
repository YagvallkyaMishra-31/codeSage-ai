"""Compare only already imported revisions. No browser-provided filesystem paths."""

import json
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from .store import db
from . import review_cli as cli

router = APIRouter()


class Comparison(BaseModel):
    base: int
    head: int
    script: str = Field(default="", max_length=6000)
    runner: Literal["python", "node"] = "python"
    suggest: bool = False


def loaded(c, pid):
    project = c.execute(
        "select name,sha,state from projects where id=?", (pid,)
    ).fetchone()
    if not project or project[2] not in ("Ready", "Partial"):
        raise HTTPException(409, "Wait for both scans to finish.")
    files = {}
    for info, source in c.execute(
        "select info,source from files where project=? order by path", (pid,)
    ):
        f = json.loads(info)
        f["source"] = source
        files[f["path"]] = f
    return project, files


@router.post("/api/review")
def compare(req: Comparison):
    with db() as c:
        c.execute("BEGIN")
        a, old = loaded(c, req.base)
        b, new = loaded(c, req.head)
    if a[0] != b[0] or a[1] == b[1]:
        raise HTTPException(422, "Choose two different revisions of one repository.")
    changed = sorted(
        p
        for p in old.keys() | new.keys()
        if p not in old or p not in new or old[p]["source"] != new[p]["source"]
    )
    r = cli.compare(old, new, {}, changed)
    r.update(base=a[1], head=b[1], tests=[], repository=a[0])
    r["incomplete"] |= "Partial" in (a[2], b[2])
    if req.suggest:
        cli.suggestions(r, list(new.values()))
    if req.script.strip():
        if not cli.verify.LOCK.acquire(blocking=False):
            raise HTTPException(429, "Verification busy.")
        try:
            r["tests"].append(
                cli.check(
                    None,
                    a[1],
                    b[1],
                    list(old.values()),
                    list(new.values()),
                    req.script,
                    req.runner,
                    False,
                )
            )
        except (OSError, ValueError, cli.subprocess.SubprocessError):
            r["tests"].append(
                dict(
                    state="inconclusive",
                    reason="Check Docker, runtime image and assertion script.",
                )
            )
        finally:
            cli.verify.LOCK.release()
    cli.decide(r, "review")
    return r


class Example(BaseModel):
    base: int
    path: str = Field(max_length=500)
    function: str = Field(max_length=200)
    arguments: str = Field(max_length=2000)


@router.post("/api/review/example")
def example(req: Example):
    from .behavior import generate

    with db() as c:
        _, rows = loaded(c, req.base)
    if not cli.verify.LOCK.acquire(blocking=False):
        raise HTTPException(429, "Verification busy.")
    try:
        script = generate(
            cli.sources(rows.values()),
            req.path,
            req.function,
            json.loads(req.arguments),
        )
        if len(script) > 6000:
            raise ValueError("Use smaller inputs and output.")
        return dict(
            script=script, runner="python" if req.path.endswith(".py") else "node"
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (OSError, cli.subprocess.SubprocessError) as exc:
        raise HTTPException(
            503, "Start Docker with the required local runtime image."
        ) from exc
    finally:
        cli.verify.LOCK.release()
