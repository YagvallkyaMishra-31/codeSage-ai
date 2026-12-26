# Historical callback and name resolution checks

[Baseline](base.json) at 5c6fde6 matched 2 of 10 cases. [Candidate](latest.json) at 7a12508 matched 10 of 10. The two undefined-name cases passed both times. All eight late-binding cases required enabling Ruff B023. A likely finding means a callback can read a later loop value if deferred. Invocation timing still needs confirmation.

[Manifest](../../../backend/paired_cases.json) contains the repository, parent, fix, path, SHA-256 hashes, rule and 1-based inclusive source window for each pair. Search terms targeted Python late-binding bugs and F821. The projects were new to this evaluation. We excluded a C++ change and an import relocation without a clear missing name, substituting an LSST regression. The detector was frozen before inspecting the patches. Windows were assigned from the diffs before scoring. This selection favors known rules and is not representative of arbitrary bugs.

A hit requires the selected diagnostic in the original window and its absence in the same window after the upstream edit. The same function may move across lines. We reviewed the changes manually. The harness only scans one source file at a time. No upstream code was executed, patches generated or model calls made.

The fixed CourtListener file retained eight B023 diagnostics in other deferred callbacks. The django-reusable file retained four in a different callback assigned with setattr. These are unverified captures, not twelve confirmed defects. Multiple variables can share a callback. No general precision estimate follows from these measurements.

From backend with Python 3.12 and local.txt installed run:

```sh
python paired_review.py /tmp/results.json
```

To repeat the baseline copy the same runner and manifest into the baseline backend. Use a shared --cache directory for identical inputs. The script verifies content hashes and records every diagnostic, including those outside the scoring window.
