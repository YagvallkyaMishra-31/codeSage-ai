# CodeSage public beta

Try one recent change in a Git repository you know well. Compare the results with what you already know about that change. The review is advisory. Use your usual tests before merging.

## Option 1 · Local CLI

Use Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and a checkout with at least two commits. Open a terminal inside your repository. No GitHub login, Docker or AI key is needed for this static check.

```sh
uv tool install --python 3.12 "https://github.com/YagvallkyaMishra-31/codeSage-ai/releases/download/v0.2.1-beta.2/codesage_local_review-0.2.1b2-py3-none-any.whl"
codesage --version
```

If you already have CodeSage in uv, use the same install command with --reinstall. If the command is missing, run `uv tool update-shell` and reopen your terminal. For JavaScript or TypeScript, install Node 22 with npm and run `codesage setup-js` once.

```sh
codesage beta
```

This compares the latest committed revision with its first parent. Staged and uncommitted edits are excluded. For a feature branch, use `codesage beta --base origin/main` with your actual base branch. Fetch missing history for shallow clones. If the last change was documentation only, try `codesage beta --base HEAD~2` when three commits are available. The scanner supports selected Python and JS/TS diagnostics. It does not execute your project tests during this check.

- Exit 0 means no new issues were observed within checked scope.
- Exit 1 means review new findings. Some paths may also be unchecked.
- Exit 2 means incomplete coverage or an error. Read the explanation before relying on the result.

Local source stays in your checkout and temporary analysis memory. No automatic feedback or usage tracking. Installation downloads dependencies. Uninstall via `uv tool uninstall codesage-local-review`. Optional parser files and any saved review memory remain in SAGE_HOME or ~/.codesage.

## Option 2 · GitHub Actions

Download [codesage.yml](https://github.com/YagvallkyaMishra-31/codeSage-ai/releases/download/v0.2.1-beta.2/codesage.yml). Inspect it and commit it as .github/workflows/codesage.yml in a repository where you can manage workflows. Open or update a non-draft pull request. Read **Actions → CodeSage PR review → Summary**. Findings are advisory. Disable or remove that workflow to stop checks.

The workflow runs on GitHub-hosted infrastructure. GitHub retains its logs and summary under the repository's permissions. Standard public runners are free. For private or metered use check the owner's allowance first, or use the local CLI. See [deployment details](deployment.md).

## Share feedback

[Open the beta feedback form](https://github.com/YagvallkyaMishra-31/codeSage-ai/issues/new?template=beta.yml) with a GitHub account. Say what you expected and what actually happened. We welcome missed bugs, incorrect warnings, setup problems, useful catches and clean runs. The counts-only line after “Optional feedback” is optional. It contains version and totals only. Check it before sharing.

**GitHub issues are public.** Never paste private code, tokens, full reports, logs, project names or identifying details. Use invented examples when necessary. Nothing is submitted until you submit the form. Reviewers can [filter beta reports](https://github.com/YagvallkyaMishra-31/codeSage-ai/issues?q=is%3Aissue%20label%3Apublic-beta). This beta uses opt-in reports only. Absence of feedback does not measure usage.

If the form is unavailable, [open a prefilled issue](https://github.com/YagvallkyaMishra-31/codeSage-ai/issues/new?labels=public-beta&title=%5BBeta%5D+&body=Public+issue+%E2%80%94+remove+private+code%2C+credentials%2C+project+names+and+logs+before+submitting.%0A%0AVersion+and+platform%3A%0A%0AExpected%3A%0A%0AObserved%3A%0A%0AWould+you+use+it+again%3F).

[Beta 2 changes and QA coverage](beta-2-qa.md)
