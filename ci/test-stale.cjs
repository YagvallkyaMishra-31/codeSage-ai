// Exercise the built Studio UI with deterministic review responses. No Docker or credentials.
const assert = require("node:assert/strict");
const { chromium } = require("playwright-core");
const path = require("node:path");
const fs = require("node:fs");

async function test() {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(6000);
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.route("**/*", (route) => {
      const url = new URL(route.request().url());
      const name = url.pathname;
      if (!name.startsWith("/api/")) {
        const asset = path.resolve(
          __dirname,
          "../frontend/dist",
          name === "/" ? "index.html" : name.slice(1),
        );
        return fs.existsSync(asset)
          ? route.fulfill({ path: asset })
          : route.abort();
      }
      if (name === "/api/projects")
        return route.fulfill({
          json: [1, 2].map((id) => ({
            id,
            state: "Ready",
            name: "org/test",
            sha: String(id).repeat(40),
          })),
        });
      if (name === "/api/review/example")
        return route.fulfill({
          json: { script: "assert 2 + 2 == 4", runner: "python" },
        });
      if (name === "/api/review") {
        const { script, runner } = route.request().postDataJSON();
        return route.fulfill({
          json: {
            base: "aaa",
            head: "bbb",
            decision: "Review required",
            introduced: [
              {
                title: "Static finding",
                path: "test.py",
                line: 3,
                rule: "test",
              },
            ],
            existing: [],
            no_longer_reported: [],
            changed: ["test.py"],
            unchecked_changes: [],
            possible_callers: { base: [], head: [] },
            coverage: { base: {}, head: {} },
            tests: script
              ? [
                  {
                    state: "control passed",
                    base: "pass",
                    head: "pass",
                    runner,
                  },
                ]
              : [],
          },
        });
      }
      return route.fulfill({ json: {} });
    });
    await page.goto("http://localhost/#review");
    await page.locator("select").nth(0).selectOption("2");
    await page.locator("select").nth(1).selectOption("1");
    const click = (text) => page.getByText(text, { exact: true }).click();
    await click("Run a reviewed assertion in Docker");
    const script = page.getByLabel("Assertion script");
    const download = page.getByText("Export JSON");
    const result = page.getByText("control passed");
    async function run() {
      await click("Run on both revisions");
      await result.waitFor();
      assert(await download.isEnabled());
    }
    async function invalid() {
      await page.getByText("Test changed · run again").waitFor();
      assert(!(await result.isVisible()));
      assert(await download.isDisabled());
      assert(await page.getByText("Static finding", {exact:true}).isVisible());
    }
    await script.fill("assert True");
    await run();
    await script.fill("assert False");
    await invalid();
    await run();
    await page.getByLabel("Runtime").selectOption("node");
    await invalid();
    await run();
    await page.locator("[name=path]").fill("test.py");
    await page.locator("[name=function]").fill("calculate");
    await click("Generate test in Docker");
    await invalid();
    await click("Compare");
    await page.getByText("Static analysis only.", { exact: false }).waitFor();
    assert(await download.isEnabled());
    assert.deepEqual(errors, []);
    console.log(
      "Stale test, runtime, generated example, export and reset checks passed",
    );
  } finally {
    await browser.close();
  }
}
test().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
