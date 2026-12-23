"""Application service orchestrating retrieval, reranking, packing, and generation."""

import os
from pathlib import Path
from typing import Any, Self

from dotenv import load_dotenv
from google import genai
from google.genai import types

from football_rules.config import (
    DEFAULT_CHUNKS_PATH,
    DEFAULT_DEVICE,
    DEFAULT_EMBEDDING,
    DEFAULT_GENERATION_MODEL,
    DEFAULT_QDRANT_PATH,
    LANGUAGE_CHOICES,
    SUPPORTED_MODELS,
)
from football_rules.generation.gemini import generate_answer, valid_citations
from football_rules.retrieval.pipeline import RetrievalPipeline


def generation_options(model: str) -> dict[str, Any]:
    """Return model-specific Gemini decoding parameters."""
    if model not in SUPPORTED_MODELS:
        raise ValueError(f"Unsupported model: {model}")

    if model == "gemini-3.8-flash":
        return {"thinking_level": types.ThinkingLevel.LOW, "max_output_tokens": 2048}

    if model == "gemini-4-argon":
        return {
            "thinking_level": types.ThinkingLevel.LOW,
            "max_output_tokens": 32768,
            "temperature": None,
        }

    return {}


def detect_language(text: str) -> str:
    """Guess ru/en from the alphabet: any Cyrillic majority means Russian."""
    cyrillic = sum("а" <= char <= "я" or char == "ё" for char in text.lower())
    latin = sum("a" <= char <= "z" for char in text.lower())
    return "ru" if cyrillic >= latin and cyrillic else "en"


def resolve_language(language: str, text: str) -> str:
    if language not in LANGUAGE_CHOICES:
        raise ValueError(f"Language must be one of {', '.join(LANGUAGE_CHOICES)}")
    return detect_language(text) if language == "auto" else language


def _serialize_options(options: dict[str, Any]) -> dict[str, Any]:
    serialized: dict[str, Any] = {}

    for key, value in options.items():
        if isinstance(value, types.ThinkingLevel):
            serialized[key] = value.name
        else:
            serialized[key] = value

    return serialized


class AskSession:
    """Reusable Hybrid retrieval + Gemini session that loads models and indexes once."""

    def __init__(
        self,
        database: Path = DEFAULT_QDRANT_PATH,
        collection: str | None = None,
        chunks_path: Path = DEFAULT_CHUNKS_PATH,
        *,
        rerank: bool = False,
        device: str = DEFAULT_DEVICE,
        embedding: str = DEFAULT_EMBEDDING,
    ) -> None:
        self._api_key = self._load_api_key()
        self.pipeline = RetrievalPipeline(
            database,
            collection,
            chunks_path,
            rerank=rerank,
            device=device,
            embedding=embedding,
        )
        self._closed = False

    @property
    def rerank(self) -> bool:
        return self.pipeline.rerank

    def set_rerank(self, enabled: bool) -> None:
        self.pipeline.set_rerank(enabled)

    @staticmethod
    def _load_api_key() -> str:
        load_dotenv(".env")
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

        if not key:
            raise ValueError("Configure GEMINI_API_KEY in environment or .env")

        return key

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self.pipeline.close()

    def _generate(
        self,
        query: str,
        language: str,
        context_text: str,
        model: str,
        options: dict[str, Any],
    ) -> dict[str, Any]:
        timeout_ms = 900_000 if model == "gemini-4-argon" else 60_000
        http_options = types.HttpOptions(
            timeout=timeout_ms,
            retry_options=types.HttpRetryOptions(attempts=1),
        )

        with genai.Client(api_key=self._api_key, http_options=http_options) as client:
            return generate_answer(
                client,
                query,
                language,
                context_text,
                model=model,
                **options,
            )

    def ask(
        self,
        query: str,
        language: str = "auto",
        model: str = DEFAULT_GENERATION_MODEL,
    ) -> dict[str, Any]:
        """Answer a single question using Hybrid retrieval and grounded Gemini."""
        if not query.strip():
            raise ValueError("Question must not be empty")

        language = resolve_language(language, query)

        options = generation_options(model)
        context = self.pipeline.retrieve(query, language)
        output = self._generate(query, language, context["text"], model, options)

        output.update(
            {
                "question": query,
                "language": language,
                "requested_model": model,
                "context": context["text"],
                "context_token_count": context["token_count"],
                "documents": context["documents"],
                "settings": {
                    **self.pipeline.settings(),
                    "generation_options": _serialize_options(options),
                },
            }
        )
        output["citations_valid"] = valid_citations(output)
        return output


def ask_question(
    query: str,
    language: str,
    model: str,
    database: Path,
    collection: str | None = None,
    *,
    rerank: bool = False,
    device: str = DEFAULT_DEVICE,
    embedding: str = DEFAULT_EMBEDDING,
) -> dict[str, Any]:
    """Convenience one-shot entrypoint that opens and closes an AskSession."""
    if not query.strip():
        raise ValueError("Question must not be empty")
    resolve_language(language, query)

    with AskSession(
        database=database,
        collection=collection,
        rerank=rerank,
        device=device,
        embedding=embedding,
    ) as session:
        return session.ask(query, language, model)
