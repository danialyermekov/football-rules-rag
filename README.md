# Football Rules RAG

A bilingual (English/Russian) RAG assistant for the official **IFAB Laws of the Game 2026/27**. Ask a question in the terminal and get a Gemini answer with citations to the PDF pages it relies on.

- **Hybrid retrieval:** Qwen3-Embedding-4B and BM25, merged with reciprocal rank fusion.
- **Structure-aware chunks:** split along the document's own laws, sections and lists, each carrying its heading path.
- **Separate English and Russian settings** for lexical search and context size.
- **Verifiable answers:** JSON-schema output, citation checks, and explicit "not enough context" and "needs clarification" statuses.
- **Measured retrieval:** every stage is evaluated against annotated evidence spans.

## Results

The metric is **Complete Evidence Rate (CER)**: the share of questions for which the assembled context covers at least 80% of the text of *every* required rule passage. It measures retrieval and context packing, not the generated answer.

| Pipeline | Context budget, tokens | Dev EN | Dev RU | New questions EN | New questions RU |
|---|---:|---:|---:|---:|---:|
| Baseline: fixed-size chunks, 0.6B + BM25, RRF k=60 | 2800 | 78.9% (56/71) | 67.6% (48/71) | 74% (37/50) | 68% (34/50) |
| Current pipeline, 0.6B embeddings | 2800 | 94.4% (67/71) | 87.3% (62/71) | 82% (41/50) | 80% (40/50) |
| Current pipeline, 4B embeddings | 2800 | 97.2% (69/71) | 90.1% (64/71) | 88% (44/50) | 84% (42/50) |
| **Default: 4B, per-language budget** | **EN 2800 / RU 4400** | **97.2% (69/71)** | **93.0% (66/71)** | **88% (44/50)** | **86% (43/50)** |

Retrieval takes about 0.2 s per question on an RTX 3060 6 GB, without the reranker.

**Read the "new questions" columns as the realistic estimate.** Settings were tuned on dev. The 50 new questions were written and committed before any search was run on them, with all settings already fixed. They cover passages outside the dev annotations.

### What each stage contributes

New questions, 0.6B embeddings, correct out of 50 at three context budgets:

| Stage (cumulative) | EN 1000 | EN 2000 | EN 2800 | RU 1000 | RU 2000 | RU 2800 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 25 | 34 | 37 | 20 | 30 | 34 |
| + structural chunks with headings | 30 | 34 | 36 | 27 | 30 | 32 |
| + prefix stemming (Russian only) | 29 | 34 | 36 | 30 | 34 | 37 |
| + lower weight for text outside the Laws | 32 | 37 | 40 | 33 | 36 | 39 |
| + same-law boost | 31 | 37 | 42 | 33 | 39 | 40 |
| + RRF k=20 | 32 | 39 | 41 | 34 | 39 | 40 |

Differences of one or two questions are within noise.

### Design decisions

- **Chunks follow the document structure.** A heading path such as *Law > section > list lead-in* keeps list items meaningful on their own. The gain is largest when the context budget is small.
- **RRF k=20 instead of 60.** With k=60, a chunk ranked 50th in both branches outscores one ranked 1st in only one of them. A smaller constant fixes that ordering.
- **Same-law boost.** The top results vote for the laws they belong to, and other chunks from those laws move up. This helps when an answer is spread over several passages.
- **Larger Russian budget.** Qwen3 splits Russian text into more tokens, so an equal budget holds less of the rules.
- **Reranker off by default.** With 0.6B embeddings its dev gains were within noise, and it adds about 1.4–2 s per question. Next to the 4B model it peaks at 5.9 GB of VRAM; its effect on CER with 4B has not been measured.

Rejected ideas, significance tests and the full history are in the [experiment log](docs/experiments/cer-improvement.md) and the [summary of earlier experiments](docs/experiments-summary.md) (both in Russian).

### Reproduce

No API key is needed:

```powershell
uv run --no-sync python scripts/evaluate.py                  # dev split, default settings
uv run --no-sync python scripts/evaluate.py --budget 2800    # same budget for both languages
uv run --no-sync python scripts/evaluate.py --rerank
```

`evaluate.py` runs the same `RetrievalPipeline` as the chat. The stage comparison on the new questions comes from `scripts/experiments/e42_fresh.py`.

## How it works

```text
PDF (IFAB EN + RFS RU)
  └─► ingest ─► clean ─► chunk (by rule structure, up to 1000 chars + heading path, 843 chunks)
                            │
              ┌─────────────┴─────────────┐
              ▼                           ▼
   Qwen3-Embedding-4B (nf4)          BM25 Okapi
        (Qdrant Local)               (in-memory)
              └─────────────┬─────────────┘
                            ▼
          RRF (k=20) within one language + same-law boost
                            │
                            ▼  (optional, /rerank)
                   Qwen3-Reranker-0.6B
                            │
                            ▼
            Context packing (EN 2800 / RU 4400 tokens)
                            │
                            ▼
          Gemini → JSON {status, answer, citations}
```

Module-level details: [docs/architecture.md](docs/architecture.md) (in Russian).

## Quick start

