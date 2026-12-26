from .review_api import router as review_router
from typing import Literal
import hashlib
from .agent import investigate
from .patches import suggest, preview, reviewed_draft
from .verify import verify
from .reason import redact
import subprocess
import os
import tempfile
import json
import re
import threading
import multiprocessing
from contextlib import asynccontextmanager
from pathlib import Path
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from .store import db, init, project
from .worker import loop
from .reason import diagnose, URL, MODEL


@asynccontextmanager
async def lifespan(app):
    stop = threading.Event()

    def supervise():
        while not stop.is_set():
            init()
            proc = multiprocessing.get_context("spawn").Process(
                target=loop, daemon=True
            )
            proc.start()
            while proc.is_alive() and not stop.wait(1):
                pass
            if proc.is_alive():
                proc.terminate()
            proc.join()
            stop.wait(1)

    init()
    t = threading.Thread(target=supervise, daemon=True)
    t.start()
    yield
    stop.set()
    t.join(4)


app = FastAPI(lifespan=lifespan)
app.include_router(review_router)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)


@app.middleware("http")
async def local(request: Request, call_next):
    if (
        request.method != "GET"
        and request.headers.get("origin")
        and request.headers["origin"] != str(request.base_url).rstrip("/")
    ):
        return JSONResponse({"detail": "Same-origin requests only"}, 403)
    return await call_next(request)


class Connect(BaseModel):
    repo_url: str = Field(max_length=300)


class Query(BaseModel):
    repo_id: int
    error: str = Field(min_length=1, max_length=20000)
    ai: bool = False
    ask: bool = False
    parent: int | None = None


class Feedback(BaseModel):
    issue: str = Field(max_length=1000)
    status: str = Field(pattern="^(Helpful|Incorrect|Resolved|Open)$")


def require(pid):
    p = project(pid)
    if not p:
        raise HTTPException(404, "Snapshot not found")
    return p


@app.get("/api/status")
def status():
    try:
        models = [
            m["name"]
            for m in httpx.get(URL + "/api/tags", timeout=1, trust_env=False).json()[
                "models"
            ]
        ]
    except Exception:
        models = []
    return dict(model=MODEL, available=MODEL in models)


@app.post("/api/repository/connect")
def connect(req: Connect):
    m = re.fullmatch(
        r"https://github\.com/([a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+)(?:/(?:tree|commit)/([a-fA-F0-9]{40}))?/?",
        req.repo_url.strip(),
    )
    if not m or m[1].split("/")[-1].removesuffix(".git") in ("", ".", ".."):
        raise HTTPException(400, "Use https://github.com/owner/repository")
    name = m[1].removesuffix(".git").lower()
    if m[2]:
        sha, branch = m[2].lower(), "Pinned"
    else:
        # Resolve HEAD through Git without REST quota or user credentials.
        try:
            with tempfile.TemporaryDirectory() as cwd:
                output = subprocess.check_output(
                    [
                        "git",
                        "-c",
                        "credential.helper=",
                        "ls-remote",
                        "--symref",
                        "https://github.com/" + name + ".git",
                        "HEAD",
                    ],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=25,
                    cwd=cwd,
                    env={
                        "PATH": os.environ["PATH"],
                        "HOME": cwd,
                        "GIT_CONFIG_NOSYSTEM": "1",
                        "GIT_TERMINAL_PROMPT": "0",
                    },
                )
            head = re.search(r"^([a-f0-9]{40})\s+HEAD$", output, re.M)
            ref = re.search(r"^ref: refs/heads/(.+)\s+HEAD$", output, re.M)
            if not head:
                raise HTTPException(400, "No commit found. Check the default branch.")
            sha = head[1]
            branch = ref[1] if ref else "HEAD"
        except (OSError, subprocess.SubprocessError):
            raise HTTPException(
                502,
                "Cannot resolve this public repository. Check the URL, network and Git installation.",
            )
    with db() as c:
        c.execute(
            "insert or ignore into projects(name,sha,branch) values(?,?,?)",
            (name, sha, branch),
        )
        return dict(
            c.execute(
                "select * from projects where name=? and sha=?", (name, sha)
            ).fetchone()
        )


@app.get("/api/projects")
def projects():
    with db() as c:
        return [dict(r) for r in c.execute("select * from projects order by id desc")]


@app.get("/api/projects/{pid}")
def details(pid: int):
    p = require(pid)
    with db() as c:
        p["files"] = [
            json.loads(r[0])
            for r in c.execute(
                "select info from files where project=? order by path", (pid,)
            )
        ]
        for f in p["files"]:
            f.pop("file_issues", None)
        p["history"] = [
            dict(
                id=r[0],
                created=r[1],
                question=json.loads(r[2])["question"][:120],
                ask=json.loads(r[2]).get("ask", False),
            )
            for r in c.execute(
                "select id,created,answer from history where project=? order by id desc",
                (pid,),
            )
        ]
        p["vectors"] = c.execute(
            "select count(*) from vectors where project=?", (pid,)
        ).fetchone()[0]
        p["feedback"] = dict(
            c.execute("select issue,status from feedback where project=?", (pid,))
        )
    return p


@app.post("/api/projects/{pid}/retry")
def retry(pid: int):
    require(pid)
    with db() as c:
        c.execute(
            "update projects set state='Queued',done=0 where id=? and state in ('Ready','Partial','Failed')",
            (pid,),
        )
    return project(pid)


