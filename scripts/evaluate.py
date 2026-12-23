"""Measure retrieval quality (Complete Evidence Rate) of the production pipeline.

Runs the same RetrievalPipeline as `football-rules ask/chat` (Qwen3 + BM25 + RRF60,
same-Law boost, optionally the reranker, per-language context budget) over the RU/EN evaluation
questions and checks whether the packed context contains the gold evidence spans.
No Gemini calls are made, so no API key is needed.

    uv run --no-sync python scripts/evaluate.py              # dev split
    uv run --no-sync python scripts/evaluate.py --rerank
    uv run --no-sync python scripts/evaluate.py --split test # held-out split: run rarely
"""

import argparse
import json
from pathlib import Path
from time import perf_counter
from typing import Any

from football_rules.config import (
    DEFAULT_CHUNKS_PATH,
    DEFAULT_CLEANED_PAGES_PATH,
    DEFAULT_DEVICE,
    DEFAULT_EMBEDDING,
    DEFAULT_QDRANT_PATH,
    DEVICE_CHOICES,
    EMBEDDING_CHOICES,
    SUPPORTED_LANGUAGES,
)
from football_rules.evaluation import evidence_metrics
from football_rules.io import read_jsonl

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS_PATH = ROOT / "data/evaluation/scenarios.jsonl"
EVIDENCE_PATH = ROOT / "data/evaluation/evidence.jsonl"
METRICS = (
    "complete_evidence",
    "strict_complete_evidence",
    "evidence_recall",
    "evidence_coverage",
)


def evaluation_records(split: str = "dev") -> list[dict[str, Any]]:
    """One record per (scenario, language) for scenarios that require evidence."""
    evidence = {item["id"]: item for item in read_jsonl(EVIDENCE_PATH)}
    records = []

    for row in read_jsonl(SCENARIOS_PATH):
        if row["split"] != split or not row["required_evidence"]:
            continue

        for language in SUPPORTED_LANGUAGES:
            records.append(
                {
                    "scenario_id": row["id"],
                    "language": language,
                    "question": row["questions"][language],
                    "required_evidence": [
                        {"id": key, "locators": evidence[key]["locators"][language]}
                        for key in row["required_evidence"]
                    ],
                }
            )

    return records


def summarize(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    summary = {}

    for language in SUPPORTED_LANGUAGES:
        selected = [row for row in rows if row["language"] == language]
        if not selected:
            continue

        def mean(key: str, rows: list[dict[str, Any]] = selected) -> float:
            return sum(row[key] for row in rows) / len(rows)

        summary[language] = {
            "questions": len(selected),
            **{metric: round(mean(metric), 4) for metric in METRICS},
            "context_tokens_mean": round(mean("context_tokens"), 1),
            "retrieval_seconds_mean": round(mean("seconds"), 3),
        }

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument("--device", choices=DEVICE_CHOICES, default=DEFAULT_DEVICE)
    parser.add_argument(
        "--embedding", choices=EMBEDDING_CHOICES, default=DEFAULT_EMBEDDING
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_QDRANT_PATH)
    parser.add_argument("--chunks", type=Path, default=DEFAULT_CHUNKS_PATH)
    parser.add_argument("--pages", type=Path, default=DEFAULT_CLEANED_PAGES_PATH)
    parser.add_argument(
        "--budget", type=int, help="Same token budget for both languages"
    )
    parser.add_argument("--language", choices=SUPPORTED_LANGUAGES)
    parser.add_argument("--limit", type=int, help="Evaluate only the first N questions")
    parser.add_argument(
        "--output", type=Path, help="Per-question JSON report (default under tmp/)"
    )
    args = parser.parse_args()

    from football_rules.retrieval.pipeline import RetrievalPipeline

    pages = {
        (page["document_id"], page["pdf_page"]): page for page in read_jsonl(args.pages)
    }
    records = [
        record
        for record in evaluation_records(args.split)
        if args.language in (None, record["language"])
    ][: args.limit]
    rows = []

    with RetrievalPipeline(
        args.database,
        chunks_path=args.chunks,
        rerank=args.rerank,
        device=args.device,
        embedding=args.embedding,
    ) as pipeline:
        for number, record in enumerate(records, start=1):
            started = perf_counter()
            context = pipeline.retrieve(
                record["question"], record["language"], args.budget
            )
            seconds = perf_counter() - started
            metrics = evidence_metrics(
                context["documents"], record["required_evidence"], pages
            )
            rows.append(
                {
                    "scenario_id": record["scenario_id"],
                    "language": record["language"],
                    "question": record["question"],
                    **metrics,
                    "context_tokens": context["token_count"],
                    "seconds": seconds,
                    "chunk_ids": [doc["chunk_id"] for doc in context["documents"]],
                }
            )
            print(f"\r{number}/{len(records)}", end="", flush=True)
        settings = pipeline.settings()

    print()
    report = {
        "split": args.split,
        "budget_override": args.budget,
        "settings": settings,
        "summary": summarize(rows),
        "questions": rows,
    }
    output = args.output or Path(
        f"tmp/evaluation/{args.split}{'-rerank' if args.rerank else ''}.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")

    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"Per-question report: {output}")


if __name__ == "__main__":
    main()
