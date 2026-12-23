"""Search variants shared by the experiments: weighted BM25, dense, fusion, metrics."""

import re
import unicodedata
from collections import Counter

import numpy as np
from lab import LANGS, PAGES, _tokens, load_records, pack, report, score
from models import QUERY_PROMPT, Embedder

from football_rules.ingestion.structure import structured_chunks


def tokenize(text, stem=0):
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    words = re.findall(r"[^\W_]+", text)
    # Prefix truncation is a language-neutral, dependency-free stand-in for stemming.
    return [w[:stem] for w in words] if stem else words


class BM25:
    def __init__(self, chunks, heading_weight=0.0, stem=0, k1=1.2, b=0.75):
        self.stem, self.k1, n = stem, k1, len(chunks)
        rows = []
        for c in chunks:
            tf = Counter(tokenize(c["text"], stem))
            if heading_weight:
                for w, f in Counter(tokenize(c.get("heading", ""), stem)).items():
                    tf[w] += heading_weight * f
            rows.append(tf)
        length = np.array([sum(r.values()) for r in rows], float)
        self.norm = k1 * (1 - b + b * length / length.mean())
        self.post = {}
        for i, r in enumerate(rows):
            for w, f in r.items():
                self.post.setdefault(w, []).append((i, f))
        self.n = n

    def scores(self, query):
        out = np.zeros(self.n)
        for w in set(tokenize(query, self.stem)):
            if w in self.post:
                i, f = map(np.array, zip(*self.post[w]))
                idf = np.log1p((self.n - len(i) + 0.5) / (len(i) + 0.5))
                out[i] += idf * f * (self.k1 + 1) / (f + self.norm[i])
        return out


def ranked(scores, depth, positive=False):
    order = np.argsort(-scores, kind="stable")[:depth]
    return [int(i) for i in order if not positive or scores[i] > 0]


def fuse(lists, weights=None, k=60):
    total = Counter()
    for w, items in zip(weights or [1] * len(lists), lists):
        for rank, i in enumerate(items, 1):
            total[i] += w / (k + rank)
    return sorted(total, key=lambda i: (-total[i], i))


def full_text(c):
    return f"{c['heading']}\n{c['text']}" if c.get("heading") else c["text"]


RECORDS = load_records()
EMB = Embedder()
_queries = None


def queries(records=RECORDS, embedder=EMB, prompt=QUERY_PROMPT):
    return embedder.encode([r["question"] for r in records], prompt)


def build(size, minimum=0):
    pages = {l: [p for p in PAGES.values() if p["language"] == l] for l in LANGS}
    return {l: structured_chunks(pages[l], size, minimum) for l in LANGS}


def with_heading_text(chunks):
    """Context the LLM really receives: breadcrumb is part of the text and the budget."""
    return [{**c, "body": c["text"], "text": full_text(c)} for c in chunks]


def pools(
    corpus,
    heading_weight=0.0,
    stem=0,
    depth=50,
    embed=full_text,
    weights=None,
    records=RECORDS,
    embedder=EMB,
):
    """{(scenario, lang): ranked chunk indices} for dense, bm25 and their RRF."""
    Q = queries(records, embedder)
    out = {}
    for l in LANGS:
        V = embedder.encode([embed(c) for c in corpus[l]])
        B = BM25(corpus[l], heading_weight, stem)
        for r, q in zip(records, Q):
            if r["language"] == l:
                d = ranked(V @ q, depth)
                s = ranked(B.scores(r["question"]), depth, True)
                out[r["scenario_id"], l] = {
                    "dense": d,
                    "bm25": s,
                    "rrf": fuse([d, s], weights),
                }
    return out


def evaluate(name, corpus, order, budget=2800, records=RECORDS, packer=pack):
    rows = {}
    for r in records:
        key = (r["scenario_id"], r["language"])
        docs = [corpus[key[1]][i] for i in order[key]]
        rows[key] = score(packer(docs, budget), r)
    hits = report(name, rows)
    return hits, rows


def finish():
    _tokens.save()
