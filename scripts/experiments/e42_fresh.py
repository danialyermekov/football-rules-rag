"""E42: every pipeline stage on 50 fresh questions, with settings fixed beforehand.

Usage: e42_fresh.py 0.6b | 4b
"""

import sys

from e33_rerank import STEM
from e34_smoothing import rrf_all, smooth
from e37_embedder import Embedder4B
from lab import LANGS, PAGES, ROOT, pack, retained_positions, score
from models import QUERY_PROMPT
from scipy.stats import binomtest
from search import BM25, EMB, build, finish, full_text, fuse, ranked, with_heading_text

from football_rules.config import RETRIEVAL_PROFILES
from football_rules.io import read_jsonl

l = LANGS[0]
R = []
for row in read_jsonl(ROOT / "data/evaluation-fresh/questions.jsonl"):
    page, a, b = row["gold"][l]
    key = (f"ifab-2026-27-{l}", page)
    R.append({"q": row["questions"][l], "id": row["id"], "gold": [[(key, retained_positions(PAGES[key], a, b))]]})
model = Embedder4B() if sys.argv[1] == "4b" else EMB
Q = model.encode([r["q"] for r in R], QUERY_PROMPT)
new = build(1000)[l]
head = with_heading_text(new)
old = [c for c in read_jsonl(ROOT / "data/processed/chunks-recursive.jsonl") if c["language"] == l]
rows = {}


def run(name, docs, orders, budgets=(1000, 2000, 2800)):
    rows[name] = [[score(pack([docs[i] for i in o[:80]], b), r)["cer"] for o, r in zip(orders, R)] for b in budgets]
    print(f"{l} {sys.argv[1]:4s} {name:34s}", *(f"{sum(x):2d}/{len(R)}" for x in rows[name]))


def two(docs, text, stem, k=60):
    V, B = model.encode([text(c) for c in docs]), BM25(docs, 1, stem)
    return V, [B.scores(r["q"]) for r in R]


budget = RETRIEVAL_PROFILES[l].context_budget
print(l, "budgets 1000 / 2000 / 2800")
if sys.argv[1] != "4b":
    V, S = two(old, lambda c: c["text"], 0)
    run("0 baseline", old, [fuse([ranked(V @ q, 50), ranked(s, 50, True)]) for q, s in zip(Q, S)])
    V, S = two(new, full_text, 0)
    run("1 + structure and breadcrumb", head, [fuse([ranked(V @ q, 50), ranked(s, 50, True)]) for q, s in zip(Q, S)])
V, S = two(new, full_text, STEM[l])
flat = [rrf_all(V @ q, s) for q, s in zip(Q, S)]
run("2 + RU prefix BM25", head, [smooth(s, new, 0, 0, 1.0) for s in flat])
run("3 + chapter weight 0.8", head, [smooth(s, new, 0, 0) for s in flat])
run("4 + law boost 0.4 (k=60)", head, [smooth(s, new, 0, 0.4) for s in flat])
final = [smooth(rrf_all(V @ q, s, k=20), new, 0, 0.4) for q, s in zip(Q, S)]
run("5 + k=20 (default)", head, final)
run(f"5 at working budget {budget}", head, final, (budget,))
print("   missed at 2800:", [r["id"] for r, x in zip(R, rows["5 + k=20 (default)"][2]) if not x])
if "0 baseline" in rows:
    for n, b in enumerate((1000, 2000, 2800)):
        x, y = rows["0 baseline"][n], rows["5 + k=20 (default)"][n]
        w, z = sum(b and not a for a, b in zip(x, y)), sum(a and not b for a, b in zip(x, y))
        print(f"   {b}: won {w} lost {z} p={binomtest(w, w + z).pvalue if w + z else 1:.4f}")
finish()
