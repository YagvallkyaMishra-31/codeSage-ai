# CodeSage AI | Product and engineering plan

**Engineering handoff · See deployment decision below**

A developer connects a GitHub repository once. CodeSage maps the selected revision, automatically checks it for observable defects and helps the developer investigate a specific failure while the broader scan runs. The measure of success is how quickly a developer can verify a cause and decide on a fix.

## 1. Scope and product decisions

Start with public GitHub repositories, one selected repository and commit per investigation, and Python tracebacks end to end. Add JavaScript and TypeScript next, including the React client in this project. Inventory other languages from day one and show what analysis is missing. These are proposed delivery choices. If most target users work in Node, move that language pack first. Keep the first pilot single-user and local. Deploy to multiple users only after access isolation and storage tests pass.

“Understand the repository” means accounting for the entire tracked tree at a commit, locating supported definitions and their relationships, and retrieving relevant code on demand. It does not imply that every runtime path is known. A reference to a dynamic call must remain unresolved if the target cannot be established.

**Defer** automatic commits, pull requests, private repositories, global chat, cross-repository search, health grades and autonomous execution of imported code. Preserve the existing UI components where useful. Keep explanations and follow-up questions attached to a finding or diagnosis.

## 2. User experience

### A. Connect

Home contains a GitHub URL field, **Analyze repository**, and recent repositories with last analyzed commit and status. Show the default branch, resolved commit, supported languages and any external model data transfer before analysis. Allow local-only operation with deterministic checks if AI is unavailable. Reject invalid or inaccessible URLs with a specific recovery action. Opening an existing commit reuses its ready index. **Check for updates** compares the latest branch tip and offers a new scan without overwriting prior evidence.

### B. Repository workspace

Keep the repository, branch and short commit visible. Make **Diagnose an error** the primary action. Example layout with illustrative data follows.

    acme / orders     main @ 92ae4c1                       Check for updates
    Code index ready · 84 of 86 Python files parsed · See 2 failures
    Automatic checks running · 53 of 84 parsed files checked

    [ Paste traceback, error message or failing test output             ]
    [ Diagnose error ]

    Findings (2)           Code map           Investigations
    High   Confirmed   Empty order crashes checkout    checkout.py:64
    Medium Likely      Retry can duplicate an item     retry.py:31

Use independent progress for indexing and checks. Enable diagnosis as soon as the source and symbol index is usable. If the implicated file failed to parse, show raw source when available and disclose limited context. Show skipped, unsupported and failed paths with reasons. Zero results with complete coverage reads “No bugs found by the completed checks.” A timeout reads “Scan incomplete” with a retry action. Never display a clean result for an unstarted scan.

**Code map** starts with entry points, modules, important dependencies and tests. Selecting a symbol reveals definitions, callers, callees and source. Every generated description links to supporting code. Start with a searchable tree and small local dependency views. A full graph of thousands of nodes is low priority.

**Findings** are grouped by impact and evidence. Include trigger, observed or predicted behavior, expected behavior with its source, affected path, highlighted lines, minimal fix and regression test. Let users mark a finding helpful, incorrect or resolved. Preserve decisions against the original commit. Require a new check before labeling a fix verified.

### C. Diagnosis

Show the conclusion first. Keep logs, retrieved snippets and alternate explanations expandable. Use immutable source permalinks and distinguish where the exception surfaced from where the invalid state originated.

**Illustrative case using the existing CodeSage failure**

- **Input** — SQLite reports “cannot commit transaction - SQL statements in progress” during repository connection.
- **Where it fails** — the commit in backend/app/services/repo_service.py inside connect_repository.
- **Why** — INSERT … RETURNING id leaves a pending result. The SQLite adapter exposes lastrowid but leaves that result unread. The commit fails before indexing starts.
- **Proposed fix** — consume the returned ID in the SQLite adapter and expose it through the same interface as the PostgreSQL adapter. Check both repository and file inserts.
- **How to verify** — connect a one-file fixture, confirm one persisted repository and one indexed file, restart, then retrieve that file. Test both database adapters separately.
- **Evidence status** — SQLite failure reproduced during discovery. Proposed patch untested. A production result must include exact source ranges from the indexed revision.

When given only a generic error such as “undefined”, ask for the stack trace or failing operation. If the trace points at a different version, show the mismatch and offer revision selection. Never infer an exact line from a weak similarity match.

## 3. Engineering work packages

### P0 · Restore ingestion and make failures observable

**Start in** backend/app/database/db.py, services/repo_service.py, services/indexing_service.py and api/repo_routes.py.

