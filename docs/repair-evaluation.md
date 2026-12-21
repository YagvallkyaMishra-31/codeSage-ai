# Local repair evaluation

Run from backend after following the README installation and Docker steps.

```sh
.venv/bin/python evaluate.py
```

The harness downloads immutable archives from GitHub, indexes supported source, checks the expected diagnostic, searches the indexed snapshot using a symptom query, and generates a rule-based edit. It checks the diff with Git, rechecks the diagnostic, runs the same test on original and patched code, then runs the test against a later upstream revision. It fails if the wrong file is edited, the diagnostic survives, the baseline assertion is absent or either positive check fails. Scripts and revisions are in [evaluate.py](../backend/evaluate.py).

| Repository and input revision | Focus | Original | Local patch | Upstream control |
| --- | --- | --- | --- | --- |
| [boltons](https://github.com/mahmoud/boltons/tree/6e0ab7b09acb71ba9d8f2412d6a01a3bda98af5f) | Escape punctuation when building a regex character class so a backslash separates words | Assertion failed | Passed | [Passed](https://github.com/mahmoud/boltons/tree/f387b64c4b7c4267ea94bcfcd229923ab2f598ea) |
| [is-number](https://github.com/jonschlinkert/is-number/tree/222706136b9cae1d11aaf8173f5ce8fbaa32c70e) | Reject booleans and dates while retaining numeric strings and zero | Assertion failed | Passed | [Passed](https://github.com/jonschlinkert/is-number/tree/98e8ff1da1a89f93d1397a24d7413ed15421c139) |

The queries contain known identifiers. The rules were developed with these historical examples, so these are regression cases, not an unseen benchmark. The two scripts do not run the full upstream suites. No patch was sent to either upstream project.

In the browser, the CodeSage snapshot at ca023c3 mapped backend/app/services/repo_service.py line 29 to get_db in backend/app/database/db.py line 410. Automated fixtures separately cover a three-file Python alias chain with an upstream None return, TypeScript alias resolution, and JavaScript assignment tracing.

Static analysis is best effort. Re-exports, dynamic dispatch, bundler aliases, generated files and source maps can leave an edge unresolved. Line numbers alone cannot prove that a pasted stack came from the selected commit. Model-generated edits and explanations require review.
