# Summary of early experiments (E0–E25, G0–G13, Q1–Q4)

This document covers the work done before the structural chunking and per-language settings. Later experiments (E30 onwards) and the current configuration are in [experiments/cer-improvement.md](experiments/cer-improvement.md).

All research cycles used the dev part of the synthetic dataset (**75 dev / 25 test scenarios**; retrieval used **71 dev scenarios = 142 RU/EN questions** with required evidence). The test split (`25` scenarios) was not used in the experiments described here. It was run later, as recorded in the E30+ log.

The full raw logs, protocols and experiment scripts are kept in the Git history: the tag `archive/research-experiments` points to the last research commit, [`881b6f2`](https://github.com/danialyermekov/football-rules-rag/tree/881b6f233a3c8ba5bc62a21f30feb3d50549af0a).

---

## 1. Retrieval (`E0`–`E25`)

The main metric is **Complete Evidence Rate (CER)** with a pool of `50` candidates and a context budget of `2048` tokens.

| Run | Configuration | CER RU / EN | Evidence Recall RU / EN | Decision |
|---|---|---:|---:|---|
| **E0** | `BAAI/bge-m3` Dense, 1000/150 chunks | 56.34% / 69.01% | 57.51% / 73.24% | v2 starting point |
| **E1** | BM25 Okapi (`k1=1.2`, `b=0.75`) | 59.15% / 70.42% | 62.68% / 75.59% | Strong lexical baseline |
| **E2** | Hybrid: BGE Dense + BM25 → RRF60 | 63.38% / 69.01% | 66.43% / 74.18% | Confirmed that hybrid helps on RU |
| **E3–E4b** | BGE cross-encoder over Dense20 / RRF20 / RRF50 | up to 67.61% / 76.06% | up to 72.77% / 80.05% | Useful, but with noticeable latency |
| **E5–E7** | `600/150`, `1600/150`, `1000/0` chunks (Dense) | 54.93–63.38% / 66.20–69.01% | — | No gain across both languages; kept `1000/150` |
| **E9** | `Qwen3-Embedding-0.6B` Dense | 56.34% / 71.83% | 60.80% / 77.00% | Faster, and more accurate on EN |
| **E10** | **Qwen3 Dense50 + BM2550 → RRF60** | **66.20% / 76.06%** | **69.72% / 80.52%** | **Adopted as the fast working default** |
| **E12** | `multilingual-e5-large` Dense | 56.34% / 63.38% | 58.69% / 66.20% | Rejected (worse than the control) |
| **E13–E14** | Priority for neighbouring chunks / list continuations | 64.79–70.42% / 74.65–80.28% | — | Mixed effect across languages; rejected |
| **E15** | **E10 + `Qwen3-Reranker-0.6B`** | **70.42% / 77.46%** | **73.00% / 82.86%** | **Quality candidate** (`--rerank` in the CLI, p50 +3.7–5.1 s) |
| **E16** | Qwen Dense + BGE-M3 learned sparse → RRF60 | 60.56% / 70.42% | 64.55% / 75.59% | Rejected (worse than BM25) |
| **E17** | Qwen Dense + BM25 with Snowball stemming | 60.56% / 77.46% | 64.32% / 81.92% | Rejected (drop on RU) |
| **E18** | Rank fusion of E10 + Qwen reranker | 69.01% / 76.06% | 73.47% / 81.92% | Rejected (below E15) |
| **E19–E20** | Query rewriting / extractive phrases (Gemini) | 66.20–67.61% / 74.65–80.28% | — | Rejected (semantic drift in E19) |
| **E21–E25** | Local context packing (predecessor/anchor/successor, compaction, full-union rerank) | up to 77.46% / 85.92% | up to 81.46% / 88.50% | Offline research runs; did not change the CLI default |

---

## 2. Generation and evaluation quality (`G0`–`G13`, `Q1`–`Q4`)

| Cycle | What was tested | Main finding |
|---|---|---|
| **G0–G2** | Base `SYSTEM_PROMPT`, empty/irrelevant context, strict prompt | Found a risk of answers "from memory" when the context is empty; added the local `guard_empty_context`. The stricter prompt caused regressions and was not adopted. |
| **G3–G4** | Four Ragas metrics; constrained citation choice (`S1`, `S2`) | A constrained ID format improved citation syntax but made the meaning worse in some cases; kept the original `document_id:pdf_page` format. |
| **G5–G8** | E10 vs E15; focused prompt; sufficient contexts; evidence-check schema | A more complete context (E15 / sufficient) raises Factual Correctness (e.g. `0.6800 → 0.7475` RU) but does not remove errors in applying rules to facts. The focused and evidence-check schemas were rejected. |
| **G9–G13** | Comparison of `gemini-2.5-flash-lite`, `gemini-3.8-flash` and `gemini-4-argon` | `gemini-3.8-flash` stays within the sources better on control cases; `gemini-4-argon` costs ~3.1 times more without a consistent advantage. The default stayed `gemini-2.5-flash-lite`. |
| **Q1–Q4** | Manual audit of 48 answers, alternative evidence, answer integrity check | Showed the limits of an automatic LLM judge (how Ragas Faithfulness splits conditions, and short references in Factual Correctness). Independent expert calibration is needed before a final test run. |

---

## 3. Budget calibration and Russian morphology in BM25 (Qwen3 tokenizer)

After `BAAI/bge-m3` was removed, `pack_context` began counting the context budget with the `Qwen/Qwen3-Embedding-0.6B` tokenizer. On the `chunks.jsonl` corpus of that time (773 chunks: 389 RU / 384 EN), the Qwen3 tokenizer splits Russian text `1.346×` finer than BGE-M3 (`215.3` vs `160.0` tokens per chunk) and is slightly more compact on English (`131.4` vs `146.6`, `0.896×`). With the old limit of `2048`, the RU context therefore held `7.85` chunks instead of `10.10`, and CER on RU fell from `66.20%` to `59.15%`.

### 3.1. Context budget of `2800` Qwen3 tokens

Without a search on `dev`, the budget was set to the nearest round equivalent of the former `2048` BGE tokens for RU (`2048 × 1.346 ≈ 2756 → 2800`). This also enlarged the English context, so the configuration was recorded separately:

| Configuration (Qwen3 + BM25 + RRF60) | Budget (tokenizer) | CER RU / EN | Evidence Recall RU / EN | Evidence Coverage RU / EN | Mean context RU / EN | Decision |
|---|---|---:|---:|---:|---:|---|
| E10 (historical protocol) | 2048 (BGE-M3) | 66.20% / 76.06% | 69.72% / 80.52% | — | 10.10 / 10.45 chunks | Historical reference |
| Before the budget change | 2048 (Qwen3) | 59.15% / 76.06% | 62.68% / 79.81% | 67.48% / 84.40% | 2015.2 tok. (7.85 chunks) / 2028.7 tok. (11.11 chunks) | Too little RU context because of the tokenizer |
| **After the budget change** | **2800 (Qwen3)** | **67.61% / 78.87%** | **71.83% / 84.04%** | **76.54% / 89.89%** | **2765.0 tok. (10.55 chunks) / 2782.9 tok. (15.06 chunks)** | **Adopted as the default at that time** |
| Same + `Qwen3-Reranker-0.6B` (`--rerank`) | 2800 (Qwen3) | 69.01% / 85.92% | 72.30% / 90.38% | 78.42% / 93.71% | 2769.8 tok. (10.82 chunks) / 2781.3 tok. (15.80 chunks) | Strong gain on EN (`+5` questions), mean time `7.19 / 5.09 s` |

### 3.2. Russian lemmatisation (`pymorphy3`) and stop words in BM25

These were tested on `dev` against the control (`2048` Qwen3 tokens). The English branch of `tokenize` and the rest of the pipeline did not change (0 differences in `chunk_ids` on EN). The stop-word variant used the standard Snowball list (148 words, lemmatised with the same `pymorphy3`), excluding the negations `не` (not), `нет` (no) and `без` (without), which change the meaning of the rules.

| Run (BM25 RU) | CER RU / EN | Evidence Recall RU / EN | Evidence Coverage RU / EN | RU changes vs control | Decision |
|---|---:|---:|---:|---|---|
| Control (no lemmatisation) | 59.15% / 76.06% | 62.68% / 79.81% | 67.48% / 84.40% | — | Kept |
| `pymorphy3` (RU lemmatisation) | 59.15% / 76.06% | 61.50% / 79.81% | 68.77% / 84.40% | +4 (`FR001`, `FR023`, `FR037`, `FR077`), −4 (`FR046`, `FR080`, `FR089`, `FR093`) | Rejected (no effect on CER) |
| `pymorphy3` + Snowball stop words (without `не`/`нет`/`без`) | 56.34% / 76.06% | 57.98% / 79.81% | 65.18% / 84.40% | +4 (the same), −6 (`FR019`, `FR064`, `FR078` added; `FR093` fixed) | Rejected (2 questions worse) |

**Conclusion:** on a compact normative corpus (389 RU chunks), lemmatisation rescues cases with different inflections of rare terms (`аксессуар/опасный/заклеить`, `переноситься/серия`, `метр/соперник`). At the same time it dilutes the IDF of specific word forms (`собственные`, `углового`, `рукой`, `своей`, `мячу`) and promotes competitors that share common lemmas (`бить`, `двигаться`, `коснуться`). Stop words additionally remove function words that matter in the rules (`у`, `один`, `сам`, `кто`, `еще`), which hurts ranking.

### 3.3. BM25 hyperparameter grid (`k1`, `b`)

Twelve predefined combinations, `k1 ∈ {0.9, 1.2, 1.5, 2.0}` × `b ∈ {0.3, 0.5, 0.75}`, were tested on `dev` with the budget of `2800` Qwen3 tokens (BM25 alone and the full RRF60 hybrid). Selection rule: a gain of 1–2 questions counts as noise, and the defaults `k1=1.2, b=0.75` stay.

- **Control (`k1=1.2, b=0.75`):** BM25: RU `60.56% (43/71)`, EN `74.65% (53/71)`; Hybrid: RU `67.61% (48/71)`, EN `78.87% (56/71)`.
- **Spread over the whole grid:**
  - BM25 alone: RU `59.15–63.38%` (`42–45/71`, max `+2`), EN `74.65–77.46%` (`53–55/71`, max `+2`); best point `k1=1.5, b=0.30` (`45/71` RU, `55/71` EN).
  - Full hybrid: RU `66.20–69.01%` (`47–49/71`, max `+1`), EN `77.46–78.87%` (`55–56/71`, max `0`); best point `k1=0.9, b=0.50` (`49/71` RU, `56/71` EN, `+1` question out of 142 in total). With `k1=1.5, b=0.30` the hybrid gives `49/71` RU (`+1`) and `55/71` EN (`−1`).
- **Decision:** rejected (all differences are within the noise of ≤1–2 questions); the code keeps the standard `k1=1.2, b=0.75`.

---

## Working stack at the end of this stage

This is the baseline that the E30+ experiments start from, not the current configuration.

- **Chunking:** `1000` characters, overlap `150`, no crossing of page boundaries.
- **Retrieval:** Hybrid `Qwen3-Embedding-0.6B` + `BM25` → `RRF60` (`k=50` per branch) → `pack_context` (`2800` Qwen3 tokens).
- **Reranking (optional, `--rerank`):** `Qwen3-Reranker-0.6B` over the hybrid candidates.
- **Generation:** `gemini-2.5-flash-lite` (`gemini-3.8-flash` and `gemini-4-argon` also available), structured JSON output, local refusal on empty context and a `valid_citations` post-check.
