# Football Rules RAG architecture

This document explains how the RAG pipeline works, from the source PDF to an answer with page citations.

## Overview

```text
IFAB / RFS PDF (2026/27, EN + RU)
   │
   ▼  [ingestion/pdf.py]        page-by-page text extraction (pypdf) + SHA-256 check
pages.jsonl
   │
   ▼  [ingestion/cleaning.py]   remove running headers and page numbers, join hyphenated line breaks
cleaned-pages.jsonl
   │
   ▼  [ingestion/chunking.py]   structural chunks (structure.py): law > section > list items, up to 1000 chars, with provenance
chunks.jsonl (843 chunks: 419 EN + 424 RU)
   │
   ├─────────────────────────────────────────┐
   ▼                                         ▼
[retrieval/embeddings.py + store.py]    [retrieval/bm25.py]
Dense: Qwen3-Embedding-4B (nf4) -> Qdrant   Lexical: BM25 Okapi (k1=1.2, b=0.75)
   │                                         │
   └─────────────────┬───────────────────────┘
                     ▼
            [retrieval/hybrid.py]
            RRF (k=20) over the language's whole corpus + same-law boost (top 80)
                     │
                     ▼  (optional, --rerank)
            [retrieval/reranking.py]
            CrossEncoderReranker (Qwen3-Reranker-0.6B)
                     │
                     ▼
            [retrieval/context.py]
            pack_context: whole chunks within the language budget: RU 4400, EN 2800 (Qwen tokenizer)
                     │
                     ▼
            [generation/gemini.py]
            Gemini + SYSTEM_PROMPT -> JSON {status, answer, citations}
                     │
                     ▼
            [app/service.py, app/chat.py, cli.py]
            AskSession + CLI: `chat` (default) and `ask`
```

## Layers and modules (`src/football_rules/`)

| Layer | Files | Responsibility |
|---|---|---|
| Configuration and I/O | `config.py`, `io.py`, `cli.py` | Paths, defaults, atomic JSONL writes, CLI commands |
| Ingestion | `ingestion/pdf.py`, `cleaning.py`, `chunking.py`, `structure.py` | Reading PDFs from the manifest, cleaning pages while keeping source text coordinates, chunking |
| Retrieval | `retrieval/model_utils.py`, `embeddings.py`, `store.py`, `bm25.py`, `hybrid.py`, `reranking.py`, `context.py`, `pipeline.py` | Device selection, Qwen3 embeddings, Qdrant Local, BM25, RRF, optional reranker, context packing. `RetrievalPipeline` joins them into one path shared by the chat and the evaluation |
| Generation | `generation/gemini.py` | Gemini request with a JSON schema (`answered`, `insufficient_context`, `needs_clarification`), empty-context guard and `citations` validation |
| App | `app/service.py`, `app/formatter.py`, `app/chat.py` | `AskSession` (retrieval + Gemini, language detection), formatting and saving answers, interactive chat |
| Evaluation | `evaluation/evidence.py`, `scripts/evaluate.py` | Complete Evidence Rate (CER) over source text coordinates for the working configuration |

## Key engineering decisions

1. **Character-level provenance.** Each chunk stores `document_id`, `pdf_page`, `printed_page` and its `source_spans` in the original page. This makes it possible to measure rule coverage independently of chunk size, and to check that the LLM cited pages it was actually given.
2. **Retrieval is evaluated with Complete Evidence Rate (CER).** Instead of tying the evaluation to chunk IDs, it checks whether the assembled context covers at least 80% of the non-whitespace characters of every required rule passage.
3. **Hallucination safeguards in code.**
   - With an empty context, `generate_answer` returns `insufficient_context` locally, without an API call.
   - `valid_citations` checks that all references (`document_id:pdf_page`) are unique and were present in the supplied context.
4. **One path for product and evaluation.** `chat`, `ask` and `scripts/evaluate.py` use the same `RetrievalPipeline` (`HybridRetriever` → optional `CrossEncoderReranker` → `pack_context`), so the metrics describe exactly what the user gets.
5. **The package contains only the working configuration.** Alternative embedders (BGE-M3, multilingual-E5), learned sparse retrieval, query rewriting, the MLflow/Ragas setup and other early experiments were removed. They remain in the Git history (tag `archive/research-experiments`), with results in [experiments-summary.md](experiments-summary.md). Code for the later CER experiments is in `scripts/experiments/`, with results in [experiments/cer-improvement.md](experiments/cer-improvement.md).
