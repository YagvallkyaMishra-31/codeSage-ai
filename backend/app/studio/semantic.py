"""Revision-local, content-addressed vector cache and hybrid source ranking."""

import hashlib
import threading
import math
import re
import time
from array import array
from collections import Counter, defaultdict
import httpx
from .store import db

MODEL = "nomic-embed-text"
LIMIT = 4096
BUILD = threading.Lock()
STOP = set(
    "the a an or and to in is where which how are does function this what on for of with from by can that it why when into be do my".split()
)


def tokens(text):
    parts = re.findall(
        r"[a-z0-9]{2,}", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()
    )
    return [
        w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
        for w in parts
        if w not in STOP
    ]


def documents(files):
    for path, f in files.items():
        lines = f["source"].splitlines()
        for sym in f["symbols"]:
            start = sym["line"]
            if start > len(lines):
                continue
            body = "\n".join(lines[start - 1 : min(sym["end"], start + 45)])[:2400]
            # Avoid indexing entire class bodies a second time.
            if body.lstrip().startswith("class "):
                body = body[:350]
            yield path, start, sym["name"], body, sym.get("targets", [])
        if not f["symbols"]:
            for idx in range(0, len(lines), 40):
                yield path, idx + 1, "", "\n".join(lines[idx : idx + 40])[:1600], []


def embed(client, inputs):
    response = client.post("/api/embed", json={"model": MODEL, "input": inputs})
    response.raise_for_status()
    vectors = response.json()["embeddings"]
    if len(vectors) != len(inputs) or not all(vectors):
        raise ValueError("Incomplete embedding batch")
    return [array("f", v) for v in vectors]


def similarity(docs, query, url, redact, pid, warnings):
    until = time.monotonic() + 70
    with httpx.Client(base_url=url, trust_env=False, timeout=15) as client:
        models = client.get("/api/tags").json()["models"]
        version = next(
            (m["digest"] for m in models if m["name"] in (MODEL, MODEL + ":latest")),
            None,
        )
        if not version:
            raise ValueError("Missing model")
        q = embed(client, ["search_query: " + redact(query[:650])])[0]
        texts = [
            "search_document: " + p + " " + name + " " + redact(body[:480])
            for p, _, name, body, _ in docs
        ]
        keys = [hashlib.sha256(t.encode()).hexdigest() for t in texts]
        if not BUILD.acquire(timeout=2):
            raise ValueError("Index busy")
        try:
            vectors = {}
            if pid is not None:
                with db() as c:
                    vectors = {
                        digest: array("f", data)
                        for digest, data in c.execute(
                            "select digest,vector from vectors where project=? and model=?",
                            (pid, version),
                        )
                    }
            missing = [
                (k, t) for k, t in dict(zip(keys, texts)).items() if k not in vectors
            ]
            for i in range(0, len(missing), 48):
                if time.monotonic() > until:
                    warnings.append(
                        "Partial semantic index. The next AI search resumes indexing."
                    )
                    break
                batch = missing[i : i + 48]
                result = embed(client, [t for _, t in batch])
                fresh = {k: v for (k, _), v in zip(batch, result)}
                if pid is not None:
                    with db() as c:
                        c.executemany(
                            "insert or replace into vectors values(?,?,?,?)",
                            [(pid, version, k, v.tobytes()) for k, v in fresh.items()],
                        )
                vectors.update(fresh)
        finally:
            BUILD.release()
        return {
            i: sum(x * y for x, y in zip(q, vectors[k]))
            for i, k in enumerate(keys)
            if k in vectors and len(q) == len(vectors[k])
        }


def rank(files, question, url, redact, pid, ai, warnings):
    terms = set(tokens(question[:2000]))
    docs = list(documents(files))
    if not docs or not terms:
        return []
    hits = []
    freq = Counter()
    names = []
    for p, _, name, body, _ in docs:
        match = Counter(w for w in tokens(body) if w in terms)
        names.append(set(tokens(name)))
        freq.update(match.keys())
        hits.append(match)
    scores = {}
    for i, (p, _, name, body, _) in enumerate(docs):
        score = sum(
            math.log(1 + (len(docs) + 1) / (freq[t] + 1)) * (count * 2 / (count + 1))
            for t, count in hits[i].items()
        )
        score += 5 * len(names[i] & terms) + 1.2 * len(set(tokens(p)) & terms)
        if len(name) > 2 and re.search(
            r"(?<!\w)" + re.escape(name) + r"(?!\w)", question, re.I
        ):
            score += 22
        if "/test" in "/" + p.lower() or name.startswith("test_"):
            score *= 0.38
        if re.search(
            r"(?:^|/)(?:benchmarks?|bench|examples?)/", p, re.I
        ) and not terms.intersection({"benchmark", "bench", "example"}):
            score *= 0.25
        if "@overload" in body or body.strip().endswith("..."):
            score *= 0.5
        scores[i] = score
    # Keep a deterministic subset for very large snapshots so queries reuse vectors.
    semantic = {}
    if ai:
        if len(docs) > LIMIT:
            warnings.append(
                f"Semantic coverage limited to {LIMIT} symbols. Lexical search covers all."
            )
        try:
            semantic = similarity(docs[:LIMIT], question, url, redact, pid, warnings)
        except (httpx.HTTPError, KeyError, TypeError, ValueError, OverflowError):
            warnings.append(
                "Embeddings unavailable or busy. Using lexical and graph evidence."
            )
    peak = max(scores.values()) or 1
    order = sorted(semantic, key=semantic.get, reverse=True)
    dense = {i: 1 / (1 + r / 6) for r, i in enumerate(order[:60]) if semantic[i] > 0.25}
    fused = {i: score / peak + 0.80 * dense.get(i, 0) for i, score in scores.items()}
    graph = defaultdict(float)
    callers = bool(
        re.search(r"caller|depends|affected|impact|uses?\b|break", question, re.I)
    )
    anchors = sorted(fused, key=fused.get, reverse=True)[:4]
    for i in anchors:
        if fused[i] <= 0:
            continue
        for path, line, _ in docs[i][4]:
            graph[path, line] += 0.12
    seeds = {docs[i][:2] for i in anchors if fused[i] > 0}
    for i, (p, line, _, _, targets) in enumerate(docs):
        if any((t[0], t[1]) in seeds for t in targets):
            graph[p, line] += 0.60 if callers else 0.06
        fused[i] += min(0.7, graph[p, line])
    return [
        (
            docs[i][0],
            docs[i][1],
            "Semantic + lexical"
            if i in dense and scores[i]
            else "Semantic match"
            if i in dense
            else "Graph neighbor"
            if not scores[i]
            else "Symbol search",
        )
        for i in sorted(fused, key=fused.get, reverse=True)[:12]
        if fused[i] > 0
    ]
