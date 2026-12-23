# Review AI-generated changes locally

Use the CLI after committing the proposed changes on a branch. It reads commits, including local private checkouts, without sending sources to an LLM or posting anything to GitHub. It ignores staged and unstaged edits. Use an installed CodeSage checkout you trust, separate from the proposed changes. Use the root launcher once to install dependencies. Docker is optional for static analysis.

## Review a branch or GitHub pull request

Run these commands from the CodeSage directory. Substitute your project path and branch names.

```sh
project=/path/to/project
./codesage review --repo "$project" --base main --head HEAD
./codesage review --repo "$project" --base main --head HEAD --json --suggest > report.json
```

To review a GitHub PR locally, fetch its ref and the latest base branch first. Use a fresh fetch before every review. The CLI resolves the merge base for --pr. Normal --base and --head compare exactly the two named commits.

```sh
git -C "$project" fetch origin main +refs/pull/42/head:refs/pull/42/head
./codesage review --repo "$project" --base origin/main --pr 42
```

The Markdown report can be shared manually. The JSON output includes skipped paths and all findings, while Markdown limits findings to 50 and callers to 20 per side. Diffs can include confidential source. Keep reports local unless reviewed.

## Reproduce a failure and check its repair

Supply trusted standalone assertion scripts outside the target tree. Scripts use built-ins and the included source files. Preinstall the local Docker images described in the main README. Tests run in separate network-disabled containers with the same image ID and script hash on both sides. There is no fallback to running the project on the host.

```sh
./codesage investigate --repo "$project" --base last-good --head broken --test /path/to/reproducer.py
./codesage verify --repo "$project" --base broken --head repair --test /path/to/reproducer.py --test /path/to/control.py --remember
```

Python and Node assertion scripts are supported. A pass followed by an assertion failure is evidence of regression. The reverse is a targeted fix. Passing twice is a control. Other outcomes are inconclusive. Verify requires at least one targeted fix. A passing control alone cannot verify a fix. A failure from missing dependencies cannot verify a fix. Tests measure only what their assertions cover. For multiple assertions split them into separate scripts to make failure attribution clear.

Investigate walks up to 32 first-parent changes in chronological order and reports the first observed assertion failure. This can take several minutes. The same assertion script may fail for different reasons. Flaky tests, unrelated assertions and incomplete source can mislead attribution. A merge identifies a first-parent transition. The result does not identify the original author of a change.

## Decisions and integration

| Exit | Meaning |
|---|---|
| 0 | No new issues observed in checked scope. Without --test this is a static result only. |
| 1 | Review required for new findings or a reproduced regression. Inspect coverage too. |
| 2 | Incomplete analysis, inconclusive check, invalid invocation or unavailable dependency. |

A local agent can consume --json and route on the exit code. Check tests, incomplete and unchecked_changes independently. Existing findings never automatically block a change. New or edited unsupported paths, including documentation, can yield incomplete. Static analysis checks both snapshots, including unchanged callers. File-level impact is inferred from imports and unique symbol name matches. These are possible dependencies. Findings match by Git rename, rule, title and trimmed statement with duplicate counts. Moves across functions and rewritten lines can be misclassified. No longer reported does not prove fixed.

--suggest adds independent previews for up to 20 new diagnostics when an exact-site rule applies. Each is checked for syntax and Git applicability. Review each diff and create a candidate commit before verifying it. The CLI never modifies the target checkout. The existing Studio editor remains available for manual edits, local AI suggestions and bounded retries.

--remember stores checkout-specific fingerprints, first observed revisions and test outcomes in reviews.sqlite under SAGE_HOME (default backend/data/studio). Similarity means same path, rule and title. A match does not suppress a finding. Delete that database when CodeSage is stopped to clear CLI memory.

Scope follows Studio archive limits and exclusions. Git archive attributes can omit or transform files. Unsupported files, package installation, full upstream test suites and TypeScript compilation are outside the runtime checker. Use trusted local Git configuration. Never authorize workflows that run a PR's modified checker with secrets.

## Reproducible regression evidence

Run from the project root with the backend environment activated and Docker ready.

```sh
python backend/real_delays.py backend/data/accuracy/delays /tmp/delay-results.json
python backend/review_benchmark.py backend/data/accuracy/delays
```

The second command replays eight hash-checked [historical file pairs](accuracy/delays/README.md) in a temporary Git repository. It combines files from five known projects and places corrected files first to simulate regression. The intermediate commit adds an empty file. These are constructed history transitions, not the original upstream commit graph. The benchmark checks the local first failing revision, then compares the historical failures with the upstream corrections and separately applies one generated diff.

Observed on the local Python 3.12 Alpine Docker image, the scan identified 14 newly introduced blocking sleeps and generated 14 independent previews. The upstream comparison removed all 14 reports. One heartbeat test on wait_random failed on the historical implementation and passed on both the upstream correction and CodeSage's independently generated patch. The latter removed one diagnostic, leaving 13 existing ones. This is a regression suite on known examples, not a fresh accuracy estimate.
