"""E39: RRF constant k x law_boost for both embedders, with nested CV of the choice."""

import random

from e33_rerank import STEM
from e34_smoothing import rrf_all, smooth
from e37_embedder import Embedder4B
from lab import LANGS, ROOT, pack, score
from models import QUERY_PROMPT
from search import BM25, EMB, RECORDS, build, finish, full_text, with_heading_text

from football_rules.config import RETRIEVAL_PROFILES
from football_rules.io import read_jsonl

KS, LAWS = (1, 5, 10, 20, 30, 60, 100), (0, 0.2, 0.4, 0.7, 1.0)
l = LANGS[0]
corpus = build(1000)[l]
head = with_heading_text(corpus)
B = BM25(corpus, 1, STEM[l])
group = {r["id"]: r["scenario_group"] for r in read_jsonl(ROOT / "data/evaluation/scenarios.jsonl")}
ids = [r["scenario_id"] for r in RECORDS]
lexical = [B.scores(r["question"]) for r in RECORDS]


def nested(grid, seeds=20):
    groups, totals = sorted({group[i] for i in ids}), []
    for seed in range(seeds):
        random.Random(seed).shuffle(groups)
        hits = 0
        for f in range(5):
            held = set(groups[f::5])
            test = [n for n, i in enumerate(ids) if group[i] in held]
            train = [n for n, i in enumerate(ids) if group[i] not in held]
            pick = max(grid, key=lambda key: sum(grid[key][n] for n in train))
            hits += sum(grid[pick][n] for n in test)
        totals.append(hits)
    return f"{sum(totals) / seeds:.1f} ({min(totals)}-{max(totals)})"


for name, model in (("0.6B", EMB), ("4B", Embedder4B())):
    V = model.encode([full_text(c) for c in corpus])
    Q = model.encode([r["question"] for r in RECORDS], QUERY_PROMPT)
    budgets = sorted({2800, RETRIEVAL_PROFILES[l].context_budget})
    grids = {b: {} for b in budgets}
    for k in KS:
        base = [rrf_all(V @ q, s, k=k) for q, s in zip(Q, lexical)]
        for law in LAWS:
            orders = [smooth(s, corpus, 0, law)[:80] for s in base]
            for b in budgets:
                grids[b][k, law] = [score(pack([head[i] for i in o], b), r)["cer"]
                                    for o, r in zip(orders, RECORDS)]
    for b, grid in grids.items():
        print(f"{l} {name} budget {b}: rows k, columns law_boost {LAWS}")
        for k in KS:
            print(f"  k={k:<4}", *(f"{sum(grid[k, law]):3d}" for law in LAWS))
        print("  nested CV any k:", nested(grid),
              "| k=60 only:", nested({key: v for key, v in grid.items() if key[0] == 60}))
finish()
