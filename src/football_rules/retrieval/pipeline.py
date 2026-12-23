"""The production retrieval path shared by the app and the evaluation script."""

from pathlib import Path
from typing import Any, Self

from football_rules.config import (
    DEFAULT_BRANCH_DEPTH,
    DEFAULT_CANDIDATE_DEPTH,
    DEFAULT_CHUNKS_PATH,
    DEFAULT_CONTEXT_BUDGET,
    DEFAULT_DEVICE,
    DEFAULT_QDRANT_PATH,
)
from football_rules.retrieval.bm25 import BM25Retriever
from football_rules.retrieval.context import pack_context
from football_rules.retrieval.embeddings import MODEL_ID, QwenEmbedder
from football_rules.retrieval.hybrid import HybridRetriever
from football_rules.retrieval.reranking import CrossEncoderReranker
from football_rules.retrieval.store import DenseRetriever, resolve_collection


class RetrievalPipeline:
    """Qwen3 dense + BM25 -> RRF60 -> optional reranker -> context packing.

    Models and the Qdrant index are loaded once; the reranker only on first use.
    """

    def __init__(
        self,
        database: Path = DEFAULT_QDRANT_PATH,
        collection: str | None = None,
        chunks_path: Path = DEFAULT_CHUNKS_PATH,
        *,
        rerank: bool = False,
        device: str = DEFAULT_DEVICE,
    ) -> None:
        self.database = database
        self.collection = resolve_collection(database, collection, MODEL_ID)
        self.chunks_path = chunks_path
        self.device = device
        self.reranker: CrossEncoderReranker | None = None
        self._reranker_model: CrossEncoderReranker | None = None

        self.embedder = QwenEmbedder(device=device)
        dense = DenseRetriever(database, self.collection, self.embedder)
        try:
            self.retriever = HybridRetriever(dense, BM25Retriever(chunks_path))
            self.set_rerank(rerank)
        except Exception:
            dense.close()
            raise

    @property
    def rerank(self) -> bool:
        return self.reranker is not None

    def set_rerank(self, enabled: bool) -> None:
        """Turn reranking on or off; the reranker model is loaded once, on first use."""
        if enabled and self._reranker_model is None:
            self._reranker_model = CrossEncoderReranker(device=self.device)
        self.reranker = self._reranker_model if enabled else None

    def retrieve(self, query: str, language: str) -> dict[str, Any]:
        """Return the packed context: documents, rendered text and token count."""
        documents = self.retriever.search(query, language, DEFAULT_BRANCH_DEPTH)[
            :DEFAULT_CANDIDATE_DEPTH
        ]

        if self.reranker is not None:
            documents = self.reranker.rerank(query, documents)

        return pack_context(
            documents, DEFAULT_CONTEXT_BUDGET, self.embedder.count_tokens
        )

    def settings(self) -> dict[str, Any]:
        return {
            "database": str(self.database),
            "collection": self.collection,
            "chunks_path": str(self.chunks_path),
            "embedding": MODEL_ID,
            "strategy": "hybrid+rerank" if self.rerank else "hybrid",
            "rerank": self.rerank,
            "candidate_depth": DEFAULT_CANDIDATE_DEPTH,
            "token_budget": DEFAULT_CONTEXT_BUDGET,
        }

    def close(self) -> None:
        self.retriever.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
