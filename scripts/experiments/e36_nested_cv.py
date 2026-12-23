"""E36: is the gain an artefact of tuning on dev? Nested CV plus a paired test.

Scenario groups stay together. In every fold the parameters are chosen on the other
folds only, then scored on the held-out fold; repeated over several shuffles.
"""

import itertools
import random

from e33_rerank import STEM  # noqa: F401
from e34_smoothing import rrf_all, smooth
from lab import LANGS, ROOT, pack, score
from scipy.stats import binomtest
from search import (
    BM25,
    EMB,
    RECORDS,
    build,
    finish,
    full_text,
    queries,
    with_heading_text,
)

from football_rules.io import read_jsonl
from football_rules.retrieval.bm25 import BM25Retriever

l = LANGS[0]
group = {
    r["id"]: r["scenario_group"]
    for r in read_jsonl(ROOT / "data/evaluation/scenarios.jsonl")
}
ids = [r["scenario_id"] for r in RECORDS]
Q = queries()
grid = {}
for size in (700, 1000, 1500):
    corpus = build(size)
    head = with_heading_text(corpus[l])
    V = EMB.encode([full_text(c) for c in corpus[l]])
    for stem in (0, 5):
        B = BM25(corpus[l], 1, stem)
        base = [rrf_all(V @ q, B.scores(r["question"])) for r, q in zip(RECORDS, Q)]
        for prior, law in itertools.product((1.0, 0.8), (0, 0.2, 0.4, 0.7)):
            grid[size, stem, prior, law] = [
                score(
                    pack([head[i] for i in smooth(s, corpus[l], 0, law, prior)[:80]]), r
                )["cer"]
                for s, r in zip(base, RECORDS)
            ]
best = sorted(grid, key=lambda k: -sum(grid[k]))
print(l, "best on all dev:", [(k, sum(grid[k])) for k in best[:4]])
for prior in (1.0, 0.8):
    print(
        l,
        f"no chapter prior={prior}: ",
        {
            law: sum(grid[1000, 5 if l == "ru" else 0, prior, law])
            for law in (0, 0.2, 0.4, 0.7)
        },
    )
groups, totals = sorted(set(group.values()) & {group[i] for i in ids}), []
for seed in range(20):
    random.Random(seed).shuffle(groups)
    hits = 0
    for f in range(5):
        held = set(groups[f::5])
        test = [n for n, i in enumerate(ids) if group[i] in held]
        train = [n for n in range(len(ids)) if n not in set(test)]
        pick = max(grid, key=lambda k: sum(grid[k][n] for n in train))
        hits += sum(grid[pick][n] for n in test)
    totals.append(hits)
print(
    l,
    f"nested 5-fold CV x20: mean {sum(totals) / 20:.1f}/{len(ids)} min {min(totals)} max {max(totals)}",
)
finish()

chunks = [
    c for c in read_jsonl(ROOT / "data/processed/chunks-recursive.jsonl") if c["language"] == l
]
from search import ranked

from football_rules.retrieval.hybrid import reciprocal_rank_fusion

old_bm, W = (
    BM25Retriever(ROOT / "data/processed/chunks-recursive.jsonl"),
    EMB.encode([c["text"] for c in chunks]),
)
old = []
for r, q in zip(RECORDS, Q):
    s = W @ q
    dense = [{**chunks[i], "score": float(s[i])} for i in ranked(s, 50)]
    old.append(
        score(
            pack(reciprocal_rank_fusion(dense, old_bm.search(r["question"], l, 50))), r
        )["cer"]
    )
new = grid[1000, 5 if l == "ru" else 0, 0.8, 0.4]
won = [i for i, a, b in zip(ids, old, new) if b and not a]
lost = [i for i, a, b in zip(ids, old, new) if a and not b]
p = binomtest(len(won), len(won) + len(lost)).pvalue
print(
    l,
    f"baseline {sum(old)} -> {sum(new)}; won {len(won)} lost {len(lost)} {lost}; exact McNemar p={p:.4f}",
)
