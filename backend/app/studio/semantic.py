"""Optional on-demand semantic reranking of symbol candidates using local Ollama."""

import httpx
import re


def rank(files, question, url, redact):
    hints = set(re.findall(r"[a-z]{3,}", question.lower()))
    entries = []
    for f in files.values():
        lines = f["source"].splitlines()
        for s in f["symbols"]:
            text = f["path"] + " " + s["name"] + " " + " ".join(s["calls"][:10])
            score = len(set(re.findall(r"[a-z]{3,}", text.lower())) & hints)
            entries.append(
                (
                    score,
                    f["path"],
                    s["line"],
                    redact(
                        text
                        + " "
                        + " ".join(lines[s["line"] - 1 : s["line"] + 2])[:300]
                    ),
                )
            )
    best = sorted(entries, reverse=True)[:32]
    if not best:
        return []
    res = httpx.post(
        url + "/api/embed",
        json={
            "model": "nomic-embed-text",
            "input": ["search_query: " + question[:600]]
            + ["search_document: " + r[3] for r in best],
        },
        timeout=18,
        trust_env=False,
    )
    res.raise_for_status()
    q, *vectors = res.json()["embeddings"]
    scores = [
        (sum(x * y for x, y in zip(q, v)), p, i)
        for v, (_, p, i, _) in zip(vectors, best)
    ]
    return sorted(scores, reverse=True)[:2]
