"""Where does the baseline lose evidence: candidate pool, ranking or budget?"""

from collections import Counter

import numpy as np
from lab import (
    LANGS,
    PAGES,
    ROOT,
    _tokens,
    count_tokens,
    load_records,
    pack,
    positions_of,
    report,
    score,
)
from models import QUERY_PROMPT, Embedder

from football_rules.io import read_jsonl
from football_rules.retrieval.bm25 import BM25Retriever
from football_rules.retrieval.hybrid import reciprocal_rank_fusion

path = ROOT / "data/processed/chunks-recursive.jsonl"
chunks, records = read_jsonl(path), load_records()
bm25, emb = BM25Retriever(path), Embedder()
C = {l: [c for c in chunks if c["language"] == l] for l in LANGS}
V = {l: emb.encode([c["text"] for c in C[l]]) for l in LANGS}
Q = emb.encode([r["question"] for r in records], QUERY_PROMPT)

rows, kinds = {}, {l: Counter() for l in LANGS}
for r, q in zip(records, Q):
    l = r["language"]
    s = V[l] @ q
    dense = [{**C[l][i], "score": float(s[i])} for i in np.argsort(-s)[:50]]
    pool = reciprocal_rank_fusion(dense, bm25.search(r["question"], l, 50))
    packed = pack(pool)
    m = rows[r["scenario_id"], l] = score(packed, r)
    kinds[l]["all"] += 1
    if not m["cer"]:
        reachable = score(pool, r)["cer"]
        kinds[l]["ranking/budget" if reachable else "not in pool"] += 1
        need = []
        for u, vals in zip(r["gold"], m["units"]):
            for (key, gold), v in zip(u, vals):
                if v < 0.8:
                    ranks = [
                        (
                            i + 1,
                            round(
                                len(gold & positions_of(d).get(key, set())) / len(gold),
                                2,
                            ),
                        )
                        for i, d in enumerate(pool)
                        if gold & positions_of(d).get(key, set())
                    ]
                    need.append((key[1], len(gold), round(v, 2), ranks[:5]))
        print(l, r["scenario_id"], "pool" if reachable else "MISS", len(packed), need)
report("baseline", rows)
print(kinds)
for l in LANGS:
    size = [
        sum(
            count_tokens(PAGES[k]["text"][min(g) : max(g) + 1])
            for u in r["gold"]
            for k, g in u
        )
        for r in records
        if r["language"] == l
    ]
    print(
        l,
        "gold tokens p50/p90/max",
        np.percentile(size, [50, 90, 100]),
        "units",
        Counter(len(r["gold"]) for r in records if r["language"] == l),
    )
_tokens.save()
