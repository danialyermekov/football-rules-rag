"""Equal-weight RRF over dense and BM25, then a same-Law boost of the fused scores."""

from collections import defaultdict
from typing import Any

from football_rules.config import RETRIEVAL_PROFILES, RetrievalProfile
from football_rules.retrieval.bm25 import BM25Retriever
from football_rules.retrieval.store import DenseRetriever

# Below 48 the leader of one branch, 1/(k+1), beats a chunk ranked 50th in both, 2/(k+50).
RRF_RANK_CONSTANT = 20
# The Law vote is taken over this many best fused hits.
LAW_VOTERS = 10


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


def boost_same_law(
    documents: list[dict[str, Any]], profile: RetrievalProfile
) -> list[dict[str, Any]]:
    """Lift chunks of the Laws that dominate the best hits.

    A question often needs an offence and its sanction from the same Law, while only
    the offence resembles the question. Chunks without `chapter` are left unchanged.
    """
    if not any("chapter" in document for document in documents):
        return documents

    weighted = [
        {
            **document,
            "score": document["score"]
            * (1 if document["chapter"] == "laws" else profile.other_chapter_weight),
        }
        for document in documents
    ]
    weighted.sort(key=lambda hit: (-hit["score"], hit["chunk_id"]))
    votes: dict[int, float] = defaultdict(float)

    for document in weighted[:LAW_VOTERS]:
        if document["law"] is not None:
            votes[document["law"]] += document["score"]

    if votes:
        scale = profile.law_boost * weighted[0]["score"] / sum(votes.values())
        for document in weighted:
            document["score"] += scale * votes.get(document["law"], 0.0)

    return sorted(weighted, key=lambda hit: (-hit["score"], hit["chunk_id"]))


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
        fused = reciprocal_rank_fusion(
            self.dense.search(query, language, branch_depth),
            self.bm25.search(query, language, branch_depth),
        )
        return boost_same_law(fused, RETRIEVAL_PROFILES[language])
