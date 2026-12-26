"use strict";
const el = (id) => document.getElementById(id);
const tabs = [...document.querySelectorAll(".switcher button")];
let selected = 0,
  phase = 0;
function reset(index) {
  selected = index;
  phase = 0;
  tabs.forEach((button, i) =>
    button.setAttribute("aria-pressed", String(i === index)),
  );
  el("sample").replaceChildren(
    ...examples[index].tests.map(([name], i) => new Option(name, String(i))),
  );
  render();
}
function source(fn) {
  const lines = fn.toString().split("\n");
  const indent = lines.at(-1).search(/\S/);
  return lines.map((line, i) => (i ? line.slice(indent) : line));
}
function draw(example) {
  const old = source(example.original),
    next = source(example.repaired);
  const showPatch = phase >= 2;
  el("code").replaceChildren();
  function row(label, text, kind = "") {
    const span = document.createElement("span");
    const number = document.createElement("b");
    number.textContent = label;
    span.className = kind;
    span.append(number);
    for (const part of text.split(
      /\b(function|return|const|for|var|let|of)\b/,
    )) {
      if (!kind && /^(function|return|const|for|var|let|of)$/.test(part)) {
        const token = document.createElement("strong");
        token.textContent = part;
        span.append(token);
      } else span.append(part);
    }
    el("code").append(span);
  }
  old.forEach((line, i) => {
    if (line === next[i]) row(i + 1, line);
    else {
      row(showPatch ? "−" : i + 1, line, "minus");
      if (showPatch) row("+", next[i], "plus");
    }
  });
  el("count").textContent = showPatch ? "+1  −1" : "";
}
function render() {
  const example = examples[selected];
  const test = Number(el("sample").value);
  const stringify = JSON.stringify;
  el("path").textContent = example.path;
  draw(example);
  el("state").className = "";
  el("state").textContent = "Potential regression";
  el("title").textContent = example.title;
  el("reason").textContent = phase >= 2 ? example.fix : example.reason;
  el("outcome").textContent = "";
  if (phase === 1 || phase === 3) {
    const fn = phase === 1 ? example.original : example.repaired;
    const results = example.tests.map(([, args, expected]) => {
      const actual = fn(...args);
      return {
        actual,
        expected,
        pass: stringify(actual) === stringify(expected),
      };
    });
    const current = results[test];
    const passed = results.filter((r) => r.pass).length;
    const all = passed === results.length;
    el("state").textContent = all
      ? "All tests passed"
      : results.length - passed + " tests failed";
    if (all) el("state").className = "good";
    el("title").textContent = all
      ? "Fix verified on these inputs"
      : example.title;
    el("outcome").textContent =
      "Expected " +
      stringify(current.expected) +
      " · Got " +
      stringify(current.actual) +
      " · " +
      (current.pass ? "Pass" : "Fail") +
      " (" +
      passed +
      "/" +
      results.length +
      " passed)";
  } else if (phase === 2) {
    el("state").textContent = "Patch ready · unverified";
    el("title").textContent = "Review the proposed fix";
  }
  el("run").textContent = [
    "Run tests",
    "Show fix",
    "Verify fix",
    "Next example →",
  ][phase];
  el("reset").hidden = phase === 0;
}
tabs.forEach((tab, i) => (tab.onclick = () => reset(i)));
el("sample").onchange = render;
el("reset").onclick = () => reset(selected);
el("run").onclick = () => {
  if (phase === 3) return reset((selected + 1) % examples.length);
  phase++;
  render();
};
el("copyCmd").onclick = async () => {
  try {
    await navigator.clipboard.writeText(el("cmd").textContent);
    el("copied").textContent = "Commands copied.";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(el("cmd"));
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    el("copied").textContent =
      "Commands selected. Use your device’s copy command.";
  }
};
reset(0);

const install = el("cmd").textContent.trim().split("\n")[0];
function betaCommand() {
  el("cmd").textContent = [
    install,
    ...(el("includeJS").checked ? ["codesage setup-js"] : []),
    "codesage beta",
  ].join("\n");
  el("copied").textContent = "";
}
el("includeJS").onchange = betaCommand;
betaCommand();
