"""Command-line interface for the Football Rules RAG pipeline."""

import argparse
import json
from pathlib import Path

from football_rules.config import (
    CHUNK_STRATEGIES,
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    DEFAULT_CHUNK_STRATEGY,
    DEFAULT_CHUNKS_PATH,
    DEFAULT_CLEANED_PAGES_PATH,
    DEFAULT_DEVICE,
    DEFAULT_EMBEDDING,
    DEFAULT_GENERATION_MODEL,
    DEFAULT_HISTORY_PATH,
    DEFAULT_LANGUAGE,
    DEFAULT_MANIFEST_PATH,
    DEFAULT_PAGES_PATH,
    DEFAULT_QDRANT_PATH,
    DEFAULT_SAVE_PATH,
    DEVICE_CHOICES,
    EMBEDDING_CHOICES,
    LANGUAGE_CHOICES,
    SUPPORTED_LANGUAGES,
    SUPPORTED_MODELS,
)


def _add_ingestion_commands(commands: argparse._SubParsersAction) -> None:
    ingestion = commands.add_parser(
        "ingest", help="Extract the registered PDFs page by page"
    )
    ingestion.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    ingestion.add_argument("--output", type=Path, default=DEFAULT_PAGES_PATH)

    cleaning = commands.add_parser(
        "clean", help="Clean extracted pages while retaining source ranges"
    )
    cleaning.add_argument("--input", type=Path, default=DEFAULT_PAGES_PATH)
    cleaning.add_argument("--output", type=Path, default=DEFAULT_CLEANED_PAGES_PATH)

    chunking = commands.add_parser(
        "chunk", help="Split cleaned pages with source provenance"
    )
    chunking.add_argument("--input", type=Path, default=DEFAULT_CLEANED_PAGES_PATH)
    chunking.add_argument("--output", type=Path, default=DEFAULT_CHUNKS_PATH)
    chunking.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE)
    chunking.add_argument("--chunk-overlap", type=int, default=DEFAULT_CHUNK_OVERLAP)
    chunking.add_argument(
        "--strategy", choices=CHUNK_STRATEGIES, default=DEFAULT_CHUNK_STRATEGY
    )


def _add_retrieval_commands(commands: argparse._SubParsersAction) -> None:
    indexing = commands.add_parser(
        "index", help="Embed chunks and build a local Qdrant collection"
    )
    indexing.add_argument("--input", type=Path, default=DEFAULT_CHUNKS_PATH)
    indexing.add_argument("--database", type=Path, default=DEFAULT_QDRANT_PATH)
    indexing.add_argument("--device", choices=DEVICE_CHOICES, default=DEFAULT_DEVICE)
    indexing.add_argument(
        "--embedding",
        choices=EMBEDDING_CHOICES,
        default=DEFAULT_EMBEDDING,
        help="Embedding model; each needs its own index",
    )

    searching = commands.add_parser(
        "search", help="Debug: dense-only Qdrant search without Gemini"
    )
    searching.add_argument("query")
    searching.add_argument("--language", choices=SUPPORTED_LANGUAGES, required=True)
    searching.add_argument("--collection", default=None)
    searching.add_argument("--database", type=Path, default=DEFAULT_QDRANT_PATH)
    searching.add_argument("--k", type=int, default=5)
    searching.add_argument("--device", choices=DEVICE_CHOICES, default=DEFAULT_DEVICE)
    searching.add_argument(
        "--embedding",
        choices=EMBEDDING_CHOICES,
        default=DEFAULT_EMBEDDING,
        help="Embedding model; each needs its own index",
    )


