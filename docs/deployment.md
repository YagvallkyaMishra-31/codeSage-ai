# Deploy CodeSage without a maintainer server

The [GitHub Action](../action.yml) runs inside each adopting repository's workflow. CodeSage does not receive uploads or require an always-on laptop. No API keys, inference service, Docker daemon or personal access token are needed for this static check. The local Studio remains a separate, optional tool.

## Install on a repository

1. Copy [codesage.yml](../.github/workflows/codesage.yml) into the target repository at `.github/workflows/codesage.yml`. Keep the pinned action references. Enable GitHub Actions and allow those references under the repository's policy.
2. Merge the workflow and open or update a non-draft pull request. Fork contributions may need approval. Under Actions, open **CodeSage PR review** and read the job summary. The comparison uses the common ancestor and the pull request head. It requires full history.
3. Check new findings and skipped files. Use [the local workflow](change-review.md) to reproduce a suspected regression with reviewed tests. No source is sent to a CodeSage server. File names, diagnostic text and coverage can appear in GitHub's summary.
4. After reviewing advisory results, consider a stricter policy. Configure a required status check in branch protection separately if desired. Do not require a draft-only skipped job to run.

| Policy | New findings | Incomplete coverage only | Setup or analyzer error |
|---|---|---|---|
| report (default) | Summary | Summary | Job fails |
| findings | Job fails | Summary | Job fails |
| strict | Job fails | Job fails | Job fails |

Strict mode also blocks unsupported changed paths such as Markdown files. Outputs are decision, introduced and incomplete. A green report job can still contain new findings. No tests from the target project are run. The scanner checks Python and JS/TS source within its archive and file limits. It can miss dynamic behavior. Large histories and repositories may exceed the 15-minute limit. GitHub Actions installation of the action downloads its trusted dependencies and uses no target build scripts. Keep the standard hosted runner, read-only permissions, disabled credential persistence and pull_request event. Never grant write tokens or secrets to untrusted PR workflows.

## Operations and rollout

- Public repositories using standard GitHub-hosted runners qualify for free compute under [GitHub's billing rules](https://docs.github.com/en/actions/concepts/billing-and-usage). A private repository's owner should check included minutes, spending controls and any storage costs before enabling. Local CLI use avoids GitHub runner charges.
- To stop future checks, disable the workflow in the adopting repository. To roll back, restore a previous reviewed action SHA. To upgrade, change the pin in a reviewed pull request after the distribution tests pass. No automatic publication to GitHub Marketplace is needed.
- [Hosted validation](https://github.com/YagvallkyaMishra-31/codeSage-ai/actions/runs/51977392201) exercised the composite action on Ubuntu and tested advisory, findings and strict policies on temporary Python and TypeScript revisions. This validates deployment mechanics. It is separate from the [accuracy evidence](accuracy/README.md).
- The legacy Render blueprint is not used. The next distribution work is a public PR pilot, a packaged CLI and a static demo. No machine should expose its local Studio, SQLite data or Ollama endpoint publicly.

## Pilot and standalone package

[PR #1](https://github.com/YagvallkyaMishra-31/codeSage-ai/pull/1) exercised the original pinned workflow on a real change in CodeSage itself. The [PR check](https://github.com/YagvallkyaMishra-31/codeSage-ai/actions/runs/51978409125) and [post-merge scanner validation](https://github.com/YagvallkyaMishra-31/codeSage-ai/actions/runs/51978546572) passed. The consumer workflow now pins the tested merge. External pilots and cancellation on rapid updates still need validation.

For an isolated installation from a checked-out release run `uv tool install .` from the root, then `codesage setup-js` for JavaScript and TypeScript. Alternatively run `python -m pip install .` in a dedicated virtual environment. For MCP use the installed executable with arguments `mcp --repo /absolute/path`. The CLI stores optional memory and parser files under SAGE_HOME or ~/.codesage. Setup replaces node_modules in its dedicated parser directory. Studio continues using its separate workspace.

Build a source distribution and wheel with `uv build`. Install the wheel into an empty environment, activate it, run `codesage setup-js`, then run `python ci/test_installed.py`. This checks the packaged parser and both entrypoints from a temporary checkout. No public Python package registry is required.

## Public website

[CodeSage on GitHub Pages](https://yagvallkyamishra-31.github.io/codeSage-ai/) serves only the static contents of website/. Pushes to main affecting the site or demo checks run the [Pages workflow](../.github/workflows/pages.yml). The deployment job uses GitHub's short-lived identity. No DNS, billing credentials, personal server, third-party fonts, model or analytics service are required.

Preview with `python3 -m http.server 8080 --directory website` and run `node ci/test-demo.cjs` to check the examples. The browser displays and executes predetermined JavaScript functions with fixed input sets. Explanations and suggested edits are authored examples, separate from actual repository analysis. Never put credentials, repository archives or user reports under website/.
