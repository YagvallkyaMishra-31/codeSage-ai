"""Run exactly the same regression script twice, in separate disposable containers."""

import io
import subprocess
import tarfile
import uuid
import threading
import re
from pathlib import PurePosixPath
from .reason import redact

IMAGES = {"python": "python:3.12-alpine", "node": "node:22-alpine"}
LOCK = threading.BoundedSemaphore(2)


def archive(files, script, runner):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, source in [
            *files.items(),
            (".sage_check.py" if runner == "python" else ".sage_check.cjs", script),
        ]:
            p = PurePosixPath(name)
            if (
                p.is_absolute()
                or ".." in p.parts
                or str(p) != name
                or not name
                or "\\" in name
            ):
                raise ValueError("Invalid source path")
            raw = source.encode()
            if buf.tell() + len(raw) > 32 * 1024**2:
                raise ValueError("Verification is limited to 32 MiB of source.")
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            info.mode = 0o600
            tar.addfile(info, io.BytesIO(raw))
    return buf.getvalue()


def execute(files, script, runner, image):
    name = "codesage-" + uuid.uuid4().hex
    command = (
        "python -B .sage_check.py" if runner == "python" else "node .sage_check.cjs"
    )
    # Only fixed strings reach sh. Source and the reviewed test are regular archive entries.
    args = [
        "docker",
        "run",
        "--name",
        name,
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--pids-limit=40",
        "--cpus=1",
        "--memory=256m",
        "--memory-swap=256m",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
        "--log-driver=none",
        "-i",
        image,
        "sh",
        "-c",
        "cd /tmp && mkdir work && cd work && tar xf - && { "
        + command
        + ' > /tmp/report 2>&1; rc=$?; tail -c 4000 /tmp/report; exit "$rc"; }',
    ]
    try:
        r = subprocess.run(
            args, input=archive(files, script, runner), capture_output=True, timeout=22
        )
        output = redact((r.stdout + r.stderr).decode(errors="replace")[-4000:])
        return dict(code=r.returncode, output=output)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], timeout=8, capture_output=True)
        return dict(code=-1, output="Time limit exceeded")


def verify(original, changed, runner, script, guard=""):
    if runner not in IMAGES or not script.strip():
        raise ValueError("Select a runtime and enter a regression test.")
    if not re.search(r"\bassert\b", script):
        raise ValueError("Include an assertion that demonstrates the defect.")
    if not LOCK.acquire(blocking=False):
        raise ValueError("Verification busy. Retry shortly.")
    try:
        tag = IMAGES[runner]
        image = subprocess.check_output(
            ["docker", "image", "inspect", tag, "--format", "{{.Id}}"],
            timeout=6,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        before = execute(original, script, runner, image)
        after = execute(changed, script, runner, image)
        reproduced = before["code"] == 1 and bool(
            re.search(
                r"(?m)^AssertionError(?:$|:| \[ERR_ASSERTION\])", before["output"]
            )
        )
        state = (
            "Regression passed"
            if reproduced and after["code"] == 0
            else "Patch failed"
            if reproduced
            else "Inconclusive"
        )
        controls = None
        if guard.strip():
            controls = dict(
                before=execute(original, guard, runner, image),
                after=execute(changed, guard, runner, image),
            )
            if controls["before"]["code"] != 0:
                state = "Inconclusive"
            elif controls["after"]["code"] != 0:
                state = "Regression introduced"
        return dict(
            guard=redact(guard),
            controls=controls,
            state=state,
            before=before,
            after=after,
            image=image,
            runner=runner,
            script=redact(script),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(
            f"Local Docker unavailable. Start Docker and install {IMAGES[runner]}. No host execution fallback."
        ) from exc
    finally:
        LOCK.release()
