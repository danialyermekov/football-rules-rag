"""In-memory BM25 Okapi with independent Russian and English statistics."""

import hashlib
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

from football_rules.config import RETRIEVAL_PROFILES
from football_rules.retrieval.store import read_chunks


def tokenize(text: str, prefix: int = 0) -> list[str]:
    """Split into normalized words; `prefix` > 0 keeps only their first letters."""
    normalized = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    words = re.findall(r"[^\W_]+", normalized)
    return [word[:prefix] for word in words] if prefix else words


class BM25Retriever:
    def __init__(self, chunks_path: Path) -> None:
        chunks = read_chunks(chunks_path)

        if any(chunk["language"] not in {"ru", "en"} for chunk in chunks):
            raise ValueError("BM25 corpus languages must be en/ru")

        self.k1 = 1.2
        self.b = 0.75
        self.documents = {
            language: [chunk for chunk in chunks if chunk["language"] == language]
            for language in ("ru", "en")
        }
        self.terms = {
            language: [
                Counter(
                    tokenize(chunk["text"], RETRIEVAL_PROFILES[language].bm25_prefix)
                )
                for chunk in documents
            ]
            for language, documents in self.documents.items()
        }
        self.lengths = {
            language: [sum(terms.values()) for terms in rows]
            for language, rows in self.terms.items()
        }
        self.frequencies: dict[str, Counter[str]] = {}

        for language, rows in self.terms.items():
            frequencies: Counter[str] = Counter()

            for terms in rows:
                frequencies.update(terms.keys())

            self.frequencies[language] = frequencies

        self.manifest = {
            "chunks_sha256": hashlib.sha256(chunks_path.read_bytes()).hexdigest()
        }

    def search(self, query: str, language: str, k: int = 5) -> list[dict[str, Any]]:
        if not query.strip() or language not in {"ru", "en"} or k <= 0:
            raise ValueError("Provide a nonempty query, language en/ru and positive k")

        documents = self.documents[language]
        lengths = self.lengths[language]
        total_length = sum(lengths)

        if not documents or total_length == 0:
            return []

        average_length = total_length / len(documents)
        prefix = RETRIEVAL_PROFILES[language].bm25_prefix
        query_terms = sorted(set(tokenize(query, prefix)))
        scores = []

        for document, terms, length in zip(
            documents, self.terms[language], lengths, strict=True
        ):
            score = 0.0
            normalization = self.k1 * (1 - self.b + self.b * length / average_length)

            for term in query_terms:
                frequency = terms[term]

                if frequency:
                    df = self.frequencies[language][term]
                    idf = math.log1p((len(documents) - df + 0.5) / (df + 0.5))
                    score += (
                        idf * frequency * (self.k1 + 1) / (frequency + normalization)
                    )

            if score > 0:
                scores.append({**document, "score": score})

        return sorted(scores, key=lambda hit: (-hit["score"], hit["chunk_id"]))[:k]
