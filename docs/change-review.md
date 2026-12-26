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

A local agent can consume --json and route on the exit code. Check tests, incomplete and unchecked_changes independently. Existing findings never automatically block a change. New or edited unsupported paths, including documentation, can yield incomplete. Static analysis checks both snapshots, including unchanged callers. File-level impact is inferred from imports and unique symbol name matches. These are possible dependencies. Findings match by Git rename, enclosing symbol names, rule, title and trimmed statement with duplicate counts. Moves across functions and rewritten lines can be misclassified. No longer reported does not prove fixed.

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

## Studio dashboard

Open **Review changes** in Studio. Choose two finished snapshots of one repository, then select Compare. Import different full commit URLs on the home page if only one revision is available. Alternatively load a local CLI JSON report (up to 12 MiB). The report viewer runs in the browser. Imported reports are claims from the report author, without signature verification.

Use the finding groups to distinguish introduced issues from earlier ones, inspect potential callers and download unverified patch suggestions. Snapshot comparison uses stored source, so renames appear as removal and addition. Unsupported file contents are unavailable for comparison. Use the CLI for Git rename detection and complete changed-path lists. Rescan both snapshots with the same analyzer version before comparing.

Expand the Docker panel to run one assertion script against both revisions. You can also generate a test by naming a function and supplying its JSON argument array. This executes the base module in Docker twice. Check the captured output against intended behavior and edit the assertion before running on both commits. A changed output may be intentional. Output equality alone cannot detect changes in side effects, scheduling or timing.

## Generate a characterization test locally

Use a trusted module with a deterministic JSON result, a top-level Python function or a named CommonJS export. Relative imports and third-party dependencies may require a manually written test. The generated script may contain private input and output. Keep it local.

```sh
./codesage review --repo "$project" --base main --generate src/pricing.py total '[100, 20]' > /tmp/pricing_check.py
./codesage review --repo "$project" --base main --head HEAD --test /tmp/pricing_check.py
```

## Read-only MCP access

Use an absolute executable path with a local stdio client. The single tool review_changes accepts base and optionally head. It returns a static Markdown report. Agents cannot supply another checkout, execute tests, publish comments or edit files through this tool. Only connect a client authorized to read the selected repository. The client may forward results to its own model provider.

```json
{"mcpServers":{"codesage":{"command":"/absolute/path/to/codeSage-ai/codesage","args":["mcp","--repo","/absolute/path/to/project"]}}}
```

## Optional GitHub summary

After fetching the PR and checking the report locally, adding --post-to OWNER/REPO to a review with --pr NUMBER explicitly publishes one summary through the authenticated GitHub CLI. Each invocation posts a new comment. It checks the open PR head and merge base before sending commit IDs, totals and test states. No source excerpts or test scripts are included. Avoid passing the flag when previewing. A review can exit 1 or 2 even after publication.

## Integration validation

- The dashboard was exercised in Chrome using the historical wait_random file pair. It displayed the diff, generated a baseline example, reproduced the scheduling failure with a separate heartbeat assertion and loaded a CLI report at mobile width.
- Python and Node baseline generation ran in local Docker. The existing boltons and is-number targeted repair checks passed, along with the eight-file history replay. These are known regression cases.
- The MCP tool was invoked over stdio against two CodeSage commits. GitHub publication was tested with simulated responses only.
- The independent multi-category holdout and external usability pilot remain open. These integration checks do not establish generalized accuracy.
