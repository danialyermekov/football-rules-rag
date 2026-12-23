"""GPU model wrappers with on-disk caches; a cached run never loads the model."""

import numpy as np
from lab import ROOT, Cache, sha

QUERY_PROMPT = (
    "Instruct: Given a web search query, retrieve relevant passages that answer "
    "the query\nQuery:"
)
RERANK_INSTRUCTION = (
    "Given a web search query, retrieve relevant passages that answer the query"
)


class Embedder:
    def __init__(self, path="data/models/qwen3-embedding-0.6b", name="q06"):
        self.path, self.name, self.model = ROOT / path, name, None
        self.cache = Cache(f"emb-{name}")

    def encode(self, texts, prompt="", batch=16):
        keys = [sha(prompt, text) for text in texts]
        todo = {k: prompt + t for k, t in zip(keys, texts) if k not in self.cache.data}
        if todo:
            import torch
            from sentence_transformers import SentenceTransformer

            if self.model is None:
                self.model = SentenceTransformer(
                    str(self.path),
                    device="cuda",
                    local_files_only=True,
                    model_kwargs={"dtype": torch.float16, "attn_implementation": "sdpa"},
                )
                self.model.tokenizer.padding_side = "left"
            vectors = self.model.encode(
                list(todo.values()), prompt="", batch_size=batch,
                normalize_embeddings=True, show_progress_bar=False,
            )
            self.cache.data.update(zip(todo, vectors.astype(np.float32)))
            self.cache.save()
        return np.stack([self.cache.data[k] for k in keys])


class Reranker:
    def __init__(self, path="data/models/qwen3-reranker-0.6b", name="r06"):
        self.path, self.name, self.model = ROOT / path, name, None
        self.cache = Cache(f"rerank-{name}")

    def scores(self, pairs, instruction=RERANK_INSTRUCTION, batch=16):
        keys = [sha(instruction, q, t) for q, t in pairs]
        todo = {k: p for k, p in zip(keys, pairs) if k not in self.cache.data}
        if todo:
            import torch
            from sentence_transformers import CrossEncoder

            if self.model is None:
                self.model = CrossEncoder(
                    str(self.path), device="cuda", max_length=2048,
                    local_files_only=True, model_kwargs={"dtype": torch.float16},
                    activation_fn=torch.nn.Identity(),
                )
            # Length-sorted batches keep padding small.
            items = sorted(todo.items(), key=lambda kv: len(kv[1][1]))
            step = 512
            for i in range(0, len(items), step):
                part = items[i : i + step]
                values = self.model.predict(
                    [p for _, p in part], batch_size=batch, prompt=instruction,
                    show_progress_bar=False, convert_to_numpy=True,
                )
                self.cache.data.update({k: float(v) for (k, _), v in zip(part, values)})
                self.cache.save()
        return np.array([self.cache.data[k] for k in keys])
