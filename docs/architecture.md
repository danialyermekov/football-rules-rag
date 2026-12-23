# Архитектура Football Rules RAG

Этот документ объясняет, как устроен RAG-пайплайн в проекте — от исходного PDF до ответа с указанием страниц.

## Общая схема

```text
IFAB / RFS PDF (2026/27, EN + RU)
   │
   ▼  [ingestion/pdf.py]        постраничное извлечение текста (pypdf) + SHA-256 проверка
pages.jsonl
   │
   ▼  [ingestion/cleaning.py]   удаление колонтитулов/номеров страниц, склейка переносов
cleaned-pages.jsonl
   │
   ▼  [ingestion/chunking.py]   структурные чанки (structure.py): правило > раздел > пункты, до 1000 символов, с provenance
chunks.jsonl (843 чанка: 419 EN + 424 RU)
   │
   ├─────────────────────────────────────────┐
   ▼                                         ▼
[retrieval/embeddings.py + store.py]    [retrieval/bm25.py]
Dense: Qwen3-Embedding-4B (nf4) -> Qdrant   Lexical: BM25 Okapi (k1=1.2, b=0.75)
   │                                         │
   └─────────────────┬───────────────────────┘
                     ▼
            [retrieval/hybrid.py]
            RRF (k=20) по всему корпусу языка + добавка чанкам того же правила (top-80)
                     │
                     ▼  (опционально --rerank)
            [retrieval/reranking.py]
            CrossEncoderReranker (Qwen3-Reranker-0.6B)
                     │
                     ▼
            [retrieval/context.py]
            pack_context: сборка целых чанков в бюджет языка: RU 4400, EN 2800 (токенизатор Qwen)
                     │
                     ▼
            [generation/gemini.py]
            Gemini + SYSTEM_PROMPT -> JSON {status, answer, citations}
                     │
                     ▼
            [app/service.py, app/chat.py, cli.py]
            AskSession + CLI: `chat` (по умолчанию) и `ask`
```

## Слои и модули (`src/football_rules/`)

| Слой | Файлы | За что отвечает |
|---|---|---|
| Конфигурация и I/O | `config.py`, `io.py`, `cli.py` | Пути, параметры по умолчанию, атомарная запись JSONL, CLI-команды |
| Ingestion | `ingestion/pdf.py`, `cleaning.py`, `chunking.py` | Чтение PDF по манифесту, очистка страниц с сохранением координат исходного текста, чанкинг |
| Retrieval | `retrieval/model_utils.py`, `embeddings.py`, `store.py`, `bm25.py`, `hybrid.py`, `reranking.py`, `context.py`, `pipeline.py` | Выбор устройства, Qwen3-эмбеддинги, Qdrant Local, BM25, RRF-слияние, опциональный reranker, упаковка контекста. `RetrievalPipeline` собирает их в один путь, общий для чата и оценки |
| Generation | `generation/gemini.py` | Запрос к Gemini с JSON-схемой (`answered`, `insufficient_context`, `needs_clarification`), защита от пустого контекста и валидация `citations` |
| App | `app/service.py`, `app/formatter.py`, `app/chat.py` | `AskSession` (retrieval + Gemini, автоопределение языка), форматирование и сохранение ответов, интерактивный чат |
| Evaluation | `evaluation/evidence.py`, `scripts/evaluate.py` | Complete Evidence Rate (CER) по координатам исходного текста для рабочей конфигурации |

## Ключевые инженерные решения

1. **Провенанс на уровне символов (provenance).** Каждый чанк хранит `document_id`, `pdf_page`, `printed_page` и `source_spans` в исходной странице. Это позволяет считать покрытие правил независимо от выбранного размера чанка и проверять, что LLM сослалась на реально переданные страницы.
2. **Оценка поиска через Complete Evidence Rate (CER).** Вместо жёсткой привязки к ID старых чанков оценка проверяет, покрывает ли собранный контекст ≥80% непробельных символов каждого необходимого фрагмента правила.
3. **Защита от галлюцинаций на уровне кода.**
   - При пустом контексте `generate_answer` возвращает `insufficient_context` локально, без вызова API.
   - `valid_citations` проверяет, что все ссылки (`document_id:pdf_page`) уникальны и действительно присутствовали в переданном контексте.
4. **Один путь для продукта и оценки.** `chat`, `ask` и `scripts/evaluate.py` используют один и тот же `RetrievalPipeline` (`HybridRetriever` → опционально `CrossEncoderReranker` → `pack_context`), поэтому метрики относятся ровно к тому, что видит пользователь.
5. **Только выигравшая конфигурация в коде.** Альтернативные эмбеддеры (BGE-M3, multilingual-E5), stemming, learned sparse, query rewriting, MLflow/Ragas-контур и прочие эксперименты удалены из `main`; они доступны в git-истории (тег `archive/research-experiments`), итоги в [experiments-summary.md](experiments-summary.md).
