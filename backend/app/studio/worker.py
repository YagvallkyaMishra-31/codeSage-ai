"""Single consumer for the local workspace. No working tree, hooks, or project scripts."""

from .store import db, update
from .analyze import JS, inspect_file, link, database_checks, review
import io
import sys
import json
import hashlib
import zipfile
import stat
import time
import traceback
from pathlib import PurePosixPath
import httpx


def download(name, sha):
    data = io.BytesIO()
    with httpx.stream(
        "GET", f"https://codeload.github.com/{name}/zip/{sha}", timeout=45
    ) as r:
        r.raise_for_status()
        for chunk in r.iter_bytes():
            data.write(chunk)
            if data.tell() > 64 * 1024**2:
                raise ValueError("Archive exceeds the 64 MiB local limit")
    return data


def inventory(data):
    rows = []
    with zipfile.ZipFile(data) as z:
        if (
            len(z.filelist) > 25000
            or sum(i.file_size for i in z.filelist) > 192 * 1024**2
        ):
            raise ValueError("Repository exceeds 25k entries or 192 MiB expanded")
        for i in z.filelist:
            if i.is_dir():
                continue
            path = i.filename.partition("/")[2]
            p = PurePosixPath(path)
            reason = ""
            source = ""
            if (
                not path
                or ".." in p.parts
                or p.is_absolute()
                or stat.S_ISLNK(i.external_attr >> 16)
            ):
                reason = "Unsafe path or symlink"
            elif (
                set(p.parts)
                & {
                    ".git",
                    "vendor",
                    "node_modules",
                    "dist",
                    "build",
                    ".venv",
                    "venv",
                    "__pycache__",
                }
                or p.name.startswith(".env")
                or path.endswith((".min.js", ".d.ts"))
            ):
                reason = "Excluded"
            elif i.file_size > 512000:
                reason = "File exceeds 500 KiB"
            elif not path.endswith((".py", *JS)):
                reason = "Unsupported"
            else:
                try:
                    source = z.read(i).decode("utf-8-sig")
                except UnicodeError:
                    reason = "Non UTF-8"
            rows.append(
                dict(
                    path=path,
                    source=source,
                    status=reason or "Pending",
                    symbols=[],
                    imports=[],
                    issues=[],
                    digest=hashlib.sha256(source.encode()).hexdigest(),
                )
            )
    return rows


def publish(pid, files, final):
    with db() as c:
        c.execute("delete from files where project=?", (pid,))
        c.executemany(
            "insert into files values(?,?,?,?)",
            (
                (
                    pid,
                    f["path"],
                    json.dumps({k: v for k, v in f.items() if k != "source"}),
                    f["source"],
                )
                for f in files
            ),
        )
        if final:
            partial = any(
                f["status"].startswith("Failed") or f.get("limited") for f in files
            )
            checked = sum(f["status"] == "Checked" for f in files)
            c.execute(
                "update projects set state=?,ready=1,detail=?,done=total where id=?",
                (
                    "Partial" if partial or not checked else "Ready",
                    "No supported files checked" if not checked else "",
                    pid,
                ),
            )
        else:
            c.execute("update projects set state='Checking',ready=1 where id=?", (pid,))


def run(row, archive=None):
    pid = row["id"]
    files = inventory(archive or download(row["name"], row["sha"]))
    todo = [f for f in files if f["status"] == "Pending"]
    update(pid, state="Indexing", total=len(todo), done=0)
    if not row["ready"]:
        publish(pid, files, False)
    update(pid, state="Checking")
    with db() as c:
        old = {
            r["path"]: json.loads(r["info"])
            for r in c.execute(
                "select path,info from files where project=(select max(id) from projects where name=? and id<? and state='Ready')",
                (row["name"], pid),
            )
        }
    for i, f in enumerate(todo, 1):
        prior = old.get(f["path"])
        try:
            if (
                prior
                and prior["digest"] == f["digest"]
                and prior["status"] == "Checked"
                and prior.get("version") == f"7-{sys.version_info.minor}"
            ):
                f.update(prior)
                f["issues"] = list(f["file_issues"])
            else:
                f["symbols"], f["imports"], f["issues"] = inspect_file(
                    f["path"], f["source"], f
                )
                f.update(
                    status="Checked",
                    version=f"7-{sys.version_info.minor}",
                    file_issues=list(f["issues"]),
                )
        except Exception as e:
            f["status"] = "Failed: " + str(e)[:180]
        update(pid, done=i)
    database_checks(files)
    link(files)
    review(files)
    publish(pid, files, True)


def loop():
    while True:
        with db() as c:
            row = c.execute(
                "update projects set state='Downloading',attempt=attempt+1,detail='',heartbeat=strftime('%s','now') where id=(select min(id) from projects where state='Queued') returning *"
            ).fetchone()
        if not row:
            time.sleep(0.4)
            continue
        try:
            run(row)
        except Exception as e:
            traceback.print_exc()
            update(
                row["id"],
                state="Failed",
                detail=str(e)[:250] or "Download or processing failed. Retry the scan.",
            )
