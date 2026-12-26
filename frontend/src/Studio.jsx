import ChangeReview from "./ChangeReview";
import PatchReview from "./PatchReview";
import { createElement } from "react";
import { useState, useEffect, useCallback } from "react";
import {
  GitBranch,
  ChevronRight,
  ArrowUpRight,
  RefreshCw,
  CodeXml,
  BookOpen,
  History,
  Search,
  ShieldCheck,
  Settings2,
  Trash2,
  Plus,
  FolderGit2,
  TriangleAlert,
  Activity,
} from "lucide-react";
import { useNavigate, useLocation } from "react-router-dom";

async function api(path, body, method) {
  const r = await fetch("/api/" + path, {
    method: method || (body ? "POST" : "GET"),
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Check the supplied input",
    );
  return data;
}
const running = (p) =>
  ["Queued", "Downloading", "Indexing", "Checking"].includes(p?.state);
const github = (p) => "https://github.com/" + p.name;
const tabs = [
  ["Debug", Activity],
  ["Findings", ShieldCheck],
  ["Explorer", CodeXml],
  ["Ask", BookOpen],
  ["History", History],
];
function useLoad(path, delay = 0) {
  const [value, set] = useState(null),
    [error, fail] = useState("");
  const [tick, bump] = useState(0);
  useEffect(() => {
    let valid = true,
      timer;
    async function load() {
      try {
        const data = await api(path);
        if (valid) {
          set({ path, data });
          fail("");
        }
      } catch (e) {
        if (valid) fail(e.message);
      }
      if (valid && delay) timer = setTimeout(load, delay);
    }
    if (path) load();
    return () => {
      valid = false;
      clearTimeout(timer);
    };
  }, [path, delay, tick]);
  return [
    value?.path === path ? value.data : null,
    error,
    useCallback(() => bump((i) => i + 1), []),
  ];
}
export default function Studio() {
  const nav = useNavigate();
  const [id, tab = "Debug", hid] = useLocation().hash.slice(1).split("/");
  const [repos, error, refresh] = useLoad("projects", 3500);
  const [model] = useLoad("status", 15000);
  const [url, setUrl] = useState(""),
    [busy, setBusy] = useState(false),
    [message, fail] = useState("");
  async function connect(e, repo = url) {
    e.preventDefault();
    setBusy(true);
    fail("");
    try {
      const p = await api("repository/connect", { repo_url: repo });
      refresh();
      setUrl("");
      nav("#" + p.id);
      if (String(p.id) === id) fail("Already on the latest commit.");
    } catch (e) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <header>
        <div className="bar">
          <a href="#" className="brand" onClick={() => fail("")}>
            <span>
              <CodeXml size={21} />
            </span>
            CodeSage
          </a>
          <a href="#review">Review changes</a>
          <details>
            <summary>
              <i className={model?.available ? "online" : ""} />
              {model?.available ? model.model : "Local checks"}
              <Settings2 size={16} />
            </summary>
            <aside>
              SQLite · Local workspace
              <br />{" "}
              {model?.available
                ? "Ollama is ready. Enable local AI per request."
                : "Start Ollama with phi3:mini for optional explanations."}{" "}
              Only GitHub downloads require internet. Logs and reports stay on
              this computer.
            </aside>
          </details>
        </div>
      </header>
      <main>
        {(error || message) && <p className="notice">{error || message}</p>}
        {id === "review" ? (
          <ChangeReview repos={repos || []} api={api} />
        ) : id ? (
          <Workspace
            key={id}
            {...{ id, tab, hid, model, connect, busy, refresh }}
          />
        ) : (
          <>
            <section className="hero">
              <div className="tag">
                <GitBranch size={15} /> Repository diagnostics
              </div>
              <h1>Where did it break?</h1>
              <p>
                Connect a public GitHub repository to trace errors, inspect
                calls and check code locally.
              </p>
              <form className="connect" onSubmit={connect}>
                <FolderGit2 />
                <input
                  type="url"
                  required
                  placeholder="https://github.com/owner/repository"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  aria-label="Repository URL"
                />
                <button disabled={busy}>
                  {busy ? "Connecting…" : "Analyze repository"}{" "}
                  <ChevronRight size={17} />
                </button>
              </form>
              <small>
                Python · JavaScript · TypeScript &nbsp; / &nbsp; Default branch
                or full commit URL · Read only
              </small>
            </section>
            <div className="row">
              <h2>Repositories</h2>
              <small>{repos?.length || 0} snapshots</small>
            </div>
            <section className="panel">
              {repos?.length ? (
                repos.map((p) => (
                  <a className="item" key={p.id} href={"#" + p.id}>
                    <FolderGit2 />
                    <div className="grow">
                      <strong>{p.name}</strong>
                      <small>
                        {p.branch} · {p.sha.slice(0, 8)} · {p.done}/{p.total}{" "}
                        processed
                      </small>
                    </div>
                    <span className="badge">{p.state}</span>
                    <ChevronRight size={18} />
                  </a>
                ))
              ) : (
                <p>Your analyzed repositories will appear here.</p>
              )}
            </section>
          </>
        )}
      </main>
    </>
  );
}
function Workspace({ id, tab, hid, model, connect, busy, refresh }) {
  const nav = useNavigate();
  const path = "projects/" + id;
  const [list] = useLoad("projects", 1800);
  const active = running(list?.find((r) => String(r.id) === id));
  const [p, error, reload] = useLoad(path, active || !list ? 1800 : 0);
  const [err, fail] = useState("");
  const [focus, setFocus] = useState(null);
  const [filter, setFilter] = useState("Active");
  const [severity, setSeverity] = useState("All severities");
  const [source] = useLoad(
    focus ? path + "/source?path=" + encodeURIComponent(focus.path) : null,
  );
  async function action(suffix, data, method) {
    try {
      await api(path + suffix, data, method);
      reload();
      refresh();
      if (!suffix) nav("#");
      else if (method === "DELETE") nav("#" + id + "/History");
    } catch (e) {
      fail(e.message);
    }
  }
  if (!p)
    return (
      <p>
        <a href="#">Repositories</a> / {error || "Opening snapshot…"}
      </p>
    );
  const issues = p.files.flatMap((f) =>
    f.issues.map((d) => ({
      ...d,
      path: f.path,
      key: [f.path, d.line, d.rule, d.title].join(":"),
    })),
  );
  const visible = issues
    .filter((d) => {
      const status = p.feedback[d.key] || "Open";
      return (
        (filter === "All findings" ||
          (filter === "Active"
            ? ["Open", "Helpful"].includes(status)
            : status === filter)) &&
        (severity === "All severities" || severity === d.severity)
      );
    })
    .sort(
      (a, b) => Number(b.severity === "high") - Number(a.severity === "high"),
    );
  const limited = p.files.filter((f) => f.limited);
  const checked = p.files.filter(
    (f) => f.status === "Checked" && !f.limited,
  ).length;
  const symbols = p.files.reduce((n, f) => n + f.symbols.length, 0);
  const file = p.files.find((f) => f.path === focus?.path);
  const open = (path, line = 1) => setFocus({ path, line });
  return (
    <>
      <a href="#" className="crumb">
        <Plus size={15} /> Repositories
      </a>
      <div className="row">
        <div>
          <h2>{p.name}</h2>
          <a
            href={github(p) + "/tree/" + p.sha}
            target="_blank"
            rel="noreferrer"
          >
            <GitBranch size={14} />
            {p.branch} · {p.sha.slice(0, 8)} <ArrowUpRight size={14} />
          </a>
        </div>
        <div className="tools">
          <button
            className="light"
            disabled={busy}
            onClick={(e) => connect(e, github(p))}
          >
            Check for updates
          </button>
          <button
            className="light"
            disabled={running(p)}
            onClick={() => action("/retry", {})}
          >
            <RefreshCw size={15} />
            Rescan
          </button>
          <button
            aria-label="Delete snapshot"
            className="light"
            disabled={running(p)}
            onClick={() =>
              confirm(
                "Delete this local snapshot and all its saved investigations?",
              ) && action("", null, "DELETE")
            }
          >
            <Trash2 size={15} />
          </button>
        </div>
      </div>
      {(err || error || p.detail) && (
        <p className="notice">{err || error || p.detail}</p>
      )}
      <div className="stats">
        <div>
          <small>Scan</small>
          <strong>{p.state}</strong>
        </div>
        <div>
          <small>Files checked</small>
          <strong>
            {checked} / {p.files.length}
          </strong>
        </div>
        <div>
          <small>Symbols</small>
          <strong>{symbols}</strong>
        </div>
        <div>
          <small>Findings</small>
          <strong>{issues.length}</strong>
        </div>
      </div>
      {running(p) && (
        <p>
          {p.state} · {p.done} of {p.total} supported files processed{" "}
          <progress max={p.total || 1} value={p.done} />
        </p>
      )}
      <nav>
        {tabs.map(([label, Icon]) => (
          <a
            key={label}
            className={tab === label ? "active" : ""}
            href={"#" + id + "/" + label}
          >
            {createElement(Icon, { size: 16 })}
            {label}
          </a>
        ))}
      </nav>
      {(tab === "Debug" || tab === "Ask") && (
        <Debug
          key={tab}
          {...{ p, model, hid, open, reload }}
          ask={tab === "Ask"}
        />
      )}
      {tab === "Findings" && (
        <>
          <div className="row">
            <strong>
              {visible.length} of {issues.length} findings
            </strong>
            <div className="tools">
              <select
                aria-label="Finding status"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              >
                {[
                  "Active",
                  "All findings",
                  "Open",
                  "Helpful",
                  "Incorrect",
                  "Resolved",
                ].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
              <select
                aria-label="Severity"
                value={severity}
                onChange={(e) => setSeverity(e.target.value)}
              >
                {["All severities", "high", "medium"].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </div>
          </div>
          <p>
            Severity estimates impact. Evidence describes how the finding was
            detected. Open related definitions to check the call or request
            before making a change.
          </p>
          <details>
            <summary>What was checked?</summary>
            <p>
              Python checks include call signatures, discarded coroutines,
              literal edge cases, simple return values and SQLite commits.
              JavaScript and TypeScript checks include syntax, selected type
              errors and literal API methods matched to Flask or FastAPI routes.
              Dynamic calls, proxy rewrites and conditional returns may be
              unresolved.
            </p>
          </details>
          {limited.length > 0 && (
            <p className="notice">
              {limited.length} files require a newer Python parser. See Explorer
              for paths.
            </p>
          )}
          {!!issues.length && !visible.length && (
            <section className="panel">
              No findings match these filters.
            </section>
          )}
          {!issues.length && (
            <section className="panel">
              {p.state === "Ready"
                ? "No bugs found by the completed checks."
                : "No findings available yet. Check scan coverage."}
            </section>
          )}
          {visible.map((d) => (
            <section className="panel" key={d.key}>
              <div className="row">
                <span className="badge warn">
                  <TriangleAlert size={14} />
                  {d.severity && d.severity.toUpperCase() + " · "}
                  {d.level} · {d.rule}
                </span>
                <select
                  value={p.feedback[d.key] || "Open"}
                  onChange={(e) =>
                    action("/feedback", {
                      issue: d.key,
                      status: e.target.value,
                    })
                  }
                >
                  {["Open", "Helpful", "Incorrect", "Resolved"].map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              </div>
              <h3>{d.title}</h3>
              <button className="link" onClick={() => open(d.path, d.line)}>
                {d.path}:{d.line}
              </button>
              <p>{d.reason}</p>
              {d.related?.map((r) => (
                <div key={r.path + r.line} className="chain">
                  <small>Related definition</small>
                  <button className="link" onClick={() => open(r.path, r.line)}>
                    {r.symbol} · {r.path}:{r.line}
                  </button>
                </div>
              ))}
              <strong>Proposed fix</strong>
              <p>{d.fix}</p>
              {d.patch && (
                <>
                  <small>Suggested diff · syntax checked only</small>
                  <pre>{d.patch}</pre>
                </>
              )}
              <small>{d.test}</small>
              <button
                className="light"
                onClick={async () => {
                  try {
                    const result = await api("debug/analyze", {
                      repo_id: p.id,
                      error: "./" + d.path + ":" + d.line + " " + d.title,
                    });
                    reload();
                    nav("#" + id + "/Debug/" + result.id);
                  } catch (e) {
                    fail(e.message);
                  }
                }}
              >
                Investigate and patch
              </button>
            </section>
          ))}
        </>
      )}
      {tab === "History" && (
        <section className="panel">
          {!p.history.length && "No saved investigations."}
          {p.history.map((h) => (
            <div key={h.id} className="item">
              <a
                className="grow"
                href={"#" + id + (h.ask ? "/Ask/" : "/Debug/") + h.id}
              >
                {h.question}
              </a>
              <small>{h.created} UTC</small>
              <button
                className="light"
                aria-label="Delete investigation"
                onClick={() =>
                  confirm("Delete this investigation?") &&
                  action("/history/" + h.id, null, "DELETE")
                }
              >
                <Trash2 size={16} />
              </button>
            </div>
          ))}
        </section>
      )}
      {tab === "Explorer" && <Explorer {...{ p, open }} />}
      {file && (
        <div className="shade" onClick={() => setFocus(null)}>
          <article onClick={(e) => e.stopPropagation()}>
            <div className="row">
              <a
                href={
                  github(p) +
                  "/blob/" +
                  p.sha +
                  "/" +
                  file.path.split("/").map(encodeURIComponent).join("/") +
                  "#L" +
                  focus.line
                }
                target="_blank"
                rel="noreferrer"
              >
                {file.path}:{focus.line} ↗
              </a>
              <button onClick={() => setFocus(null)}>Close</button>
            </div>
            <small>
              {file.imports.length
                ? "Imports · " + file.imports.join(", ")
                : file.status}
            </small>
            <pre>
              {source?.source.split("\n").map((l, i) =>
                Math.abs(i + 1 - focus.line) <= 30 ? (
                  <div
                    key={i}
                    ref={(el) => {
                      if (el && i + 1 === focus.line)
                        el.scrollIntoView({ block: "center" });
                    }}
                    className={i + 1 === focus.line ? "hit" : ""}
                  >
                    {String(i + 1).padStart(4)} {l}
                  </div>
                ) : null,
              )}
            </pre>
            {file.symbols
              .filter((s) => s.line <= focus.line && s.end >= focus.line)
              .map((s, i) => (
                <div key={i}>
                  <strong>
                    {s.name} · {s.line}–{s.end}
                  </strong>
                  <p>Calls · {s.calls.join(", ") || "None detected"}</p>
                  {s.targets.map(([path, line, name]) => (
                    <button
                      className="link"
                      key={name}
                      onClick={() => open(path, line)}
                    >
                      → {name}
                    </button>
                  ))}
                  <p>Possible callers</p>
                  {p.files.flatMap((f) =>
                    f.symbols
                      .filter((t) => t.calls.includes(s.name))
                      .map((t) => (
                        <button
                          className="link"
                          key={f.path + t.line + t.name}
                          onClick={() => open(f.path, t.line)}
                        >
                          {t.name} · {f.path}
                        </button>
                      )),
                  )}
                </div>
              ))}
          </article>
        </div>
      )}
    </>
  );
}
function Explorer({ p, open }) {
  const [q, set] = useState("");
  return (
    <section className="panel">
      <div className="item">
        <Search size={16} />
        <input
          placeholder="Filter paths, imports, routes or symbols"
          value={q}
          onChange={(e) => set(e.target.value)}
        />
      </div>
      {p.files
        .filter((f) =>
          [
            f.path,
            ...f.imports,
            ...f.symbols.flatMap((s) => [s.name, ...s.routes]),
          ]
            .join(" ")
            .toLowerCase()
            .includes(q.toLowerCase()),
        )
        .map((f) => (
          <div key={f.path} className="file">
            <div className="row">
              <button
                className="link"
                disabled={
                  !["Checked", "Pending"].includes(f.status) &&
                  !f.status.startsWith("Failed")
                }
                onClick={() => open(f.path)}
              >
                {f.path}
              </button>
              <small>{f.limited || f.status}</small>
            </div>
            {f.symbols.map((s, i) => (
              <button
                className="chip"
                key={i}
                onClick={() => open(f.path, s.line)}
              >
                {s.routes.join(" ")} {s.name} :{s.line}
              </button>
            ))}
          </div>
        ))}
    </section>
  );
}
function Debug({ p, model, hid, open, reload, ask }) {
  const [q, set] = useState(""),
    [ai, enable] = useState(false),
    [busy, wait] = useState(false),
    [err, fail] = useState("");
  const nav = useNavigate();
  const [a, error] = useLoad(
    hid ? "projects/" + p.id + "/history/" + hid : null,
  );
  async function submit(e) {
    e.preventDefault();
    wait(true);
    fail("");
    try {
      const result = await api("debug/analyze", {
        repo_id: p.id,
        error: q,
        parent: a?.id || null,
        ai,
        ask,
      });
      set("");
      reload();
      nav("#" + p.id + "/" + (ask ? "Ask" : "Debug") + "/" + result.id);
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <>
      <form className="panel" onSubmit={submit}>
        <div className="row">
          <h3>
            {a
              ? "Follow up"
              : ask
                ? "Ask about this revision"
                : "Diagnose an error"}
          </h3>
          {a && (
            <a href={"#" + p.id + (ask ? "/Ask" : "/Debug")}>Start fresh</a>
          )}
        </div>
        {a && (
          <small>
            Continuing from {a.question.slice(0, 120)} · up to four previous
            turns
          </small>
        )}
        <textarea
          required
          maxLength={20000}
          value={q}
          onChange={(e) => set(e.target.value)}
          placeholder={
            ask
              ? "Where is repository registration handled?"
              : "Paste the full traceback or error, including file paths and line numbers…"
          }
        />
        <div className="row">
          <label>
            <input
              type="checkbox"
              checked={ai}
              disabled={!model?.available}
              onChange={(e) => enable(e.target.checked)}
            />{" "}
            Explain with local AI
          </label>
          <button disabled={busy || !p.ready || !q.trim()}>
            {busy ? "Investigating…" : ask ? "Ask CodeSage" : "Diagnose error"}
            <ChevronRight size={16} />
          </button>
        </div>
        <small>
          Saved locally · {p.vectors || 0} cached embeddings · Remove secrets
          before submitting.
        </small>
        {ai && (
          <small>
            The first semantic search builds a local index. Large repositories
            can take a minute.
          </small>
        )}
      </form>
      {(err || error) && <p className="notice">{err || error}</p>}
      {a && (
        <section className="panel">
          {a.previous && (
            <a
              href={"#" + p.id + "/" + (ask ? "Ask" : "Debug") + "/" + a.parent}
            >
              ← {a.previous}
            </a>
          )}
          <h3>{a.title}</h3>
          <pre>{a.question}</pre>
          {a.warnings.map((w, i) => (
            <p key={i} className="notice">
              {w}
            </p>
          ))}
          <p>{a.cause}</p>
          {a.fix && (
            <>
              <strong>Suggested next step</strong>
              <p>{a.fix}</p>
              {a.patch && <pre>{a.patch}</pre>}
              <strong>Suggested regression test</strong>
              <p>{a.test}</p>
            </>
          )}
          {a.explanation && (
            <>
              <strong>
                {a.cause.startsWith("Local check at")
                  ? "Static evidence"
                  : "Local AI hypothesis · verify against source"}
              </strong>
              <p className="prose">
                {a.explanation.split(/(\[\d+\])/).map((part, i) => {
                  const ref =
                    /^\[\d+\]$/.test(part) &&
                    a.refs[Number(part.slice(1, -1)) - 1];
                  return ref ? (
                    <button
                      className="link"
                      key={i}
                      title={ref.path + ":" + ref.line}
                      onClick={() => open(ref.path, ref.line)}
                    >
                      {part}
                    </button>
                  ) : (
                    part
                  );
                })}
              </p>
            </>
          )}
          {a.edges?.length > 0 && (
            <section>
              <h3>Cross-file evidence</h3>
              {a.edges.map((e, i) => (
                <div key={i} className="chain">
                  <button
                    className="link"
                    onClick={() => open(e.caller, e.line)}
                  >
                    {e.caller}:{e.line}
                  </button>{" "}
                  →{" "}
                  <button
                    className="link"
                    onClick={() => open(e.target, e.start)}
                  >
                    {e.name} · {e.target}:{e.start}
                  </button>
                </div>
              ))}
              <small>
                Statically linked calls · dynamic dispatch and runtime values
                may differ.
              </small>
            </section>
          )}
          {a.refs.map((r, i) => (
            <details key={i} open={i === 0}>
              <summary>
                [{i + 1}] {r.kind} · {r.path}:{r.line} {r.symbol}
              </summary>
              <pre>{r.excerpt}</pre>
              <button className="link" onClick={() => open(r.path, r.line)}>
                Open source ↗
              </button>
            </details>
          ))}
          {a.refs.length > 0 && (
            <PatchReview key={a.id} {...{ p, a, api, open, model }} />
          )}
        </section>
      )}
    </>
  );
}
