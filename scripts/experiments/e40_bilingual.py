# ruff: noqa: B023  (lambdas are called inside the same loop iteration)
"""E40: use the parallel translation as a second dense view of every chunk.

Each chunk is paired with its closest chunk of the other language inside the same
Law/chapter. A query is compared with both, so a Russian question can find a rule
through its English wording. No translation and no extra model.
"""

import pickle

import numpy as np
from e33_rerank import STEM
from e34_smoothing import smooth
from e37_embedder import Embedder4B
from lab import CACHE, LANGS, PAGES, pack, score
from models import QUERY_PROMPT
from search import BM25, EMB, RECORDS, finish, full_text, with_heading_text

from football_rules.ingestion.structure import structured_chunks

l = LANGS[0]
other = {"ru": "en", "en": "ru"}[l]
C = {x: structured_chunks([p for p in PAGES.values() if p["language"] == x], 1000) for x in (l, other)}
head = with_heading_text(C[l])
B = BM25(C[l], 1, STEM[l])
lexical = [B.scores(r["question"]) for r in RECORDS]


def ranks_score(s, k=20):
    order = np.argsort(-s, kind="stable")
    out = np.zeros(len(s))
    out[order] = 1 / (k + 1 + np.arange(len(s)))
    return np.where(s > 0, out, 0)


def views(model):
    """(own similarity, paired-translation similarity) per question."""
    path = CACHE / f"emb-{model.name}-{other}.pkl"
    model.cache.data.update(pickle.loads(path.read_bytes()))
    V, W = (model.encode([full_text(c) for c in C[x]]) for x in (l, other))
    Q = model.encode([r["question"] for r in RECORDS], QUERY_PROMPT)
    A = V @ W.T
    for i, c in enumerate(C[l]):
        same = np.array([(d["chapter"], d["law"]) == (c["chapter"], c["law"]) for d in C[other]])
        if same.any():
            A[i, ~same] = -1
    pair = A.argmax(1)
    return Q @ V.T, (Q @ W.T)[:, pair], pair, A.max(1)


def cer(scores, budget, law=0.4):
    hits = []
    for s, r in zip(scores, RECORDS):
        order = smooth(list(s), C[l], 0, law)[:80]
        hits.append(score(pack([head[i] for i in order], budget), r)["cer"])
    return hits


if __name__ == "__main__":
    budgets = (2000, 2800, 4400) if l == "ru" else (1500, 2000, 2800)
    for name, model in (("0.6B", EMB), ("4B", Embedder4B())):
        own, twin, pair, sim = views(model)
        print(f"{l} {name} pair similarity p10/p50 {np.percentile(sim, [10, 50]).round(2)}; budgets {budgets}")
        variants = {
            "own only": lambda n: ranks_score(own[n]) + ranks_score(lexical[n]),
            "twin only": lambda n: ranks_score(twin[n]) + ranks_score(lexical[n]),
            "third list": lambda n: ranks_score(own[n]) + ranks_score(twin[n]) + ranks_score(lexical[n]),
            "half lists": lambda n: (ranks_score(own[n]) + ranks_score(twin[n])) / 2 + ranks_score(lexical[n]),
            "mean sim": lambda n: ranks_score(own[n] + twin[n]) + ranks_score(lexical[n]),
            "max sim": lambda n: ranks_score(np.maximum(own[n], twin[n])) + ranks_score(lexical[n]),
        }
        for label, f in variants.items():
            S = [f(n) for n in range(len(RECORDS))]
            print(f"  {label:12s}", *(f"{sum(cer(S, b)):3d}" for b in budgets),
                  "| law0.2", *(f"{sum(cer(S, b, 0.2)):3d}" for b in budgets),
                  "| law0.7", *(f"{sum(cer(S, b, 0.7)):3d}" for b in budgets))
    finish()
