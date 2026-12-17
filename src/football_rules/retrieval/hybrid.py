"""Equal-weight Reciprocal Rank Fusion (RRF60) over dense and BM25 retrievers."""

from typing import Any

from football_rules.retrieval.bm25 import BM25Retriever
from football_rules.retrieval.store import DenseRetriever

RRF_RANK_CONSTANT = 60


def reciprocal_rank_fusion(
    dense: list[dict[str, Any]], bm25: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Fuse two ranked lists; keep per-branch ranks and scores for diagnostics."""
    combined: dict[str, dict[str, Any]] = {}

    for name, documents in (("dense", dense), ("bm25", bm25)):
        seen = set()

        for rank, document in enumerate(documents, start=1):
            identity = document["chunk_id"]

            if identity in seen:
                raise ValueError("Each RRF input must contain unique chunk IDs")

            seen.add(identity)
            hit = combined.setdefault(
                identity,
                {**document, "score": 0.0, "branch_ranks": {}, "branch_scores": {}},
            )
            hit["score"] += 1 / (RRF_RANK_CONSTANT + rank)
            hit["branch_ranks"][name] = rank
            hit["branch_scores"][name] = document["score"]

    return sorted(combined.values(), key=lambda hit: (-hit["score"], hit["chunk_id"]))


class HybridRetriever:
    """Own the dense client and return the complete fused union of both branches."""

    def __init__(self, dense: DenseRetriever, bm25: BM25Retriever) -> None:
        if dense.manifest["chunks_sha256"] != bm25.manifest["chunks_sha256"]:
            dense.close()
            raise ValueError("Hybrid branches must use the same chunk corpus")

        self.dense = dense
        self.bm25 = bm25

    def close(self) -> None:
        self.dense.close()

    def search(
        self, query: str, language: str, branch_depth: int = 50
    ) -> list[dict[str, Any]]:
        return reciprocal_rank_fusion(
            self.dense.search(query, language, branch_depth),
            self.bm25.search(query, language, branch_depth),
        )
