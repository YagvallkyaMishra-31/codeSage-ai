# Detection evaluation

The baseline at `783a861` pinned five new repositories and the mutation procedure before the detector changes at `3fc5217` (frozen). The final version includes changes informed by the historical cases below. All scans ran locally without executing target code or calling a model.

| Measure | Baseline | Frozen | Final |
| --- | ---: | ---: | ---: |
| Targeted Python mutations caught | 6/30 | 30/30 | 30/30 |
| Original control lines with alerts | 0/30 | 0/30 | 0/30 |
| Alerts across 240 checked files in untouched revisions | 8 | 0 | 0 |
| Historical fixes matched with dependencies on Python 3.12 | 1/3 | 1/3 | 3/3 |

## Paired scans

[Baseline](before.json), [frozen](after.json) and [final](final-312.json) share archive hashes, coverage counts and mutation sites. Baseline and frozen used Python 3.10. The final run used 3.12 and a repeat on 3.10 yielded the same counts.

HTTPX (60 files), Starlette (84) and Flask (83) each supplied ten deterministic single-line return mutations. A hit requires the expected rule at the changed line and its absence on the original line. The defect categories were known during development. p-limit (5) and ms (8) contributed untouched files only. Checked counts include tests and examples and do not guarantee that every syntax construct was understood.

Source review of all eight baseline warnings found three HTTPX calls to locally defined functions incorrectly matched to module functions in tests/client/test_async_client.py (99, 111) and tests/client/test_client.py (131). The remaining five flagged exception group builtins available under the declared Python 3.11+ requirements of Starlette (four) and Flask (one). Ruff now targets Python 3.13 globally, which can hide compatibility issues in older projects. Zero alerts cannot establish precision or recall on naturally occurring bugs.

## Historical regression cases

We selected upstream missing-await and undefined-name fixes by issue type. The original single-file [baseline](history-before.json) and [frozen](history-frozen.json) caught only the [Ansible exception variable](https://github.com/ansible/ansible/commit/14bc625c2ce7602f861bff21fff992d8f2f36f87). Both missed [mitmproxy asyncio.sleep](https://github.com/mitmproxy/mitmproxy/commit/aa0cb2ba2f7a6169746f7086937223d83eae3be0) and [Home Assistant's async method](https://github.com/home-assistant/core/commit/1c8ced2c2d307787854990ea6d5b2f3c2ca8ad8b).

We then added standard library coroutine checks and traced constructor annotations into instance attributes. The table compares [baseline](history-312-before.json), [frozen](history-312-frozen.json) and [final](history-312-final.json) with the same Python 3.12 interpreter and Home Assistant coordinator module. Its type alias syntax requires 3.12. Each hit requires the rule on the original line and its absence at that line after the upstream fix. These are file-level regression tests after tuning. They do not establish accuracy on future projects or verify generated patches.

## Reproduce locally

Install dependencies with the root launcher. From backend with the environment activated run

```sh
python accuracy.py /tmp/paired.json
python history_check.py /tmp/history.json --include-dependencies
```

First use downloads public source archives and files into data/accuracy. Omit --include-dependencies to test only the affected files. For comparisons use separate checkouts at the commits above with frontend dependencies installed, copying the current history_check.py into each backend. Compare archive hashes and site lists before comparing totals. Raw results include revision IDs and line numbers.

See also the [real blocking sleep patch benchmark](delays/README.md).

[Ten historical callback and undefined-name file pairs](callbacks/README.md) compare the previous scanner with the B023 candidate.