def _add_qa_commands(commands: argparse._SubParsersAction) -> None:
    asking = commands.add_parser(
        "ask", help="Answer a question using Hybrid retrieval and Gemini"
    )
    asking.add_argument("query")
    asking.add_argument(
        "--language", choices=LANGUAGE_CHOICES, default=DEFAULT_LANGUAGE
    )
    asking.add_argument(
        "--model", choices=SUPPORTED_MODELS, default=DEFAULT_GENERATION_MODEL
    )
    asking.add_argument("--database", type=Path, default=DEFAULT_QDRANT_PATH)
    asking.add_argument("--collection", default=None)
    asking.add_argument("--device", choices=DEVICE_CHOICES, default=DEFAULT_DEVICE)
    asking.add_argument(
        "--embedding",
        choices=EMBEDDING_CHOICES,
        default=DEFAULT_EMBEDDING,
        help="Embedding model; each needs its own index",
    )
    asking.add_argument(
        "--rerank",
        action="store_true",
        help="Apply Qwen3 cross-encoder reranking before packing context",
    )
    asking.add_argument(
        "--json", action="store_true", help="Include sources and token usage"
    )
    asking.add_argument(
        "--sources", action="store_true", help="Show the retrieved context excerpts"
    )
    asking.add_argument(
        "--save",
        type=Path,
        default=None,
        help="Append question, sources, answer, and settings to a JSONL file",
    )

    chatting = commands.add_parser(
        "chat", help="Interactive chat (default when no command is given)"
    )
    chatting.add_argument(
        "--language", choices=LANGUAGE_CHOICES, default=DEFAULT_LANGUAGE
    )
    chatting.add_argument(
        "--model", choices=SUPPORTED_MODELS, default=DEFAULT_GENERATION_MODEL
    )
    chatting.add_argument("--database", type=Path, default=DEFAULT_QDRANT_PATH)
    chatting.add_argument("--collection", default=None)
    chatting.add_argument("--device", choices=DEVICE_CHOICES, default=DEFAULT_DEVICE)
    chatting.add_argument(
        "--embedding",
        choices=EMBEDDING_CHOICES,
        default=DEFAULT_EMBEDDING,
        help="Embedding model; each needs its own index",
    )
    chatting.add_argument(
        "--rerank",
        action="store_true",
        help="Apply Qwen3 cross-encoder reranking before packing context",
    )
    chatting.add_argument(
        "--save-path",
        type=Path,
        default=DEFAULT_SAVE_PATH,
        help="JSONL file used by the /save command",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Football Rules RAG. Run without a command to start the chat."
    )
    commands = parser.add_subparsers(dest="command")

    _add_ingestion_commands(commands)
    _add_retrieval_commands(commands)
    _add_qa_commands(commands)

    return parser


def _run_ask(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from football_rules.app import (
        ask_question,
        format_answer,
        format_sources,
        save_report,
    )

    if not args.query.strip():
        parser.error("Question must not be empty")

    report = ask_question(
        args.query,
        args.language,
        args.model,
        args.database,
        args.collection,
        rerank=args.rerank,
        device=args.device,
        embedding=args.embedding,
    )

    if args.save is not None:
        save_report(report, args.save)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print(format_answer(report, args.model))

    if args.sources:
        print("\n" + format_sources(report))


def _run_chat(args: argparse.Namespace) -> None:
    from football_rules.app import AskSession, chat_loop

    print("Loading the index and embedding model...", flush=True)
    with AskSession(
        args.database,
        args.collection,
        rerank=args.rerank,
        device=args.device,
        embedding=args.embedding,
    ) as session:
        chat_loop(
            session,
            language=args.language,
            model=args.model,
            save_path=args.save_path,
            history_path=DEFAULT_HISTORY_PATH,
        )


def _run_pipeline_command(args: argparse.Namespace) -> dict[str, object]:
    if args.command == "ingest":
        from football_rules.ingestion import ingest

        return ingest(args.manifest, args.output, Path.cwd())

    if args.command == "clean":
        from football_rules.ingestion import clean_corpus

        return clean_corpus(args.input, args.output)

    if args.command == "chunk":
        from football_rules.ingestion import ChunkConfig, chunk_corpus

        config = ChunkConfig(args.chunk_size, args.chunk_overlap, args.strategy)
        return chunk_corpus(args.input, args.output, config)

    if args.command == "index":
        from football_rules.retrieval import QwenEmbedder, index_chunks

        embedder = QwenEmbedder(device=args.device, name=args.embedding)
        return index_chunks(args.input, args.database, embedder)

    from football_rules.retrieval import (
        DenseRetriever,
        QwenEmbedder,
        resolve_collection,
    )
    from football_rules.retrieval.embeddings import EMBEDDING_MODELS

    model_id = EMBEDDING_MODELS[args.embedding].model_id
    collection = resolve_collection(args.database, args.collection, model_id)
    embedder = QwenEmbedder(device=args.device, name=args.embedding)
    retriever = DenseRetriever(args.database, collection, embedder)

    try:
        return {"documents": retriever.search(args.query, args.language, args.k)}
    finally:
        retriever.close()


def main(argv: list[str] | None = None) -> None:
    """CLI entrypoint for ingestion, indexing, search, and QA."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        args = parser.parse_args(["chat"])

    try:
        if args.command == "ask":
            _run_ask(args, parser)
            return

        if args.command == "chat":
            _run_chat(args)
            return
    except ValueError as exc:
        # Setup problems (no API key, no index, missing model files) need no traceback.
        parser.exit(1, f"Error: {exc}\n")

    report = _run_pipeline_command(args)
    print(json.dumps(report, ensure_ascii=False, indent=2))
