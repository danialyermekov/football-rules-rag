"""Retrieval: Qwen3 dense + BM25 fused with RRF, optional reranker, context packing."""

from football_rules.retrieval.bm25 import BM25Retriever, tokenize
from football_rules.retrieval.context import pack_context, render_context
from football_rules.retrieval.embeddings import Embedder, QwenEmbedder
from football_rules.retrieval.hybrid import HybridRetriever, reciprocal_rank_fusion
from football_rules.retrieval.reranking import CrossEncoderReranker, rank_documents
from football_rules.retrieval.store import (
    DenseRetriever,
    index_chunks,
    read_chunks,
    resolve_collection,
)

__all__ = [
    "BM25Retriever",
    "CrossEncoderReranker",
    "DenseRetriever",
    "Embedder",
    "HybridRetriever",
    "QwenEmbedder",
    "index_chunks",
    "pack_context",
    "rank_documents",
    "read_chunks",
    "reciprocal_rank_fusion",
    "render_context",
    "resolve_collection",
    "tokenize",
]
