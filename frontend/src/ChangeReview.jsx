import { useState } from "react";
import { GitCompareArrows, Download, ArrowRight } from "lucide-react";
import "./review.css";

function save(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const groups = {
  introduced: "New findings",
  existing: "Existing",
  no_longer_reported: "No longer reported",
};
function Results({ r }) {
  const [group, setGroup] = useState("introduced");
  const [query, setQuery] = useState("");
  const findings = r[group].filter((d) =>
    (d.path + " " + d.rule + " " + d.title)
      .toLowerCase()
      .includes(query.toLowerCase()),
  );
  return (
    <section className="reviewResults">
      <div className="row">
        <div>
          <small>
            {r.repository || "Local report"} · {r.base.slice(0, 10)} →{" "}
            {r.head.slice(0, 10)}
          </small>
          <h2>{r.decision}</h2>
        </div>
        <button
          disabled={!!r.stale}
          onClick={() =>
            save("codesage-review.json", JSON.stringify(r, null, 2))
          }
        >
          <Download size={16} /> Export JSON
        </button>
      </div>
      {r.incomplete && (
        <p className="notice">
          Coverage is incomplete. Check skipped paths before merging.
        </p>
      )}
      <h3>Runtime evidence</h3>
      {r.stale ? (
        <p role="status">
          Previous runtime evidence cleared. Rerun the test or compare again to
          export static findings only.
        </p>
      ) : (
        !r.tests.length && <p>Static analysis only. No tests ran.</p>
      )}
      {r.tests.map((t, i) => (
        <article key={i}>
          <strong>{t.state}</strong>{" "}
          {t.reason || [t.runner, t.base + " → " + t.head].join(" · ")}
          {t.origin && <p>First observed failure · {t.origin}</p>}
          <small>{t.test_sha256 && "Test SHA-256 " + t.test_sha256}</small>
        </article>
      ))}
      <div className="reviewGrid">
        {Object.entries(groups).map(([k, label]) => (
          <button
            key={k}
            aria-pressed={group === k}
            onClick={() => setGroup(k)}
          >
            {label}
            <b>{r[k].length}</b>
          </button>
        ))}
      </div>
      <input
        type="search"
        placeholder="Filter by path, rule or title"
        aria-label="Filter findings"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {!findings.length && <p>No matching findings in this group.</p>}
      {findings.map((d, i) => (
        <article key={i}>
          <small>
            {d.severity} · {d.rule} · {d.path}:{d.line}
          </small>
          <h3>{d.title}</h3>
          <p>{d.reason}</p>
          {d.fix && group !== "no_longer_reported" && (
            <p>
              <b>Suggested fix</b> · {d.fix}
            </p>
          )}
          {d.similar_revision && <p>Similar finding · {d.similar_revision}</p>}
          {d.unverified_diff && (
            <details>
              <summary>Inspect unverified patch</summary>
              <pre>{d.unverified_diff}</pre>
              <button onClick={() => save("proposal.patch", d.unverified_diff)}>
                Download patch
              </button>
            </details>
          )}
        </article>
      ))}
      <details>
        <summary>Changed paths ({r.changed.length})</summary>
        {r.changed.map((p) => (
          <div key={p}>
            {p} {r.unchecked_changes.includes(p) && " · unchecked"}
          </div>
        ))}
      </details>
      {["base", "head"].map((side) => (
        <details key={side}>
          <summary>
            {side} · Possible callers ({r.possible_callers[side].length}) and
            coverage
          </summary>
          {r.possible_callers[side].map((e, i) => (
            <div key={i}>
              {e.caller} → {e.depends_on}
            </div>
          ))}
          <p>Imports and name matches can be ambiguous.</p>
          <pre>{JSON.stringify(r.coverage[side], null, 2)}</pre>
        </details>
      ))}
    </section>
  );
}
export default function ChangeReview({ repos, api }) {
  const eligible = repos.filter((p) => ["Ready", "Partial"].includes(p.state));
  const [head, setHead] = useState(""),
    [base, setBase] = useState(""),
    [report, setReport] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [script, setScript] = useState(""),
    [runner, setRunner] = useState("python");
  const target = eligible.find((p) => String(p.id) === head);
  const options = eligible.filter(
    (p) => p.name === target?.name && p.id !== target.id,
  );
  function invalidateRuntime() {
    setReport((previous) =>
      previous?.tests.length
        ? {
            ...previous,
            tests: [],
            stale: true,
            decision: "Test changed · run again",
          }
        : previous,
    );
  }
  async function draft(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const inputs = Object.fromEntries(new FormData(event.currentTarget));
    try {
      const result = await api("review/example", {
        ...inputs,
        base: Number(base),
      });
      invalidateRuntime();
      setRunner(result.runner);
      setScript(result.script);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function run(test) {
    setBusy(true);
    setError("");
    setReport(null);
    try {
      setReport(
        await api("review", {
          head: Number(head),
          base: Number(base),
          runner,
          script: test ? script : "",
          suggest: true,
        }),
      );
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function load(e) {
    const file = e.target.files[0];
    if (!file) return;
    setReport(null);
    setError("");
    e.target.value = "";
    try {
      if (file.size > 12 * 1024 * 1024) throw Error();
      const r = JSON.parse(await file.text());
      if (
        ![r.base, r.head, r.decision].every((x) => typeof x === "string") ||
        ![
          ...Object.keys(groups),
          "changed",
          "unchecked_changes",
          "tests",
        ].every((k) => Array.isArray(r[k])) ||
        !["base", "head"].every(
          (k) => r.coverage?.[k] && Array.isArray(r.possible_callers?.[k]),
        )
      )
        throw Error();
      const fields = [
        "title",
        "path",
        "rule",
        "reason",
        "severity",
        "fix",
        "unverified_diff",
        "similar_revision",
        "origin",
        "state",
        "caller",
        "depends_on",
        "runner",
        "base",
        "head",
        "test_sha256",
      ];
      if (
        (r.repository !== undefined && typeof r.repository !== "string") ||
        ![...r.changed, ...r.unchecked_changes].every(
          (p) => typeof p === "string",
        ) ||
        ![
          ...r.tests,
          ...r.possible_callers.base,
          ...r.possible_callers.head,
          ...Object.keys(groups).flatMap((k) => r[k]),
        ].every(
          (v) =>
            v &&
            typeof v === "object" &&
            fields.every((k) => v[k] === undefined || typeof v[k] === "string"),
        )
      )
        throw Error();
      setHead("");
      setBase("");
      setReport(r);
    } catch {
      setError("Choose a CodeSage JSON report under 12 MiB.");
    }
  }
  return (
    <div className="review">
      <div className="row">
        <span className="tag">
          <GitCompareArrows size={18} /> Change review
        </span>
        <a href="#">Manage snapshots</a>
      </div>
      <h1>What changed?</h1>
      <p>
        Compare two saved commits or open a report from{" "}
        <code>codesage review --json</code>.
      </p>
      <fieldset disabled={busy}>
        <div className="reviewPair">
          <label>
            Head revision
            <select
              value={head}
              onChange={(e) => {
                setHead(e.target.value);
                setScript("");
                setBase("");
                setReport(null);
              }}
            >
              <option value="">Select repository and head</option>
              {eligible.map((p) => (
                <option value={p.id} key={p.id}>
                  {p.name} · {p.sha.slice(0, 10)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Base revision
            <select
              disabled={!options.length}
              value={base}
              onChange={(e) => {
                setBase(e.target.value);
                setScript("");
                setReport(null);
              }}
            >
              <option value="">Select earlier commit</option>
              {options.map((p) => (
                <option value={p.id} key={p.id}>
                  {p.sha.slice(0, 12)}
                </option>
              ))}
            </select>
          </label>
          <button disabled={!base} onClick={() => run(false)}>
            {busy ? "Checking…" : "Compare"}
            <ArrowRight size={16} />
          </button>
        </div>
        {(!eligible.length || (target && !options.length)) && (
          <p>
            Connect two commit URLs from the same GitHub repository on the home
            page.
          </p>
        )}
        <details>
          <summary>Run a reviewed assertion in Docker</summary>
          <form onSubmit={draft}>
            <p>
              Optional · Capture an example from a trusted base function. Docker
              runs it twice. Review the expected value before comparing
              revisions.
            </p>
            <div className="reviewPair">
              <label>
                Source path
                <input required name="path" placeholder="src/math.py" />
              </label>
              <label>
                Function
                <input required name="function" placeholder="total" />
              </label>
              <label>
                Arguments (JSON)
                <input required name="arguments" defaultValue="[]" />
              </label>
            </div>
            <button disabled={!base}>Generate test in Docker</button>
          </form>
          <select
            aria-label="Runtime"
            value={runner}
            onChange={(e) => {
              invalidateRuntime();
              setRunner(e.target.value);
            }}
          >
            <option value="python">Python</option>
            <option value="node">Node</option>
          </select>
          <textarea
            maxLength={6000}
            aria-label="Assertion script"
            placeholder="Paste a standalone assertion script"
            value={script}
            onChange={(e) => {
              invalidateRuntime();
              setScript(e.target.value);
            }}
          />
          <button disabled={!base || !script.trim()} onClick={() => run(true)}>
            Run on both revisions
          </button>
        </details>
        <label>
          Open a local report{" "}
          <input type="file" accept=".json" onChange={load} />
        </label>
      </fieldset>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {report && <Results r={report} />}
    </div>
  );
}
