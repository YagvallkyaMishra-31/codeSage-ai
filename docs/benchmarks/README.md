# Retrieval and debugging evaluation

Baseline commit [0fe5c62](https://github.com/YagvallkyaMishra-31/codeSage-ai/commit/0fe5c628f6230c5d899d1b20200ed72a7bb55d2f). The baseline ran before the retrieval and repair changes. Both runs used the same Mac, local Ollama nomic-embed-text and pinned public archives. No hosted inference was used.

## Finding relevant code

Eight questions each on [Click](https://github.com/pallets/click/tree/656c391b60c93f2cb052967f7e9c66a8d678900d) and [Requests](https://github.com/psf/requests/tree/76dfda3dbbe33933fa68700320ad889a3b97aa6a). Each target was defined before changing the retriever. A hit requires a reference to the correct file with its anchor inside the expected function's source lines. The harness checks that each expected range exists. Questions include natural language and named identifiers.

| Search mode | Top 1 | Top 3 | Top 5 | Median search time |
| --- | ---: | ---: | ---: | ---: |
| Baseline without embeddings | 3/16 | 6/16 | 8/16 | 60 ms |
| Updated without embeddings | 8/16 | 12/16 | 12/16 | 72 ms |
| Baseline with embeddings | 3/16 | 6/16 | 8/16 | 515 ms |
| Updated with embeddings | 12/16 | 13/16 | 14/16 | 199 ms |

Index building is included in each first semantic search. Click took 20.87 seconds and Requests took 8.31 seconds. Excluding the first question per repository, median semantic search was 168 ms vs 515 ms before. Without embeddings, the updated search is slower. The small single-run sample cannot establish general accuracy. Timings exclude downloads, source parsing, HTTP UI and answer generation. A retrieved function does not guarantee a correct diagnosis or explanation. No embedding availability warnings occurred.

Raw queries, target ranges, ranks, first five hits and timings are in [before.json](before.json) and [after.json](after.json).

## Recovery after a failed patch

The existing [public regression cases](../repair-evaluation.md) passed 2/2 before and after. They were already used during development. To isolate recovery, the additional harness gave both versions the same deliberately incomplete patches and tests on those two projects. The baseline stopped with two failed assertions. The new loop recovered both on its first source-rule retry. The model retry was disabled for this controlled comparison. These cases measure automated retry behavior on known fixes. They do not establish a general autonomous repair rate or the accuracy of AI patches.

See [baseline](recovery-before.json) and [updated](recovery-after.json) for the exact seed edits, trial states and local image digests.

## Reproduce

With the local dependencies, Ollama embedding model and Docker images in the main README, run from backend:

```sh
.venv/bin/python benchmark.py /tmp/retrieval.json
.venv/bin/python evaluate.py
.venv/bin/python recovery_benchmark.py /tmp/recovery.json
```

To reproduce the baseline, put the same two benchmark scripts in a separate checkout of 0fe5c62 and run the same commands there. The scripts detect the old retrieval signature and the absence of an agent. The retrieval harness uses a fresh temporary database. Downloaded archives are cached under backend/data/bench. Each Docker test uses local source only, without host mounts or container network access.
