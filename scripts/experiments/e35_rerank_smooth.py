"""E35: reranker over the smoothed first stage (candidate set and fusion variants)."""

import sys

from e33_rerank import DOMAIN, STEM, rerank
from e34_smoothing import rrf_all, smooth
from lab import LANGS
from models import Reranker
from search import (
    BM25,
    EMB,
    RECORDS,
    build,
    evaluate,
    finish,
    full_text,
    fuse,
    queries,
    with_heading_text,
)


def smoothed(corpus, l, law=0.4, neighbour=0.0, stem=STEM):
    V, B = EMB.encode([full_text(c) for c in corpus[l]]), BM25(corpus[l], 1, stem[l])
    return {
        (r["scenario_id"], l): smooth(
            rrf_all(V @ q, B.scores(r["question"])), corpus[l], neighbour, law
        )
        for r, q in zip(RECORDS, queries())
    }


if __name__ == "__main__":
    size, l, R = int(sys.argv[1]), LANGS[0], Reranker()
    corpus = build(size)
    head = {l: with_heading_text(corpus[l])}
    base = smoothed(corpus, l)
    evaluate(f"{size} smoothed", head, {k: v[:80] for k, v in base.items()})
    for depth in (20, 40):
        for name, ins in (("web", None), ("domain", DOMAIN)):
            rr = rerank(base, corpus, l, R, depth, ins)
            evaluate(f"{size} d{depth} {name} rerank only", head, rr)
            for w in ((2, 1), (1, 1), (1, 2)):
                evaluate(
                    f"{size} d{depth} {name} smooth+rerank{w}",
                    head,
                    {
                        k: fuse([base[k][:depth], rr[k]], w) + base[k][depth:80]
                        for k in rr
                    },
                )
    finish()
