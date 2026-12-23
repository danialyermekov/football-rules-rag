"""E34: neighbour and same-Law smoothing of fused scores, on the first stage only."""

from collections import defaultdict

from e33_rerank import STEM
from lab import LANGS
from search import (
    BM25,
    EMB,
    RECORDS,
    build,
    evaluate,
    finish,
    full_text,
    queries,
    with_heading_text,
)


def rrf_all(D, S, k=60, wd=1, ws=1):
    """Full-corpus reciprocal-rank scores, so smoothing can lift unretrieved neighbours."""
    n = len(D)
    out = [0.0] * n
    for w, s in ((wd, D), (ws, S)):
        for rank, i in enumerate(sorted(range(n), key=lambda i: (-s[i], i)), 1):
            if s[i] > 0:
                out[i] += w / (k + rank)
    return out


def smooth(s, chunks, neighbour=0.0, law=0.0, prior=0.8, top=10):
    n = len(s)
    s = [v * (1 if c["chapter"] == "laws" else prior) for v, c in zip(s, chunks)]
    out = list(s)
    if neighbour:
        for i in range(n):
            near = [
                s[j]
                for j in (i - 1, i + 1)
                if 0 <= j < n
                and chunks[j]["law"] == chunks[i]["law"]
                and chunks[j]["chapter"] == chunks[i]["chapter"]
            ]
            out[i] += neighbour * max(near, default=0)
    if law:
        votes = defaultdict(float)
        for i in sorted(range(n), key=lambda i: -s[i])[:top]:
            if chunks[i]["law"]:
                votes[chunks[i]["law"]] += s[i]
        total = sum(votes.values()) or 1
        peak = max(s)
        for i, c in enumerate(chunks):
            out[i] += law * peak * votes.get(c["law"], 0) / total
    return sorted(range(n), key=lambda i: (-out[i], i))


if __name__ == "__main__":
    Q = queries()
    for size in (700, 1000, 1500):
        corpus = build(size)
        head = {l: with_heading_text(c) for l, c in corpus.items()}
        l = LANGS[0]
        V, B = (
            EMB.encode([full_text(c) for c in corpus[l]]),
            BM25(corpus[l], 1, STEM[l]),
        )
        base = {
            (r["scenario_id"], l): rrf_all(V @ q, B.scores(r["question"]))
            for r, q in zip(RECORDS, Q)
        }
        for nb in (0, 0.3, 0.6, 1.0):
            for lw in (0, 0.2, 0.4, 0.7):
                evaluate(
                    f"{size} nb{nb} law{lw}",
                    head,
                    {k: smooth(s, corpus[l], nb, lw)[:80] for k, s in base.items()},
                )
    finish()
