"""Grounded answer generation subpackage."""

from football_rules.generation.gemini import (
    SYSTEM_PROMPT,
    Answer,
    generate_answer,
    valid_citations,
)

__all__ = ["SYSTEM_PROMPT", "Answer", "generate_answer", "valid_citations"]
