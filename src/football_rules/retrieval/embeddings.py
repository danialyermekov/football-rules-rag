"""Pinned local Qwen3-Embedding-0.6B with separate document and query encoding."""

from importlib.metadata import version
from pathlib import Path
from typing import Protocol

from football_rules.retrieval.model_utils import (
    resolve_device,
    verify_pinned_model_files,
)

MODEL_ID = "Qwen/Qwen3-Embedding-0.6B"
MODEL_REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
MODEL_DIR = Path("data/models/qwen3-embedding-0.6b")
MODEL_FILES = (
    "model.safetensors",
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "config_sentence_transformers.json",
    "modules.json",
    "1_Pooling/config.json",
)
QUERY_PROMPT = (
    "Instruct: Given a web search query, retrieve relevant passages that answer the query"
    "\nQuery:"
)


class Embedder(Protocol):
    """Interface the dense store needs; lets tests substitute a fixture embedder."""

    dimension: int

    def encode(self, texts: list[str]) -> list[list[float]]: ...

    def encode_queries(self, texts: list[str]) -> list[list[float]]: ...

    def parameters(self) -> dict[str, object]: ...


class QwenEmbedder:
    """Qwen3-Embedding-0.6B; the instruction prefix is applied only to queries."""

    dimension = 1024

    def __init__(self, model_path: Path = MODEL_DIR, *, device: str = "auto") -> None:
        verify_pinned_model_files(
            model_path,
            MODEL_REVISION,
            MODEL_FILES,
            "Download Qwen model files from the pinned revision; see README.md",
        )

        import torch
        from sentence_transformers import SentenceTransformer

        self.device = resolve_device(device)
        torch.set_num_threads(4)

        self.model = SentenceTransformer(
            str(model_path),
            device=self.device,
            local_files_only=True,
            model_kwargs={"dtype": torch.float32, "attn_implementation": "sdpa"},
        )
        self.model.tokenizer.padding_side = "left"

        if self.model.max_seq_length is None:
            raise ValueError("Embedding model must declare its token limit")

        self.max_tokens = self.model.max_seq_length
        self.batch_size = 2

    def parameters(self) -> dict[str, object]:
        return {
            "model": MODEL_ID,
            "revision": MODEL_REVISION,
            "dimension": self.dimension,
            "normalize_embeddings": True,
            "device": self.device,
            "dtype": "float32",
            "batch_size": self.batch_size,
            "max_seq_length": self.max_tokens,
            "query_prompt": QUERY_PROMPT,
            "document_prompt": "",
            "pooling": "last_token",
            "padding_side": "left",
            "attention": "sdpa",
            "sentence_transformers": version("sentence-transformers"),
            "transformers": version("transformers"),
            "torch": version("torch"),
        }

    def count_tokens(self, text: str) -> int:
        return len(self.model.tokenizer.encode(text, add_special_tokens=False))

    def encode(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts, "")

    def encode_queries(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts, QUERY_PROMPT)

    def _encode(self, texts: list[str], prompt: str) -> list[list[float]]:
        if not texts or any(not text.strip() for text in texts):
            raise ValueError("Embedding input must contain nonempty texts")

        prepared = [prompt + text for text in texts]
        tokens = self.model.tokenizer(prepared, padding=False, truncation=False)[
            "input_ids"
        ]

        if any(len(row) > self.max_tokens for row in tokens):
            raise ValueError(
                "Embedding input including prompt exceeds model token limit"
            )

        encoded = self.model.encode(
            prepared,
            prompt="",
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=len(texts) > self.batch_size,
            convert_to_numpy=True,
        )
        vectors: list[list[float]] = encoded.tolist()
        return vectors
