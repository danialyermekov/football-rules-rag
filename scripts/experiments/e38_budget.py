"""E38: CER by context budget, baseline recursive chunks versus the new pipeline."""


from e35_rerank_smooth import smoothed
from lab import LANGS, ROOT, pack, report, score
from search import BM25, EMB, RECORDS, build, finish, queries, ranked, with_heading_text

from football_rules.io import read_jsonl
from football_rules.retrieval.bm25 import tokenize  # noqa: F401
from football_rules.retrieval.hybrid import reciprocal_rank_fusion

l = LANGS[0]
old = [c for c in read_jsonl(ROOT / "data/processed/chunks-recursive.jsonl") if c["language"] == l]
V, B = EMB.encode([c["text"] for c in old]), BM25(old)
corpus = build(1000)
new = with_heading_text(corpus[l])
order = smoothed(corpus, l)
for budget in (1000, 1500, 2000, 2800, 3500, 4500, 6000):
    a, b = {}, {}
    for r, q in zip(RECORDS, queries()):
        key, lists = (r["scenario_id"], l), []
        for s, positive in ((V @ q, False), (B.scores(r["question"]), True)):
            lists.append([{**old[i], "score": float(s[i])} for i in ranked(s, 50, positive)])
        a[key] = score(pack(reciprocal_rank_fusion(*lists), budget), r)
        b[key] = score(pack([new[i] for i in order[key][:80]], budget), r)
    report(f"{budget} baseline", a)
    report(f"{budget} new", b)
finish()
