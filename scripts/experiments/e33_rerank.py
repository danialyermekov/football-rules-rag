"""E33: Qwen3-Reranker-0.6B over 40 candidates, alone and fused with the first stage."""

import sys
from collections import Counter
from time import perf_counter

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
    ranked,
    with_heading_text,
)

STEM = {"ru": 5, "en": 0}
OTHER = ("front", "var", "quality", "changes", "glossary", "guidelines")
DOMAIN = (
    "Given a question about a football match situation, retrieve the passages of the "
    "Laws of the Game whose rules are needed to answer it"
)


def first_stage(corpus, l, prior=0.8, depth=50, stem=STEM, Q=None):
    Q = queries() if Q is None else Q
    V = EMB.encode([full_text(c) for c in corpus[l]])
    B = BM25(corpus[l], 1, stem[l])
    out = {}
    for r, q in zip(RECORDS, Q):
        order = fuse(
            [ranked(V @ q, depth), ranked(B.scores(r["question"]), depth, True)]
        )
        s = Counter(
            {
                i: (1 if corpus[l][i]["chapter"] == "laws" else prior) / (60 + n)
                for n, i in enumerate(order, 1)
            }
        )
        out[r["scenario_id"], l] = sorted(s, key=lambda i: (-s[i], i))
    return out


def rerank(order, corpus, l, reranker, depth=40, instruction=None, prior=0.0):
    """Reranker logits; `prior` is subtracted from non-law chapters."""
    kw = {"instruction": instruction} if instruction else {}
    pairs, slots = [], []
    for r in RECORDS:
        key = r["scenario_id"], l
        for i in order[key][:depth]:
            pairs.append((r["question"], full_text(corpus[l][i])))
            slots.append((key, i))
    values = reranker.scores(pairs, **kw)
    table = {}
    for (key, i), v in zip(slots, values):
        table.setdefault(key, {})[i] = v - (
            0 if corpus[l][i]["chapter"] == "laws" else prior
        )
    return {k: sorted(t, key=lambda i: (-t[i], i)) for k, t in table.items()}


if __name__ == "__main__":
    size, l = int(sys.argv[1]) if len(sys.argv) > 1 else 1000, LANGS[0]
    R = Reranker()
    corpus = build(size)
    head = {l: with_heading_text(corpus[l])}
    base = first_stage(corpus, l)
    evaluate(f"{size} first stage", head, base)
    for name, ins in (("web", None), ("domain", DOMAIN)):
        t = perf_counter()
        for p in (0.0, 1.0):
            rr = rerank(base, corpus, l, R, instruction=ins, prior=p)
            evaluate(f"{size} rerank {name} prior{p}", head, rr)
            for w in ((1, 1), (1, 2)):
                evaluate(
                    f"{size} rerank {name} prior{p} + first{w}",
                    head,
                    {k: fuse([base[k][:40], rr[k]], w) for k in rr},
                )
        print(f"   {perf_counter() - t:.0f}s", flush=True)
    finish()
