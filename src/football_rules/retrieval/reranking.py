"""Optional pinned Qwen3-Reranker-0.6B cross-encoder; full pairs, no truncation."""

import math
from importlib.metadata import version
from pathlib import Path
from typing import Any

from football_rules.retrieval.model_utils import (
    resolve_device,
    verify_pinned_model_files,
)

MODEL_ID = "Qwen/Qwen3-Reranker-0.6B"
MODEL_REVISION = "e61197ed45024b0ed8a2d74b80b4d909f1255473"
MODEL_DIR = Path("data/models/qwen3-reranker-0.6b")
MODEL_FILES = (
    "config.json",
    "model.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
    "config_sentence_transformers.json",
    "modules.json",
    "sentence_bert_config.json",
    "chat_template.jinja",
    "1_LogitScore/config.json",
)
INSTRUCTION = (
    "Given a question about a football match situation, retrieve the passages of the "
    "Laws of the Game whose rules are needed to answer it"
)


def fuse_reranked(
    documents: list[dict[str, Any]], reranked: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """RRF60 of the first-stage order (weight 2) and the reranker order (weight 1).

    The reranker judges passages one by one and forgets the same-Law signal, so alone it
    lowers CER. Documents it did not see keep their place after the fused ones.
    """
    first = {document["chunk_id"]: n for n, document in enumerate(documents, start=1)}
    fused = [
        {
            **document,
            "fused_score": 2 / (60 + first[document["chunk_id"]]) + 1 / (60 + n),
        }
        for n, document in enumerate(reranked, start=1)
    ]
    fused.sort(key=lambda hit: (-hit["fused_score"], hit["chunk_id"]))
    seen = {document["chunk_id"] for document in reranked}
    return fused + [hit for hit in documents if hit["chunk_id"] not in seen]


def rank_documents(
    documents: list[dict[str, Any]], scores: list[float]
) -> list[dict[str, Any]]:
    if len(scores) != len(documents) or not all(
        math.isfinite(score) for score in scores
    ):
        raise ValueError("Reranker must return one finite score per document")

    ranked = [
        {**document, "retrieval_score": document["score"], "score": score}
        for document, score in zip(documents, scores, strict=True)
    ]
    return sorted(ranked, key=lambda hit: (-hit["score"], hit["chunk_id"]))


class CrossEncoderReranker:
    def __init__(self, device: str = "auto", model_path: Path = MODEL_DIR) -> None:
        verify_pinned_model_files(
            model_path,
            MODEL_REVISION,
            MODEL_FILES,
            "Download the pinned reranker revision; see README.md",
        )

        import torch
        from sentence_transformers import CrossEncoder

        self.device = resolve_device(device)
        torch.set_num_threads(4)
        self.max_tokens = 1024
        self.batch_size = 2
        self.model = CrossEncoder(
            str(model_path),
            device=self.device,
            max_length=self.max_tokens,
            local_files_only=True,
            model_kwargs={"dtype": torch.float32},
            activation_fn=torch.nn.Identity(),
        )

    def parameters(self) -> dict[str, object]:
        return {
            "model": MODEL_ID,
            "revision": MODEL_REVISION,
            "device": self.device,
            "dtype": "float32",
            "batch_size": self.batch_size,
            "max_pair_tokens": self.max_tokens,
            "truncation": "reject_overflow",
            "scores": "yes_minus_no_logits",
            "instruction": INSTRUCTION,
            "torch": version("torch"),
            "sentence_transformers": version("sentence-transformers"),
        }

    def rerank(
        self, query: str, documents: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        if not query.strip() or any(
            not document["text"].strip() for document in documents
        ):
            raise ValueError("Provide a nonempty question and nonempty passage texts")
        if len({document["chunk_id"] for document in documents}) != len(documents):
            raise ValueError("Reranker candidates must have unique IDs")
        if not documents:
            return []

        pairs = [(query, document["text"]) for document in documents]
        # Count the actual chat template, including the instruction and answer suffix.
        prediction_kwargs: dict[str, Any] = {
            "prompt": INSTRUCTION,
            "processing_kwargs": {"text": {"truncation": False}},
        }
        features = self.model.preprocess(pairs, **prediction_kwargs)
        lengths = features["attention_mask"].sum(dim=1).tolist()

        if max(lengths) > self.max_tokens:
            raise ValueError("Query/passage pair exceeds reranker token limit")

        scores = self.model.predict(
            pairs,
            batch_size=self.batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            **prediction_kwargs,
        )
        return rank_documents(documents, [float(score) for score in scores])
