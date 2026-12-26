# CodeSage AI

**Public beta** · [Try your own repository](docs/beta.md) · [Download the beta](https://github.com/YagvallkyaMishra-31/codeSage-ai/releases/tag/v0.2.1-beta.2) · [Share feedback](https://github.com/YagvallkyaMishra-31/codeSage-ai/issues/new?template=beta.yml)

[Public website](https://yagvallkyamishra-31.github.io/codeSage-ai/) · [Try the interactive demo](https://yagvallkyamishra-31.github.io/codeSage-ai/#demo)

Trace a Python or Node error to a specific GitHub revision, inspect the surrounding source, and review automatic checks locally. Designed for one developer on one machine. No paid API, cloud database or hosted worker is required.

## Install the standalone CLI

Use Python 3.12 and Git. With [uv](https://docs.astral.sh/uv/) installed, run

```sh
uv tool install "git+https://github.com/YagvallkyaMishra-31/codeSage-ai.git@main"
codesage setup-js
codesage review --repo /path/to/project --base main --head HEAD
```

The setup-js step requires Node 22 and npm and is optional for Python-only projects. It installs the pinned TypeScript parser under ~/.codesage. Incomplete analysis is reported if the parser is missing. The CLI includes the read-only MCP tool. The web dashboard uses the separate source launcher below. For reproducible installs replace main with a reviewed commit SHA.

## Run on GitHub

[Install the CodeSage PR review workflow](docs/deployment.md) to run static comparisons on standard GitHub-hosted Linux runners. The default policy is advisory. The maintainer’s computer can stay off. For private repositories check GitHub Actions quotas before enabling.

## Review a change

Compare committed changes from any coding agent or developer. CodeSage separates new findings from existing ones, highlights possible downstream callers and checks reviewed assertions on both revisions in Docker. After installing the dependencies below, try

```sh
./codesage review --repo /path/to/project --base main --head HEAD
```

See the [local review and verification guide](docs/change-review.md) for PRs, JSON reports, suggested patches, first failing commits and benchmark limits.

## Run

Install Git, Node 22 with npm and either uv or Python 3.10–3.12 with pip. Use SQLite 3.35+ for RETURNING support. On macOS or Linux run from this directory:

```sh
./start.sh
```

With uv the launcher uses Python 3.12 in `backend/.runtime/.venv`. Without uv it uses `backend/.venv` and your Python version. Older interpreters can miss cross-file evidence in modules with newer syntax. Rescan saved projects to refresh findings. See the [accuracy report](docs/accuracy/README.md).

Open [CodeSage on localhost](http://127.0.0.1:8765). Stop with Ctrl+C. The first installation downloads packages. On Windows install backend/local.txt into backend/.venv, run npm ci and npm run build inside frontend, then run the following command from backend with the environment activated. This also works for subsequent offline starts after installation.

```sh
python -m uvicorn app.studio.api:app --host 127.0.0.1 --port 8765
```

Optional AI uses Ollama on 127.0.0.1:11434. Run Ollama locally and install models once:

```sh
ollama pull phi3:mini
ollama pull nomic-embed-text
```

Set SAGE_MODEL to another installed local generation model to override phi3:mini. Tick **Explain with local AI** to send the question and selected excerpts to local Ollama. No external model fallback. Search, stack mapping and automatic checks work without Ollama.

## Workflow

1. Paste a public https://github.com/owner/repository URL or a GitHub commit URL with the full 40-character SHA. CodeSage retrieves the default branch HEAD via anonymous Git and downloads the commit archive. Repeating a URL reuses that revision. Check for updates to import a new revision. Rescan retries the pinned revision.
2. Open **Explorer** for paths, supported symbols, imports, Python route decorators and possible calls. Name matches are navigation hints. They cannot prove runtime dispatch.
3. Open **Findings** for Python syntax, selected Ruff diagnostics, call signatures, discarded coroutines, selected cross-file None and zero flows, literal API method mismatches, and a narrow SQLite cursor check. JS and TS diagnostics use an isolated single-file TypeScript program with selected local diagnostics. Cross-module type resolution is out of scope. A green scan means the checks finished, not proof of correctness.
4. Paste the full traceback in **Debug**. Inspect the mapped source and compare your running commit. Missing, stale or ambiguous frames may need more context. Use **Ask** for hybrid retrieval and follow-ups. Click a numbered citation to inspect its source. Validate generated explanations independently.
5. **History** stores investigations by revision. Remove them individually or delete the whole snapshot. Review logs for secrets before submission. Pattern redaction is best effort. Local data is unencrypted under backend/data/studio, configurable with SAGE_HOME.

## Implementation and limits

The local entry points are backend/app/studio/api.py and frontend/src/Studio.jsx. The earlier app.main, cloud configuration and old pages are legacy and are not used by start.sh. Run one API instance per data directory. A supervised local worker uses SQLite to resume interrupted jobs. A scan publishes raw source first and then atomically replaces results. Unchanged analyzed files can be reused across revisions.

Only public GitHub archives are supported. Archives are limited to 64 MiB compressed, 192 MiB expanded and 25,000 entries. Individual source files above 500 KiB, links, unsupported types and excluded directories are listed separately. Large projects can be slow. Automatic indexing never runs target code. Only explicit Docker verification runs submitted scripts against disposable copies. Keep the service on loopback.

## Search, follow-ups and retries

**Ask** and **Debug** retain up to four earlier turns through linked local history on the same snapshot. Use **Start fresh** to reset context. Search combines symbol names, term frequency, exact lines and likely callers and callees. Tracebacks take priority over similarity. Local AI adds Nomic similarity and Phi-3 explanations. Only numbered citations referring to supplied evidence are displayed. A valid reference can still accompany an incorrect inference.

The first AI search builds a persistent SQLite index for up to 4,096 source summaries per snapshot. Queries reuse unchanged embeddings keyed by the local model digest and input content. The first search may take tens of seconds. Partial builds resume on a later search. If Ollama is unavailable the lexical and graph paths still work. Deleting a snapshot removes its vectors.

**Run with bounded retries** is optional. First review the proposed patch, standalone regression script and optional control. This action authorizes automatic execution of up to two alternative patches to cited files in separate local containers. Source rules run first, then local AI if needed. The agent inspects failure frames, checks candidate syntax and Git applicability, rejects duplicate changes, and reruns your original tests unchanged. It stops on a passing check, an inconclusive baseline or exhausted budget. A 150-second retry budget gates new attempts. An in-progress model call or Docker check may finish later. Inspect the log before downloading a winning diff. The local snapshot and GitHub repository stay unchanged.

[Before and after benchmark, method and limitations](docs/benchmarks/README.md)

## Investigate and repair

1. From Findings choose **Investigate and patch**, or paste a Python traceback or Node stack into Debug. The evidence view links assignments, imports, definitions and possible returns across the indexed revision. Follow both ends of a link to inspect its source. Static links do not establish runtime values.
2. Choose **Suggest a fix** for supported rule-based edits or **Draft with local AI** for an Ollama proposal. Review every edit, especially model-generated tests. **Add edit** lets you replace inclusive line ranges in up to eight edits across cited files. Preview validates syntax and runs Git apply checks on temporary files. A preview does not establish correctness.
3. Download the unified diff for manual review. No target branch, remote repository or original snapshot is modified. Check it on the matching revision using `git apply --check path/to/download.patch` before applying.
4. For optional local verification start a local Docker daemon and install the runtimes once:

```sh
docker pull python:3.12-alpine
docker pull node:22-alpine
```

Select Python or Node, enter a standalone test that asserts the expected behavior, and optionally add a control script checking unrelated behavior. **Run before and after** runs each script on fresh source copies in separate containers pinned to the same local image ID. Each has networking disabled, no bind mounts, a read-only root, temporary working storage, dropped capabilities, a non-root user, one CPU, 256 MiB memory and a 22-second timeout. No host fallback. Only run reviewed scripts on a trusted local Docker installation. Containers reduce risk but are not a guarantee against malicious code.

A regression passes when the original produces a recognized assertion failure and the edited version exits successfully. An already passing baseline or unavailable dependency is inconclusive. A previously passing control that fails after the edit overrides success. History retains the latest reviewed proposal and outputs. Results cover only the submitted checks. Tests must use built-ins or included source files. Dependency installation, project build steps, TypeScript transpilation and non-source fixtures are not provided. Verification accepts up to 32 MiB of source. The application is intended for local use and requires no hosted AI account.

See [the reproducible evaluation](docs/repair-evaluation.md) for two pinned real-world cases.

## Checks

From frontend run npm run lint and npm run build. From backend with the virtual environment active run:

```sh
python -m unittest discover -s tests -v
ruff check app/studio tests
```

See the [product and engineering roadmap](docs/CodeSage-Product-and-Engineering-Plan.md) for planned capabilities and evaluation targets. Targets are not measured release results.

Open [Review changes](http://127.0.0.1:8765/#review) after starting Studio to compare saved commits, generate a baseline test in Docker or import a CLI report. The [integration guide](docs/change-review.md) covers read-only MCP access and optional GitHub PR summaries.
