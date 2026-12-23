"""Central configuration defaults for the Football Rules RAG pipeline."""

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

DEFAULT_DEVICE = "auto"
DEVICE_CHOICES = ("auto", "cpu", "cuda")

# Each retrieval branch returns this many candidates before RRF fusion.
DEFAULT_CANDIDATE_DEPTH = 50
DEFAULT_CONTEXT_BUDGET = 2800

SUPPORTED_LANGUAGES = ("ru", "en")
# "auto" picks ru/en from the question's alphabet.
LANGUAGE_CHOICES = ("auto", *SUPPORTED_LANGUAGES)
DEFAULT_LANGUAGE = "auto"

DEFAULT_GENERATION_MODEL = "gemini-2.5-flash-lite"
SUPPORTED_MODELS = (
    "gemini-2.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-4-argon",
)
