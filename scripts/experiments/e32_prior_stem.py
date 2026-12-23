"""E32: chapter prior, prefix stemming, branch weights on 1000/1500 structured chunks."""

from collections import Counter

from lab import LANGS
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
    ranked,
    with_heading_text,
)

Q = queries()


def prior_order(order, chunks, prior):
    s = Counter(
        {
            i: prior.get(chunks[i]["chapter"], 1) / (60 + r)
            for r, i in enumerate(order, 1)
        }
    )
    return sorted(s, key=lambda i: (-s[i], i))


for size in (1000, 1500):
    corpus = build(size)
    head = {l: with_heading_text(c) for l, c in corpus.items()}
    for l in LANGS:
        V = EMB.encode([full_text(c) for c in corpus[l]])
        for stem in (0, 4, 5, 6, 7):
            B = BM25(corpus[l], 1, stem)
            D, S = {}, {}
            for r, q in zip(RECORDS, Q):
                key = r["scenario_id"], l
                D[key], S[key] = (
                    ranked(V @ q, 50),
                    ranked(B.scores(r["question"]), 50, True),
                )
            evaluate(f"{size} stem{stem} bm25", head, S)
            for w in ((1, 1), (2, 1), (1, 2)):
                evaluate(
                    f"{size} stem{stem} rrf{w}",
                    head,
                    {k: fuse([D[k], S[k]], w) for k in D},
                )
            if stem in (0, 5):
                base = {k: fuse([D[k], S[k]]) for k in D}
                rest = ("front", "var", "quality", "changes", "glossary", "guidelines")
                for name, prior in (
                    ("changes x0.8", {"changes": 0.8}),
                    ("non-law x0.9", dict.fromkeys(rest, 0.9)),
                    ("non-law x0.8", dict.fromkeys(rest, 0.8)),
                    ("laws only", dict.fromkeys(rest, 0.0)),
                ):
                    # Re-score by fused rank so the prior acts on one comparable scale.
                    evaluate(
                        f"{size} stem{stem} prior {name}",
                        head,
                        {k: prior_order(v, corpus[l], prior) for k, v in base.items()},
                    )
finish()
