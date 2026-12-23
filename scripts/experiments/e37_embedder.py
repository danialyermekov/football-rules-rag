"""E37: query instruction for the 0.6B embedder, and Qwen3-Embedding-4B in 4-bit.

Usage: e37_embedder.py prompts | e37_embedder.py 4b   (4b needs PYTHONPATH=tmp/bnb)
"""

import sys
from time import perf_counter

from e33_rerank import STEM
from e34_smoothing import rrf_all, smooth
from lab import LANGS, sha
from models import QUERY_PROMPT, Embedder
from search import (
    BM25,
    EMB,
    RECORDS,
    build,
    evaluate,
    finish,
    full_text,
    ranked,
    with_heading_text,
)

PROMPTS = {
    "web": QUERY_PROMPT,
    "domain": "Instruct: Given a question about a football match situation, retrieve the passages "
    "of the Laws of the Game whose rules are needed to answer it\nQuery:",
    "domain-short": "Instruct: Given a football question, retrieve the relevant rule from the "
    "Laws of the Game\nQuery:",
    "none": "",
}


class Embedder4B(Embedder):
    def __init__(self):
        super().__init__("data/models/qwen3-embedding-4b", "q4b-nf4")

    def encode(self, texts, prompt="", batch=8):
        if any(sha(prompt, t) not in self.cache.data for t in texts) and self.model is None:
            import torch
            from sentence_transformers import SentenceTransformer
            from transformers import BitsAndBytesConfig

            self.model = SentenceTransformer(
                str(self.path), device="cuda", local_files_only=True,
                model_kwargs={
                    "quantization_config": BitsAndBytesConfig(
                        load_in_4bit=True, bnb_4bit_quant_type="nf4",
                        bnb_4bit_compute_dtype=torch.float16),
                    "attn_implementation": "sdpa", "device_map": {"": 0},
                },
            )
            self.model.tokenizer.padding_side = "left"
        return super().encode(texts, prompt, batch)


def run(name, embedder, prompt, size, l):
    corpus = build(size)
    head = {l: with_heading_text(corpus[l])}
    started = perf_counter()
    V = embedder.encode([full_text(c) for c in corpus[l]])
    Q = embedder.encode([r["question"] for r in RECORDS], prompt)
    print(f"{name} encode {perf_counter() - started:.0f}s", flush=True)
    B = BM25(corpus[l], 1, STEM[l])
    keys = [(r["scenario_id"], l) for r in RECORDS]
    evaluate(f"{size} {name} dense", head, {k: ranked(V @ q, 80) for k, q in zip(keys, Q)})
    for wd in (1, 2):
        base = {k: rrf_all(V @ q, B.scores(r["question"]), wd=wd) for k, r, q in zip(keys, RECORDS, Q)}
        for law in (0, 0.2, 0.4, 0.7):
            evaluate(f"{size} {name} w{wd} law{law}", head,
                     {k: smooth(s, corpus[l], 0, law)[:80] for k, s in base.items()})


if __name__ == "__main__":
    for l in LANGS:
        if sys.argv[1] == "4b":
            model = Embedder4B()
            for prompt in ("web", "domain"):
                run(f"4B-{prompt}", model, PROMPTS[prompt], 1000, l)
        else:
            for prompt, text in PROMPTS.items():
                run(f"0.6B-{prompt}", EMB, text, 1000, l)
    finish()
