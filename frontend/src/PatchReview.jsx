import { useState } from "react";

export default function PatchReview({ p, a, api, open, model }) {
  const [proposal, update] = useState(a.proposal);
  const [edits, setEdits] = useState(a.proposal?.edits || []);
  const [guard, setGuard] = useState(a.proposal?.verification?.guard || "");
  const [script, test] = useState(a.proposal?.script || "");
  const [runner, setRunner] = useState(
    a.proposal?.runner || (a.refs[0].path.endsWith(".py") ? "python" : "node"),
  );
  const [busy, wait] = useState(""),
    [error, fail] = useState("");
  const [ref, select] = useState(0);
  function edit(newEdits) {
    setEdits(newEdits);
    update(null);
  }
  async function run(mode) {
    wait(mode);
    fail("");
    try {
      const result = await api(
        "projects/" + p.id + "/history/" + a.id + "/patch",
        { mode, runner, edits, script, guard, digest: proposal?.digest || "" },
      );
      update(result);
      setEdits(result.edits);
      if (mode === "ai" && result.script && !script.trim()) test(result.script);
    } catch (e) {
      fail(e.message);
    } finally {
      wait("");
    }
  }
  function add() {
    const r = a.refs[ref];
    const line = r.excerpt
      .split("\n")
      .find((s) => s.startsWith(r.line + ": "))
      ?.replace(/^\d+: /, "");
    edit([
      ...edits,
      { path: r.path, start: r.line, end: r.line, text: line || "" },
    ]);
  }
  const v = proposal?.verification;
  return (
    <section className="patch">
      <h3>Patch review</h3>
      <small>
        Changes are made in disposable copies of {p.sha.slice(0, 8)}. Your
        repository stays unchanged.
      </small>
      <fieldset disabled={!!busy}>
        <div className="tools">
          <button onClick={() => run("rules")}>Suggest a fix</button>
          <button
            className="light"
            disabled={!model?.available}
            onClick={() => run("ai")}
          >
            Draft with local AI
          </button>
        </div>
        <div className="tools">
          <select
            aria-label="Evidence to edit"
            value={ref}
            onChange={(e) => select(Number(e.target.value))}
          >
            {a.refs.map((r, i) => (
              <option key={i} value={i}>
                {r.path}:{r.line}
              </option>
            ))}
          </select>
          <button className="light" disabled={edits.length >= 8} onClick={add}>
            Add edit
          </button>
        </div>
        {edits.map((e, i) => {
          function change(key, val) {
            edit(
              edits.map((old, j) => (j === i ? { ...old, [key]: val } : old)),
            );
          }
          return (
            <section key={i} className="change">
              <button className="link" onClick={() => open(e.path, e.start)}>
                {e.path}
              </button>
              <div className="row">
                {["start", "end"].map((k) => (
                  <label key={k}>
                    {k}{" "}
                    <input
                      type="number"
                      min="1"
                      value={e[k]}
                      onChange={(ev) => change(k, Number(ev.target.value))}
                    />
                  </label>
                ))}
                <button
                  className="light"
                  onClick={() => edit(edits.filter((_, j) => j !== i))}
                >
                  Remove
                </button>
              </div>
              <textarea
                aria-label="Replacement source"
                value={e.text}
                onChange={(ev) => change("text", ev.target.value)}
                placeholder="Replace the selected lines. Empty deletes them."
              />
            </section>
          );
        })}
        {edits.length > 0 && !proposal && (
          <button onClick={() => run("preview")}>
            Check syntax and preview diff
          </button>
        )}
        {proposal && (
          <>
            {proposal.origin === "rule-fallback" && (
              <p role="status">
                Local AI could not provide a usable edit. Showing a rule-based
                proposal instead. Verify it before use.
              </p>
            )}
            {proposal.origin === "model-assisted" && (
              <p role="status">
                Local AI used a rule-based suggestion. Review the diff and test
                before running.
              </p>
            )}
            <div className="row">
              <strong>Git apply check passed · syntax checked</strong>
              <a
                download={"codesage-" + p.sha.slice(0, 8) + ".patch"}
                href={
                  "data:text/plain;charset=utf-8," +
                  encodeURIComponent(proposal.diff)
                }
              >
                Download patch
              </a>
            </div>
            <pre>
              {proposal.diff.split("\n").map((l, i) => (
                <div
                  key={i}
                  className={
                    l.startsWith("+")
                      ? "added"
                      : l.startsWith("-")
                        ? "removed"
                        : ""
                  }
                >
                  {l}
                </div>
              ))}
            </pre>
            <div className="row">
              <strong>Regression test</strong>
              <select
                aria-label="Runtime"
                value={runner}
                onChange={(e) => setRunner(e.target.value)}
              >
                <option value="python">Python 3.12</option>
                <option value="node">Node 22</option>
              </select>
            </div>
            <small>
              Review the test before running it. Use built-in assertions and
              local modules only. Separate network-disabled Docker containers
              run identical tests without host mounts. No package installation.
            </small>
            <textarea
              value={script}
              maxLength={6000}
              onChange={(e) => test(e.target.value)}
              aria-label="Regression script"
              placeholder={
                runner === "python"
                  ? "from module import function\nassert function(0) == 0"
                  : "const assert = require('node:assert/strict')\nconst fn = require('./index.js')\nassert.equal(fn(0), 0)"
              }
            />
            <details open={!!guard}>
              <summary>Optional control test · should pass both times</summary>
              <textarea
                aria-label="Control test"
                value={guard}
                onChange={(e) => setGuard(e.target.value)}
                maxLength={6000}
                placeholder="Check existing behavior or run a self-contained test suite."
              />
            </details>
            <button disabled={!script.trim()} onClick={() => run("verify")}>
              Run before and after
            </button>
            <section className="retry">
              <strong>Investigate failed patches</strong>
              <p>
                Run this patch and allow up to two different fixes from source
                rules and local AI. Each retry runs automatically in Docker
                using your unchanged tests. No repository files are written.
              </p>
              <button
                className="light"
                disabled={!script.trim()}
                onClick={() => run("agent")}
              >
                Run with bounded retries
              </button>
              {proposal.agent && (
                <>
                  <h3>{proposal.agent.stop}</h3>
                  {proposal.agent.attempts.map((attempt, i) => (
                    <details key={i}>
                      <summary>
                        {i + 1}. {attempt.method} · {attempt.state}
                      </summary>
                      <p>{attempt.hypothesis}</p>
                      {attempt.diff && <pre>{attempt.diff}</pre>}
                      {attempt.output && <pre>{attempt.output}</pre>}
                    </details>
                  ))}
                </>
              )}
            </section>
            {v && (
              <>
                <h3>
                  {v.script === script &&
                  v.runner === runner &&
                  (v.guard || "") === guard
                    ? v.state
                    : "Previous run · test changed"}
                </h3>
                <small>
                  {v.runner} · {v.image.slice(0, 19)} · Results apply only to
                  the submitted checks
                </small>
                {v.controls && (
                  <details>
                    <summary>
                      Control · before {v.controls.before.code} / after{" "}
                      {v.controls.after.code}
                    </summary>
                    <pre>{v.controls.before.output || "No output"}</pre>
                    <pre>{v.controls.after.output || "No output"}</pre>
                  </details>
                )}
                {["before", "after"].map((k) => (
                  <div key={k}>
                    <strong>
                      {k} · exit {v[k].code}
                    </strong>
                    <pre>{v[k].output || "No output"}</pre>
                  </div>
                ))}
              </>
            )}
          </>
        )}
      </fieldset>
      {busy && (
        <p>
          {busy === "agent"
            ? "Investigating and testing alternatives…"
            : busy === "verify"
              ? "Running isolated checks…"
              : "Preparing patch…"}
        </p>
      )}
      {error && <p className="notice">{error}</p>}
    </section>
  );
}
