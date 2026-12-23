"""E31: structured chunks, breadcrumb in embeddings / BM25 / context, by size."""

from search import build, evaluate, finish, pools, with_heading_text

log = {}
for size in (400, 700, 1000, 1500):
    corpus = build(size, minimum=0)
    head = {l: with_heading_text(c) for l, c in corpus.items()}
    print(size, {l: len(c) for l, c in corpus.items()})
    plain = pools(corpus, embed=lambda c: c["text"])
    log[f"{size} plain"] = evaluate(
        f"{size} plain rrf", corpus, {k: v["rrf"] for k, v in plain.items()}
    )[0]
    for w in (1, 2):
        p = pools(corpus, heading_weight=w)
        for b in ("dense", "bm25", "rrf") if w == 1 else ("rrf",):
            log[f"{size} head{w} {b}"] = evaluate(
                f"{size} heading w={w} {b}", head, {k: v[b] for k, v in p.items()}
            )[0]
finish()