1. Add failing integration tests for connect and file insertion using real SQLite and a local Git fixture. Mock only network and model boundaries. Normalize returned-ID handling across adapters. Roll back failed transactions before recording failure in a fresh transaction.
2. Resolve a commit and isolate checkouts by owner, repository and revision. Never delete another checkout with the same basename. Validate GitHub URLs, enforce size and time budgets, and avoid following symlinks outside checkout.
3. Persist job stage, attempt, lease expiry, heartbeat, counts and actionable errors. Use a separate worker with a database-backed job table for the pilot. Claim jobs atomically and retry idempotently. Publish each completed index atomically. Preserve the last good revision on failure.
4. Keep CPU-heavy parsing and embeddings off the API event loop. Replace unconditional success counts with actual outcomes. Add dependency readiness and stage timings. Keep process liveness separate.

**Exit test** — one-file repository connects, indexes and survives restart. Duplicate requests reuse work. Two owners with the same repository name stay separate. An interrupted job resumes or ends with a visible failure. No infinite polling.

### P1 · Build repository context and direct source navigation

**Start in** services/parser_service.py, services/code_graph_service.py, rag/chunking.py, rag/vector_store.py and services/search_service.py.

- Inventory tracked files with path, content hash, language, outcome and reason. Include manifests, tests, routes and relevant configuration. Exclude secrets, binaries, vendored and generated content from model input. Keep inventory counts.
- Parse Python using its AST. Add a TypeScript compiler-based analyzer for JS/TS in the next language milestone. Store qualified names, signatures, imports, definitions and 1-based inclusive source ranges. Keep original text. Split oversized symbols with parent identity and absolute locations.
- Resolve imports, references and calls where supported. Record how each edge was established. Keep uncertain targets separate. Cache summaries by content hash and model version. Invalidate affected relationships when imports change.
- Resolve paths, line numbers, exact symbols and error strings first. Expand relevant callers, callees and tests. Use semantic search for remaining questions. Allow multiple ranges from one file. Apply repository and revision filters before ranking. A missing vector index must leave direct lookup operational.

**Exit test** — navigate from a known route to a service, database call and associated test. Verify ranges against original source including a function after line 500. Include duplicate filenames, identical symbol names, unsupported files and a missing embedding provider.

### P2 · Ship the pasted-error workflow

**Start in** frontend/src/pages/DebugAssistant.jsx, RootCauseAnalysis.jsx, backend/app/api/debug_routes.py, services/debug_service.py and services/activity_service.py.

1. Make the diagnosis form call /api/debug/analyze with error, repository and revision. Keep /api/chat/ask for follow-ups scoped to the investigation. Persist the diagnosis using the selected database before reporting success. Open results by durable URL after refresh.
2. Parse traceback chains and map project frames to relative paths. Preserve external frames as context. Retrieve the exact failing statement, surrounding symbol, upstream inputs, callers and related tests. Trace a value backward only across supported edges.
3. Ask the model for a structured diagnosis constrained to retrieved source IDs. Validate paths, line ranges and cited excerpts against the snapshot. Reject unsupported citations. Return competing hypotheses or request missing evidence when cause is ambiguous.
4. Present the smallest proposed diff and regression test. Check diff applicability against a disposable copy without executing project code. Label separately whether the patch applies, whether tests ran and whether they passed. Redact sensitive log values before storage or inference. Provide deletion.

**Exit test** — a three-file traceback lands on the crash statement and identifies the upstream defect with citations. A stale trace, ambiguous basename or missing provider produces an honest partial result. History reloads after restart. Switching repositories clears prior context.

### P3 · Automatically detect defects

**Start in** backend/app/services/analysis_service.py, api/analysis_routes.py and frontend/src/pages/RepoDetail.jsx.

Run automatically after P1 indexing. This work can proceed alongside P2 once the source-range contract is stable.

- Begin with deterministic diagnostics such as syntax failures, clearly undefined names and incompatible internal call arguments where the target can be resolved. Add type diagnostics when project configuration permits. Suppress style findings from the bug list.
- Build an evidence packet for each candidate. Include relevant branches, caller contract, guards and tests. Ask the model to challenge the claim and identify a concrete triggering input. Check for contradictory evidence before publishing.
- **Confirmed** requires a reproducible failing case on the same revision or a conclusive deterministic diagnostic within supported semantics. **Likely** requires a specific trigger and an evidenced path with an explicit remaining assumption. Keep speculative candidates out of the default list. Severity measures impact independently.
- Remove the minimum finding quota and hardcoded health grades. Deduplicate by rule, symbol and cause. Show coverage by check, including timeouts. Preserve previous scan results until replacement completes. Do not execute imported tests or build scripts in the API process.

**Exit test** — seeded defects produce actionable findings with valid locations. Their corrected twins produce none for those defects. Clean fixtures may return zero. Provider outages preserve deterministic findings and visible coverage.

### P4 · Verification and expansion

Add opt-in test execution only in disposable isolated workers with no host credentials, restricted network, resource limits and explicit command policy. Record baseline failure and patched result against the same test and environment. Require the original failure to disappear and report any regressions. Then expand JS/TS support, incremental rescans and private GitHub access according to pilot demand.