You need **Python 3.13+**, [uv](https://docs.astral.sh/uv/) and a Google Gemini API key. The default setup expects Windows and an NVIDIA GPU (tested with 6 GB of VRAM).

```powershell
# 1. Dependencies (without a GPU, see below)
uv sync --locked --extra cuda

# 2. API key
Copy-Item .env.example .env   # then set GEMINI_API_KEY in .env

# 3. PDFs and model weights, about 8 GB (pinned revisions, PDFs checked by SHA-256)
uv run --no-sync python scripts/setup_data.py
uv run --no-sync python scripts/setup_data.py --reranker   # optional

# 4. Corpus and index (once)
uv run --no-sync football-rules ingest
uv run --no-sync football-rules clean
uv run --no-sync football-rules chunk
uv run --no-sync football-rules index
```

**Without a GPU**, install with `--extra cpu` and select the 0.6B embedding model before step 3. The variable applies to every command:

```powershell
$env:FOOTBALL_RULES_EMBEDDING = "0.6b"
```

Each embedding model has its own index, so run `football-rules index` once after switching. To switch for a single command, pass `--embedding 0.6b`.

PDFs and weights are not stored in Git; see [docs/ifab-sources.md](docs/ifab-sources.md).

## Chat

```powershell
uv run --no-sync football-rules
```

Models and the index load once per session. The language is detected from the question's alphabet, so you can mix English and Russian freely. The output looks like this:

```text
> Мяч частично над боковой линией. Он вне игры?
Ответ:
Нет. Мяч выходит из игры, только когда полностью пересёк линию...

Status: answered
Model: gemini-2.5-flash-lite
Sources (document:PDF page): ifab-2026-27-ru:103 (printed p. 101)
```

| Command | Action |
|---|---|
| `/sources`, `/s` | Show the context of the last answer; `[cited]` marks the cited fragments |
| `/save [note]` | Append the question, answer and sources to `tmp/saved-questions.jsonl` |
| `/model [name\|number]` | Show or change the Gemini model (`/model 2`) |
| `/lang [auto\|ru\|en]` | Fix the language instead of detecting it |
| `/rerank [on\|off]` | Toggle the reranker (loaded on first use) |
| `/settings` | Show current settings |
| `/help`, `/exit` | Help and exit |

`Ctrl+C` during generation cancels only the current question; `Ctrl+D` exits. Startup options: `football-rules chat --rerank --model gemini-3.8-flash --language en`.

## Single question

```powershell
uv run --no-sync football-rules ask "Can a player be offside from a throw-in?"
uv run --no-sync football-rules ask "The goalkeeper held the ball for nine seconds. What is awarded?" --sources
uv run --no-sync football-rules ask "Можно ли забить гол непосредственно с вбрасывания?" --json
```

Answer statuses:

- `answered`: supported by context fragments, cited as `document_id:pdf_page`.
- `needs_clarification`: the rule was found, but the described situation lacks a necessary fact.
- `insufficient_context`: the context does not support an answer. An empty context is rejected locally, without an API call.

## Docker (CPU)

The image uses the 0.6B model. PDFs, weights and the index are mounted from `data/`, so first complete steps 3 and 4 with `FOOTBALL_RULES_EMBEDDING=0.6b`.

```powershell
docker build -t football-rules-rag .
docker run --rm -it --env-file .env -v "${PWD}/data:/app/data" football-rules-rag
docker run --rm --env-file .env -v "${PWD}/data:/app/data" football-rules-rag ask "Can you score directly from a throw-in?"
```

## Project layout

```text
src/football_rules/
├── cli.py            # football-rules: chat (default), ask, ingest, clean, chunk, index, search
├── config.py         # Paths, defaults and per-language retrieval profiles
├── ingestion/        # PDF → pages → cleaning → structural chunks with provenance
├── retrieval/        # Embeddings + Qdrant, BM25, RRF, reranker, context packing, pipeline
├── generation/       # Gemini with a JSON schema and citation checks
├── app/              # AskSession, formatting, chat
└── evaluation/       # CER over text coordinates
scripts/
├── setup_data.py     # Download PDFs and pinned models
├── evaluate.py       # CER of the working configuration
├── validate_dataset.py
└── experiments/      # Code behind the experiment log
data/evaluation/        # 100 EN/RU scenarios (75 dev / 25 test) with evidence coordinates
data/evaluation-fresh/  # 50 new EN/RU questions
tests/                  # Unit tests: no PDFs, weights or API key needed
```

## Checks

```powershell
uv lock --check
uvx ruff check src scripts tests
uv run --no-sync python -m unittest discover -s tests
uv run --no-sync python scripts/validate_dataset.py
```

## Limitations

- Only the text of the **2026/27** edition is used; diagrams and images in the PDFs are ignored.
- Both question sets were written by an AI assistant and have not been reviewed by a referee. The new questions cover only Laws 1–17 and were written by the same assistant that worked on the pipeline.
- CER does not measure answer correctness. Gemini's answers have not been re-evaluated since the retrieval changes.
- The held-out test split was run on earlier 0.6B versions, not on the current default. Those results are in the experiment log.
- The IFAB and RFS PDFs are protected by their publishers' copyright and are not part of this repository. The code is released under the [MIT license](LICENSE).