@app.delete("/api/projects/{pid}")
def remove(pid: int):
    with db() as c:
        if not c.execute(
            "delete from projects where id=? and state in ('Ready','Partial','Failed')",
            (pid,),
        ).rowcount:
            raise HTTPException(409, "Wait for the scan to finish.")
    return {"deleted": True}


@app.post("/api/projects/{pid}/feedback")
def feedback(pid: int, req: Feedback):
    require(pid)
    with db() as c:
        c.execute(
            "insert or replace into feedback values(?,?,?)",
            (pid, req.issue, req.status),
        )
    return req


@app.get("/api/projects/{pid}/source")
def source(pid: int, path: str):
    with db() as c:
        row = c.execute(
            "select source from files where project=? and path=?", (pid, path)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Unknown source")
        return {"source": row[0]}


@app.post("/api/debug/analyze")
def debug(req: Query):
    if not require(req.repo_id)["ready"]:
        raise HTTPException(409, "Index not ready")
    if not req.error.strip():
        raise HTTPException(400, "Paste an error or question")
    with db() as c:
        files = {
            r[0]: dict(json.loads(r[1]), source=r[2])
            for r in c.execute(
                "select path,info,source from files where project=? and source!=''",
                (req.repo_id,),
            )
        }
    context = []
    parent = req.parent
    for _ in range(4):
        if parent is None:
            break
        try:
            prior = history(req.repo_id, parent)
        except HTTPException:
            if not context:
                raise
            break
        context.insert(
            0,
            dict(
                id=parent,
                question=prior["question"][:350],
                summary=(prior.get("explanation") or prior["cause"])[:300],
                symbols=[r["symbol"] for r in prior["refs"] if r.get("symbol")][:3],
            ),
        )
        parent = prior.get("parent")
    answer = diagnose(files, req.error, req.ask, req.ai, req.repo_id, context)
    answer.update(parent=req.parent)
    answer.pop("context", None)
    with db() as c:
        answer["id"] = c.execute(
            "insert into history(project,answer) values(?,?)",
            (req.repo_id, json.dumps(answer)),
        ).lastrowid
    return answer


@app.get("/api/projects/{pid}/history/{hid}")
def history(pid: int, hid: int):
    with db() as c:
        row = c.execute(
            "select answer from history where project=? and id=?", (pid, hid)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Investigation not found")
        answer = dict(json.loads(row[0]), id=hid)
    parent = answer.get("parent")
    if parent:
        with db() as c:
            previous = c.execute(
                "select answer from history where project=? and id=?", (pid, parent)
            ).fetchone()
            if previous:
                answer["previous"] = json.loads(previous[0])["question"][:250]
    return answer


@app.delete("/api/projects/{pid}/history/{hid}")
def forget(pid: int, hid: int):
    with db() as c:
        c.execute("delete from history where project=? and id=?", (pid, hid))
    return {"deleted": True}


class Edit(BaseModel):
    path: str
    start: int
    end: int
    text: str = Field(max_length=12000)


class Proposal(BaseModel):
    mode: Literal["rules", "ai", "preview", "verify", "agent"]
    edits: list[Edit] = Field(default_factory=list, max_length=8)
    runner: Literal["python", "node"] = "python"
    script: str = Field(default="", max_length=6000)
    guard: str = Field(default="", max_length=6000)
    digest: str = ""


@app.post("/api/projects/{pid}/history/{hid}/patch")
def patch_report(pid: int, hid: int, req: Proposal):
    p = require(pid)
    answer = history(pid, hid)
    with db() as c:
        files = dict(
            c.execute(
                "select path,source from files where project=? and (source!='' or json_extract(info,'$.status')='Checked')",
                (pid,),
            )
        )
    try:
        script = req.script
        origin = req.mode
        if req.mode == "ai":
            edits, script, origin = reviewed_draft(files, answer, req.runner)
            if req.script.strip():
                script = req.script
        elif req.mode == "rules":
            edits, script = suggest(files, answer)
        else:
            edits = [e.model_dump() for e in req.edits]
        allowed = {r["path"] for r in answer["refs"]}
        if any(e["path"] not in allowed for e in edits):
            raise ValueError("Only cited files can be patched.")
        diff, changed = preview(files, edits)
        digest = hashlib.sha256((p["sha"] + diff).encode()).hexdigest()
        result = dict(
            diff=diff,
            origin=origin,
            edits=edits,
            digest=digest,
            sha=p["sha"],
            script=redact(script),
            runner=req.runner,
        )
        if req.mode in ("agent", "verify"):
            if req.digest != digest:
                raise ValueError(
                    "Patch changed. Review the new diff before running tests."
                )
            result["verification"] = verify(
                files, changed, req.runner, script, req.guard
            )
            if req.mode == "agent":
                report = investigate(
                    files,
                    answer,
                    req.runner,
                    script,
                    req.guard,
                    diff,
                    result["verification"],
                )
                result.update(report.pop("winner", {}))
                result["digest"] = hashlib.sha256(
                    (p["sha"] + result["diff"]).encode()
                ).hexdigest()
                result["agent"] = report
        answer.pop("previous", None)
        answer.pop("id", None)
        answer["proposal"] = result
        with db() as c:
            c.execute(
                "update history set answer=? where project=? and id=?",
                (json.dumps(answer), pid, hid),
            )
        return result
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


dist = Path(__file__).resolve().parents[3] / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
