"""Central configuration defaults for the Football Rules RAG pipeline."""

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MANIFEST_PATH = Path("docs/source-manifest.json")
DEFAULT_PAGES_PATH = Path("data/processed/pages.jsonl")
DEFAULT_CLEANED_PAGES_PATH = Path("data/processed/cleaned-pages.jsonl")
DEFAULT_CHUNKS_PATH = Path("data/processed/chunks.jsonl")
DEFAULT_QDRANT_PATH = Path("data/qdrant")
DEFAULT_SAVE_PATH = Path("tmp/saved-questions.jsonl")
DEFAULT_HISTORY_PATH = Path("tmp/chat-history")

DEFAULT_CHUNK_SIZE = 1000
DEFAULT_CHUNK_OVERLAP = 150
DEFAULT_CHUNK_STRATEGY = "structured"
CHUNK_STRATEGIES = ("structured", "recursive")

# "4b" finds more evidence but needs CUDA; set FOOTBALL_RULES_EMBEDDING=0.6b on CPU.
# Each model has its own index, so switching requires `football-rules index` once.
EMBEDDING_CHOICES = ("0.6b", "4b")
DEFAULT_EMBEDDING = os.getenv("FOOTBALL_RULES_EMBEDDING", "4b")

if DEFAULT_EMBEDDING not in EMBEDDING_CHOICES:
    raise ValueError(f"FOOTBALL_RULES_EMBEDDING must be one of {EMBEDDING_CHOICES}")

DEFAULT_DEVICE = "auto"
DEVICE_CHOICES = ("auto", "cpu", "cuda")

# Each branch ranks the whole language corpus (~420 chunks) so that the same-Law boost
# can lift chunks neither branch found; only the best fused ones go further.
DEFAULT_BRANCH_DEPTH = 1000
DEFAULT_CANDIDATE_DEPTH = 80
# The reranker sees only this many candidates; its ranking is fused, not trusted alone.
DEFAULT_RERANK_DEPTH = 20

SUPPORTED_LANGUAGES = ("ru", "en")


@dataclass(frozen=True)
class RetrievalProfile:
    """Per-language search settings, tuned on dev (docs/experiments/cer-improvement.md)."""

    # BM25 compares word prefixes of this length; 0 keeps full words.
    bm25_prefix: int
    # Share of the top hits' score given to every chunk of the same Law.
    law_boost: float
    # Qwen3 tokens. Russian needs ~1.57x more tokens than English for the same rule text.
    context_budget: int
    # Multiplier for chapters outside Laws 1-17, which mostly repeat the rules.
    other_chapter_weight: float = 0.8


RETRIEVAL_PROFILES = {
    "ru": RetrievalProfile(bm25_prefix=5, law_boost=0.4, context_budget=4400),
    "en": RetrievalProfile(bm25_prefix=0, law_boost=0.4, context_budget=2800),
}
# "auto" picks ru/en from the question's alphabet.
LANGUAGE_CHOICES = ("auto", *SUPPORTED_LANGUAGES)
DEFAULT_LANGUAGE = "auto"

DEFAULT_GENERATION_MODEL = "gemini-2.5-flash-lite"
SUPPORTED_MODELS = (
    "gemini-2.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-4-argon",
)
