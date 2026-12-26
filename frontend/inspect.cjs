const ts = require("typescript");
const name = process.argv[2];
const source = require("node:fs").readFileSync(0, "utf8");
const file = ts.createSourceFile(name, source, ts.ScriptTarget.Latest, true);
const symbols = [],
  imports = [];
const line = (pos) => file.getLineAndCharacterOfPosition(pos).line + 1;
const requests = [],
  returns = [],
  issues = [];
function endpoint(node) {
  const [url, options] = node.arguments;
  if (!url || !ts.isStringLiteral(url) || !url.text.startsWith("/api/")) return;
  const callee = node.expression.getText(file);
  let method;
  if (callee === "fetch") {
    method = "GET";
    if (options) {
      if (!ts.isObjectLiteralExpression(options)) return;
      for (const prop of options.properties) {
        if (
          !ts.isPropertyAssignment(prop) ||
          ts.isComputedPropertyName(prop.name)
        )
          return;
        if (prop.name.text === "method") {
          if (!ts.isStringLiteral(prop.initializer)) return;
          method = prop.initializer.text.toUpperCase();
        }
      }
    }
  } else if (/^axios\.(get|post|put|delete|patch)$/.test(callee))
    method = callee.slice(6).toUpperCase();
  if (["GET", "POST", "PUT", "DELETE", "PATCH"].includes(method))
    requests.push({
      url: url.text.split(/[?#]/)[0],
      method,
      line: line(node.getStart(file)),
    });
}
// Only ignore deliberate double-negation displays, never branches or nested predicates.
const loggedCoercions = new Set();
function unwrap(node) {
  while (ts.isParenthesizedExpression(node)) node = node.expression;
  return node;
}
function isNot(node) {
  return (
    ts.isPrefixUnaryExpression(node) &&
    node.operator === ts.SyntaxKind.ExclamationToken
  );
}
function walk(node, parent) {
  if (ts.isReturnStatement(node)) returns.push(line(node.getStart(file)));
  if (
    (ts.isPropertyAccessExpression(node) ||
      ts.isElementAccessExpression(node)) &&
    !node.questionDotToken
  ) {
    let base = node.expression;
    while (ts.isParenthesizedExpression(base)) base = base.expression;
    if (base.kind === ts.SyntaxKind.NullKeyword || ts.isVoidExpression(base)) {
      issues.push({
        line: line(node.getStart(file)),
        message: "Property access on a nullish literal",
        code: "null-access",
        syntax: false,
      });
    }
  }
  if (ts.isImportDeclaration(node)) imports.push(node.moduleSpecifier.text);
  if (ts.isCallExpression(node)) {
    endpoint(node);
    if (/^console\.(log|debug|info)$/.test(node.expression.getText(file))) {
      for (const arg of node.arguments) {
        const outer = unwrap(arg);
        if (!isNot(outer)) continue;
        const inner = unwrap(outer.operand);
        if (!isNot(inner)) continue;
        loggedCoercions.add(inner.operand.getStart(file));
        loggedCoercions.add(unwrap(inner.operand).getStart(file));
      }
    }
    const callee = node.expression.getText(file).split(".").pop();
    if (callee === "require" && node.arguments[0]?.text)
      imports.push(node.arguments[0].text);
    if (parent && !parent.calls.includes(callee)) parent.calls.push(callee);
  }
  if (ts.isFunctionLike(node) || ts.isClassDeclaration(node)) {
    const id = node.name || node.parent?.name;
    parent = {
      name: id?.getText(file) || "(anonymous)",
      line: line(node.getStart(file)),
      end: line(node.end),
      calls: [],
      routes: [],
    };
    symbols.push(parent);
  }
  ts.forEachChild(node, (child) => walk(child, parent));
}
walk(file);
// A single-file program avoids loading repository configs, plugins or dependencies.
const options = {
  target: ts.ScriptTarget.ESNext,
  jsx: ts.JsxEmit.Preserve,
  allowJs: true,
  checkJs: true,
  noResolve: true,
  noLib: true,
  types: [],
  noEmit: true,
};
const host = ts.createCompilerHost(options);
// A single-file program has no React types. JSX keys are framework attributes.
const jsxTypes = ts.createSourceFile(
  "/__codesage_jsx.d.ts",
  "declare namespace JSX { interface IntrinsicAttributes { key?: unknown } }",
  ts.ScriptTarget.Latest,
  true,
);
host.getSourceFile = (p) =>
  p === name ? file : p === jsxTypes.fileName ? jsxTypes : undefined;
host.fileExists = (p) => p === name;
host.readFile = (p) => (p === name ? source : undefined);
const program = ts.createProgram([name, jsxTypes.fileName], options, host);
const syntax = program.getSyntacticDiagnostics(file);
const semantic = syntax.length
  ? []
  : program
      .getSemanticDiagnostics(file)
      .filter(
        (d) => !([2872, 2873].includes(d.code) && loggedCoercions.has(d.start)),
      )
      .filter((d) =>
        [2300, 2322, 2345, 2448, 2451, 2554, 2588, 1117, 2872, 2873].includes(
          d.code,
        ),
      );
const errors = [...syntax, ...semantic]
  .filter((d) => d.file && d.start != null)
  .map((d) => ({
    line: Math.min(
      line(d.start),
      source.replace(/\r?\n$/, "").split("\n").length,
    ),
    message: ts.flattenDiagnosticMessageText(d.messageText, " "),
    code: d.code,
    syntax: syntax.includes(d),
  }));
console.log(
  JSON.stringify({
    symbols,
    imports,
    errors: [...errors, ...issues],
    requests,
    returns,
  }),
);