## 4. Contracts to agree before UI and backend work diverge

| Record | Required information |
|---|---|
| Snapshot | Repository identity, owner scope, branch, commit SHA, index version, created time |
| Job | Snapshot, stage, state, attempt, heartbeat, total, succeeded, failed, skipped, reason |
| Source reference | Snapshot, relative path, symbol, start and end line, content hash |
| Finding | Snapshot, rule, severity, evidence level, trigger, expected and actual behavior, references, fix, test, disposition |
| Diagnosis | Snapshot, redacted input, crash references, cause references, explanation, uncertainty, proposed diff, verification state |

Extend existing endpoints compatibly. Connect returns a job and snapshot ID. Status exposes index and scan separately. Issues and summary require a snapshot. Debug returns a persisted diagnosis ID and structured result. Add source-range lookup and diagnosis-by-ID. Reanalysis checks the same snapshot. Refreshing fetches a new revision. Scope every read and artifact to the authorized repository.

Keep React, FastAPI and the existing provider abstraction. Use SQLite locally and test PostgreSQL before hosted rollout. Use a single configured embedding implementation in the worker. Keep FAISS rebuildable from versioned source data. Make Settings reflect actual provider readiness and data destination. Treat repository text as untrusted data and prevent model output from invoking commands.

## 5. Proposed pilot release gates

These are targets to validate, not measurements of current performance. Freeze fixtures and expected answers before tuning. Keep an unseen holdout set. Record parser, rule, model and prompt versions.

| Test | Proposed gate |
|---|---|
| Index completeness | Every tracked path has an outcome. Every published citation resolves to the selected revision. |
| Error localization | On 30 supported, unambiguous tracebacks, at least 27 correct crash locations and 24 correct root-cause symbols, judged separately. |
| Uncertainty | On 10 ambiguous or stale inputs, zero invented exact locations. |
| Automatic detection | On 20 known defects and their corrected twins, detect at least 14 defects and achieve at least 90% precision among published findings. Review every false positive. |
| Fix quality | On 10 reproducible cases, at least 8 proposed fixes pass the targeted regression test without breaking the fixture suite in a controlled evaluation environment. |
| Resilience | All restart, duplicate request, missing provider, failed file and cross-repository isolation tests pass. |

Measure time to first usable index, diagnosis latency, inference cost and user-rated correctness by repository size. Set latency and cost budgets after benchmarking on the intended hardware. Review misses and false positives before adding features.

**First demo** — run CodeSage against a pinned copy of its own backend. Show the repository map, paste the SQLite failure, navigate between the commit and database wrapper, inspect the proposed fix and regression test, then reload the saved investigation. Separately show automatic detection on a seeded defect and its clean twin. The traceback-assisted diagnosis and unprompted scan are evaluated independently.

## Deployment decision · GitHub-hosted checks and local diagnostics

**Primary release:** distribute CodeSage as a version-pinned GitHub Action. Each adopting repository runs a fresh standard Ubuntu runner on pull requests. Use the read-only contents permission, a bounded job duration, a trusted analyzer version and a GitHub step summary. Review the common ancestor and head commits. Never run the PR's installation scripts, tests, model, or modified checker in this static review. Start advisory. Enable blocking only after the repository owner reviews coverage and false positives.

**Local release:** retain the CLI, MCP, Studio, optional Ollama and opt-in Docker for private investigations and runtime evidence on the developer's machine. The maintainer's laptop must be able to stay powered off. No personal tunnel, self-hosted runner, shared database, hosted model or central FastAPI deployment. The old Render blueprint is outside this deployment path.

**Cost and privacy:** use standard public GitHub-hosted runners. For private repositories the adopting owner must review quotas and budgets or choose local-only use. Never collect source or telemetry centrally. GitHub stores the workflow logs and summary under repository access rules. Do not upload raw source or test scripts. See [GitHub billing](https://docs.github.com/en/actions/concepts/billing-and-usage).

**Alternatives considered:** a centralized SaaS would need compute, user isolation and operational funding. A browser-only engine would lose the current Python and Docker workflow. Local installation alone adds setup friction. Use static hosting later for documentation and a sample report viewer only.

**Release sequence**
1. Validate the hosted action on a standard runner and publish a SHA-pinned consumer workflow with least privilege. Confirm that a deliberate new diagnostic and an unsupported change have different outcomes.
2. Pilot the pinned workflow on a public PR, including edits to the checker itself. Confirm a new push cancels superseded checks. Keep PR comments and runtime execution out of the default workflow.
3. Measure runner time, false positives and skipped coverage on independent projects. Preserve the original diagnosis, bug detection and repair gates. A successful static job does not count as runtime reproduction.
4. Ship signed or integrity-checked CLI distributions, guided MCP setup and an independent static documentation site after pilot feedback. Keep public and local paths usable without paid inference.
