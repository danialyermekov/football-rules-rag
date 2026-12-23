"""E41: shared headers in the context, section vote, page-break continuation."""

from collections import defaultdict

from e33_rerank import STEM
from e37_embedder import Embedder4B
from e40_bilingual import ranks_score
from lab import LANGS, count_tokens, pack, score
from models import QUERY_PROMPT
from search import BM25, EMB, RECORDS, build, finish, full_text, with_heading_text

from football_rules.ingestion.cleaning import NUMBERED_HEADING

l = LANGS[0]
C = build(1000)[l]
for c in C:
    trail = [*c["heading"].split(" > "), c["text"].split("\n")[0]]
    c["section"] = next((part for part in trail if NUMBERED_HEADING.match(part)), "")
head = with_heading_text(C)
B = BM25(C, 1, STEM[l])
lexical = [B.scores(r["question"]) for r in RECORDS]
label = [count_tokens(f"[{c['document_id']}; pdf_page={c['pdf_page']}; printed_page={c['printed_page']}]\n") for c in C]
crumb = [count_tokens(c["heading"] + "\n") if c["heading"] else 0 for c in C]
body = [count_tokens(c["text"] + "\n\n") for c in C]


def pack_shared(order, budget):
    """Page label once per page, breadcrumb once per page and heading."""
    chosen, total, pages, heads = [], 0, set(), set()
    for i in order:
        page, h = C[i]["pdf_page"], (C[i]["pdf_page"], C[i]["heading"])
        cost = body[i] + (0 if page in pages else label[i]) + (0 if h in heads else crumb[i])
        if total + cost <= budget:
            chosen.append(i)
            total += cost
            pages.add(page)
            heads.add(h)
    return [head[i] for i in chosen]


def rank(s, law=0.4, section=0.0, top=10, prior=0.8):
    s = [v * (1 if c["chapter"] == "laws" else prior) for v, c in zip(s, C)]
    best, peak = sorted(range(len(s)), key=lambda i: -s[i])[:top], max(s)
    laws, sections = defaultdict(float), defaultdict(float)
    for i in best:
        if C[i]["law"]:
            laws[C[i]["law"]] += s[i]
            sections[C[i]["law"], C[i]["section"]] += s[i]
    total = sum(laws.values()) or 1
    out = [v + peak * (law * laws.get(c["law"], 0) + section * sections.get((c["law"], c["section"]), 0)) / total
           for v, c in zip(s, C)]
    return sorted(range(len(s)), key=lambda i: (-out[i], i))[:80]


def continues(i):
    """Index of the chunk that carries on the same section across a page break."""
    j = i + 1
    return j if (j < len(C) and C[j]["law"] and C[j]["law"] == C[i]["law"] and C[j]["section"] == C[i]["section"]
                 and C[j]["pdf_page"] == C[i]["pdf_page"] + 1) else None


def extend(order, top):
    out = []
    for n, i in enumerate(order):
        out.append(i)
        if n < top and (j := continues(i)) is not None:
            out.append(j)
    return list(dict.fromkeys(out))


if __name__ == "__main__":
    budgets = (2000, 2800, 4400) if l == "ru" else (1500, 2000, 2800)
    print(l, "median tokens label/breadcrumb/body", *(sorted(x)[len(x) // 2] for x in (label, crumb, body)))
    for name, model in (("0.6B", EMB), ("4B", Embedder4B())):
        V = model.encode([full_text(c) for c in C])
        Q = model.encode([r["question"] for r in RECORDS], QUERY_PROMPT)
        S = [ranks_score(V @ q) + ranks_score(s) for q, s in zip(Q, lexical)]
        print(l, name, budgets)
        for shared in (False, True):
            for sec, law in ((0, 0.4), (0.2, 0.4), (0.4, 0.4), (0.4, 0.2)):
                cells = []
                for top in (0, 3, 6):
                    orders = [extend(rank(s, law, sec), top) for s in S]
                    for b in budgets:
                        cells.append(sum(score(pack_shared(o, b) if shared else pack([head[i] for i in o], b), r)["cer"]
                                         for o, r in zip(orders, RECORDS)))
                txt = " | ".join(" ".join(f"{v:2d}" for v in cells[i:i + 3]) for i in (0, 3, 6))
                print(f"  {'shared' if shared else 'plain '} sec{sec} law{law}: cont0/3/6  {txt}")
    finish()
