"""Pinned local Qwen3-Embedding (0.6B, or 4B in 4-bit) with separate document and query encoding."""

from dataclasses import dataclass
from importlib.metadata import version
from importlib.util import find_spec
from pathlib import Path
from typing import Protocol

from football_rules.config import DEFAULT_EMBEDDING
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


@dataclass(frozen=True)
class EmbeddingModel:
    model_id: str
    revision: str
    path: Path
    files: tuple[str, ...]
    dimension: int
    four_bit: bool = False


EMBEDDING_MODELS = {
    "0.6b": EmbeddingModel(MODEL_ID, MODEL_REVISION, MODEL_DIR, MODEL_FILES, 1024),
    "4b": EmbeddingModel(
        "Qwen/Qwen3-Embedding-4B",
        "5cf2132abc99cad020ac570b19d031efec650f2b",
        Path("data/models/qwen3-embedding-4b"),
        (
            "model-00001-of-00002.safetensors",
            "model-00002-of-00002.safetensors",
            "model.safetensors.index.json",
            *MODEL_FILES[1:],
        ),
        2560,
        four_bit=True,
    ),
}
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
    """Qwen3-Embedding; the instruction prefix is applied only to queries."""

    def __init__(
        self,
        model_path: Path | None = None,
        *,
        device: str = "auto",
        name: str = DEFAULT_EMBEDDING,
    ) -> None:
        self.spec = EMBEDDING_MODELS[name]
        self.dimension = self.spec.dimension
        model_path = model_path or self.spec.path
        verify_pinned_model_files(
            model_path,
            self.spec.revision,
            self.spec.files,
            "Download Qwen model files from the pinned revision; see README.md",
        )

        import torch
        from sentence_transformers import SentenceTransformer

        self.device = resolve_device(device)
        torch.set_num_threads(4)
        model_kwargs: dict[str, object] = {
            "dtype": torch.float32,
            "attn_implementation": "sdpa",
        }

        if self.spec.four_bit:
            model_kwargs = {**model_kwargs, **self._four_bit_kwargs()}

        self.model = SentenceTransformer(
            str(model_path),
            device=self.device,
            local_files_only=True,
            model_kwargs=model_kwargs,
        )
        self.model.tokenizer.padding_side = "left"

        if self.model.max_seq_length is None:
            raise ValueError("Embedding model must declare its token limit")

        self.max_tokens = self.model.max_seq_length
        self.batch_size = 2

    def _four_bit_kwargs(self) -> dict[str, object]:
        """4B weights take 8 GB in fp16; nf4 fits a 6 GB laptop GPU."""
        if self.device != "cuda":
            raise ValueError(
                "The 4b embedding model needs CUDA; on CPU use --embedding 0.6b "
                "or set FOOTBALL_RULES_EMBEDDING=0.6b"
            )

        if any(find_spec(name) is None for name in ("bitsandbytes", "accelerate")):
            raise ValueError(
                "The 4b embedding model needs bitsandbytes: "
                "uv sync --locked --extra cuda"
            )

        import torch
        from transformers import BitsAndBytesConfig

        return {
            "dtype": torch.float16,
            "device_map": {"": 0},
            "quantization_config": BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.float16,
            ),
        }

    def parameters(self) -> dict[str, object]:
        return {
            "model": self.spec.model_id,
            "revision": self.spec.revision,
            "dimension": self.dimension,
            "normalize_embeddings": True,
            "device": self.device,
            "dtype": "nf4/float16" if self.spec.four_bit else "float32",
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
