"""Bounded local repair loop. Never change the test oracle or original revision."""

import time
from .patches import suggest, preview
from .verify import verify
from .reason import frames, redact


def investigate(files, answer, runner, script, guard, diff, initial, allow_ai=True):
    attempts = []
    seen = {diff}
    deadline = time.monotonic() + 150
    report = {"attempts": attempts, "stop": "Attempt limit reached"}

    def record(method, proposal, res, hypothesis):
        attempts.append(
            dict(
                method=method,
                diff=proposal,
                state=res["state"],
                hypothesis=hypothesis,
                output=res["after"]["output"][-1200:],
            )
        )

    record("Reviewed patch", diff, initial, answer["cause"])
    latest = initial
    refs = answer["refs"][:]
    for mode in (False, True):
        if latest["state"] not in ("Patch failed", "Regression introduced"):
            report["stop"] = latest["state"]
            break
        if time.monotonic() > deadline or mode and not allow_ai:
            report["stop"] = "Retry budget exhausted"
            break
        failure = (
            latest["controls"]["after"]
            if latest["state"] == "Regression introduced"
            else latest["after"]
        )
        if failure["code"] < 0 or failure["code"] >= 125:
            report["stop"] = "Runner unavailable or resource limit reached"
            break
        # Re-read source around failure frames, restricted to reviewed files.
        evidence = []
        for path, line in frames(failure["output"]):
            paths = {
                r["path"]
                for r in refs
                if path == r["path"] or path.endswith("/" + r["path"])
            }
            if len(paths) != 1:
                continue
            p = paths.pop()
            lines = files[p].splitlines()
            if 1 <= line <= len(lines):
                evidence.append(
                    dict(
                        path=p,
                        line=line,
                        kind="Retry lead",
                        excerpt="\n".join(
                            f"{n}: {lines[n - 1][:200]}"
                            for n in range(
                                max(1, line - 5), min(len(lines), line + 5) + 1
                            )
                        ),
                    )
                )
        question = redact(
            answer["question"][:400]
            + "\nPrevious rejected diff: "
            + next(a["diff"] for a in reversed(attempts) if a["diff"])[:500]
            + "\nKeep the supplied test unchanged: "
            + script[:350]
            + "\nFailure on edited source (locations may shift): "
            + failure["output"][-480:]
        )
        method = "Local AI" if mode else "Source rules"
        try:
            edits, _ = suggest(
                files, dict(answer, question=question, refs=evidence[:2] + refs), mode
            )
            if any(e["path"] not in {r["path"] for r in refs} for e in edits):
                raise ValueError("Unreviewed path")
            candidate, changed = preview(files, edits)
            if candidate in seen:
                raise ValueError("Already attempted this patch.")
            seen.add(candidate)
            if time.monotonic() > deadline:
                report["stop"] = "Time budget exhausted"
                break
            check = verify(files, changed, runner, script, guard)
            if (
                check["image"] != initial["image"]
                or check["before"]["output"] != initial["before"]["output"]
            ):
                report["stop"] = (
                    "Baseline changed. Reproduce the failure before retrying."
                )
                break
            hypothesis = (
                "Correct the control failure"
                if latest["state"] == "Regression introduced"
                else "Address the remaining assertion failure"
            )
            record(
                method,
                candidate,
                check,
                hypothesis
                + " using "
                + str(len(evidence))
                + " mapped failure frames and the original evidence.",
            )
            latest = check
            if check["state"] == "Regression passed":
                report.update(
                    stop="Regression passed",
                    winner=dict(edits=edits, diff=candidate, verification=check),
                )
                break
            if check["state"] == "Inconclusive":
                report["stop"] = "Inconclusive"
                break
        except ValueError as exc:
            attempts.append(
                dict(
                    method=method,
                    state="Skipped",
                    hypothesis=str(exc),
                    diff="",
                    output="",
                )
            )
    return report
