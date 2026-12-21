# CodeSage AI

Trace a Python or Node error to a specific GitHub revision, inspect the surrounding source, and review automatic checks locally. Designed for one developer on one machine. No paid API, cloud database or hosted worker is required.

## Run

Install Node 22 with npm and either uv or Python 3.10–3.12 with pip. Use SQLite 3.35+ for RETURNING support. On macOS or Linux run from this directory:

```sh
./start.sh
```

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

1. Paste a public https://github.com/owner/repository URL. CodeSage retrieves the default branch HEAD via the unauthenticated GitHub API and downloads the commit archive. Repeating a URL reuses that revision. Check for updates to import a new revision. Rescan retries the pinned revision.
2. Open **Explorer** for paths, supported symbols, imports, Python route decorators and possible calls. Name matches are navigation hints. They cannot prove runtime dispatch.
3. Open **Findings** for Python syntax, selected Ruff diagnostics, positional argument counts, literal zero divisors, and a narrow SQLite cursor check. JS and TS diagnostics use an isolated single-file TypeScript program with selected local diagnostics. Cross-module type resolution is out of scope. A green scan means the checks finished, not proof of correctness.
4. Paste the full traceback in **Debug**. Inspect the mapped source and compare your running commit. Missing, stale or ambiguous frames may need more context. Use **Ask** for symbol and text search with optional local semantic matching over up to 32 candidate symbols. Validate generated explanations independently.
5. **History** stores investigations by revision. Remove them individually or delete the whole snapshot. Review logs for secrets before submission. Pattern redaction is best effort. Local data is unencrypted under backend/data/studio, configurable with SAGE_HOME.

## Implementation and limits

The local entry points are backend/app/studio/api.py and frontend/src/Studio.jsx. The earlier app.main, cloud configuration and old pages are legacy and are not used by start.sh. Run one API instance per data directory. A supervised local worker uses SQLite to resume interrupted jobs. A scan publishes raw source first and then atomically replaces results. Unchanged analyzed files can be reused across revisions.

Only public GitHub archives are supported. Archives are limited to 64 MiB compressed, 192 MiB expanded and 25,000 entries. Individual source files above 500 KiB, links, unsupported types and excluded directories are listed separately. Large projects can be slow. The analyzer never installs target dependencies, executes imported code or applies generated patches. SQLite diff previews are syntax checked only. Verify patches in your own test environment. Keep the service on loopback.

## Checks

From frontend run npm run lint and npm run build. From backend with the virtual environment active run:

```sh
python -m unittest discover -s tests -v
ruff check app/studio tests
```

See the [product and engineering roadmap](docs/CodeSage-Product-and-Engineering-Plan.md) for planned capabilities and evaluation targets. Targets are not measured release results.
