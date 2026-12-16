# Football Rules RAG

Двуязычный (RU/EN) RAG-ассистент по официальным правилам **IFAB Laws of the Game 2026/27**: спрашиваешь в терминале, получаешь ответ Gemini со ссылками на страницы PDF.

> **Учебный проект.** Код написан AI-агентом: я собрал проект, чтобы посмотреть устройство RAG-системы изнутри. Моя основная специализация — классический ML на табличных данных.

## Как это работает

```text
PDF (IFAB EN + РФС RU)
  └─► ingest ─► clean ─► chunk (1000 символов, overlap 150, 773 чанка)
                            │
              ┌─────────────┴─────────────┐
              ▼                           ▼
     Qwen3-Embedding-0.6B            BM25 Okapi
       (Qdrant Local)               (in-memory)
              └─────────────┬─────────────┘
                            ▼
            Reciprocal Rank Fusion (RRF60, по 50 кандидатов)
                            │
                            ▼  (опционально, /rerank)
                   Qwen3-Reranker-0.6B
                            │
                            ▼
              Context packing (2048 токенов)
                            │
                            ▼
         Gemini → JSON {status, answer, citations}
```

Подробнее о модулях: [docs/architecture.md](docs/architecture.md).

## Быстрый старт

Нужны **Python 3.13+**, [uv](https://docs.astral.sh/uv/) и ключ Google Gemini API.

```powershell
# 1. Зависимости (CPU; для NVIDIA GPU на Windows: --extra cuda)
uv sync --locked --extra cpu

# 2. Ключ API
Copy-Item .env.example .env   # затем впиши GEMINI_API_KEY в .env

# 3. PDF и веса моделей (проверка SHA-256 и pinned-ревизий)
uv run --no-sync python scripts/setup_data.py
uv run --no-sync python scripts/setup_data.py --reranker   # опционально

# 4. Корпус и индекс (один раз)
uv run --no-sync football-rules ingest
uv run --no-sync football-rules clean
uv run --no-sync football-rules chunk
uv run --no-sync football-rules index
```

PDF и веса не хранятся в Git: см. [docs/ifab-sources.md](docs/ifab-sources.md). Устройство по умолчанию `--device auto` (CUDA, если есть, иначе CPU).

## Чат

```powershell
uv run --no-sync football-rules
```

Команда без аргументов открывает чат. Модели и индекс загружаются один раз, дальше просто пишешь вопросы. Язык определяется по алфавиту вопроса, так что русский и английский можно смешивать без переключений. Примерно так выглядит ответ:

```text
> Мяч частично над боковой линией. Он вне игры?
Ответ:
Нет. Мяч выходит из игры, только когда полностью пересёк линию...

Status: answered
Model: gemini-2.5-flash-lite
Sources (document:PDF page): ifab-2026-27-ru:103 (printed p. 101)
```

| Команда | Что делает |
|---|---|
| `/sources`, `/s` | Фрагменты контекста последнего ответа, `[cited]` отмечает процитированные |
| `/save [заметка]` | Дописать вопрос, ответ и источники в `tmp/saved-questions.jsonl` |
| `/model [имя\|номер]` | Показать или сменить модель Gemini (`/model 2`) |
| `/lang [auto\|ru\|en]` | Зафиксировать язык вместо автоопределения |
| `/rerank [on\|off]` | Включить reranker (модель загружается при первом включении) |
| `/settings` | Текущие настройки |
| `/help`, `/exit` | Справка и выход (работают и русские `/помощь`, `/выход`) |

`Ctrl+C` во время генерации отменяет только текущий вопрос, `Ctrl+D` выходит. На Linux/macOS работают стрелки и история ввода между сессиями (`tmp/chat-history`).

Параметры запуска: `football-rules chat --rerank --model gemini-3.8-flash --language en --device cpu`.

## Один вопрос

```powershell
uv run --no-sync football-rules ask "Можно ли забить гол непосредственно с вбрасывания?"
uv run --no-sync football-rules ask "Вратарь держал мяч девять секунд. Что назначить?" --sources
uv run --no-sync football-rules ask "Can a player be offside from a throw-in?" --json
```

Статусы ответа:
- `answered` — ответ подтверждён фрагментами контекста со ссылками `document_id:pdf_page`;
- `needs_clarification` — правило найдено, но в описании эпизода не хватает фактов;
- `insufficient_context` — в контексте нет оснований (пустой контекст отсекается локально, без вызова API).

## Docker (CPU)

Образ не содержит PDF и весов, они монтируются из `data/`:

```powershell
docker build -t football-rules-rag .
docker run --rm -it --env-file .env -v "${PWD}/data:/app/data" football-rules-rag
docker run --rm --env-file .env -v "${PWD}/data:/app/data" football-rules-rag ask "Можно ли забить гол с вбрасывания?"
```

## Качество

Метрика **Complete Evidence Rate (CER)**: доля вопросов, для которых собранный контекст покрывает ≥80% текста каждого нужного фрагмента правил. Датасет: 71 dev-ситуация, 142 вопроса RU/EN, бюджет 2048 токенов.

| Конфигурация | CER RU | CER EN |
|---|---:|---:|
| Dense `BAAI/bge-m3` (исторический baseline) | 56.34% | 69.01% |
| BM25 Okapi | 59.15% | 70.42% |
| **Qwen3-0.6B + BM25 + RRF60 (default)** | **66.20%** | **76.06%** |
| То же + Qwen3-Reranker-0.6B (`/rerank`) | 70.42% | 77.46% |

Как получены эти числа и что ещё пробовали (query rewriting, stemming, learned sparse, сравнение промптов и моделей Gemini): [docs/experiments-summary.md](docs/experiments-summary.md). Код всех экспериментов лежит в git-истории (тег `archive/research-experiments`).

Перемерить текущую конфигурацию (без вызовов Gemini, ключ не нужен):

```powershell
uv run --no-sync python scripts/evaluate.py            # dev
uv run --no-sync python scripts/evaluate.py --rerank
```

`evaluate.py` гоняет тот же `RetrievalPipeline`, что и чат, и считает бюджет контекста токенизатором Qwen. В исследовательских прогонах бюджет считался токенизатором BGE, поэтому значения могут немного отличаться от таблицы. Test-сплит (25 ситуаций) не использовался при выборе конфигурации: `--split test` стоит запускать только для финальной проверки.

## Структура

```text
src/football_rules/
├── cli.py            # football-rules: chat (по умолчанию), ask, ingest, clean, chunk, index, search
├── config.py         # Пути и параметры по умолчанию
├── ingestion/        # PDF → страницы → очистка → чанки с provenance
├── retrieval/        # Qwen3 + Qdrant, BM25, RRF, reranker, упаковка контекста, pipeline.py
├── generation/       # Gemini с JSON-схемой и проверкой ссылок
├── app/              # AskSession, форматирование, чат
└── evaluation/       # CER по координатам текста
scripts/
├── setup_data.py     # Скачать PDF и pinned-модели
├── evaluate.py       # CER рабочей конфигурации
└── validate_dataset.py
data/evaluation/      # 100 RU/EN сценариев (75 dev / 25 test) и evidence-координаты
tests/                # Unit-тесты: без PDF, весов и API-ключа
```

## Проверки

```powershell
uv lock --check
uvx ruff check src scripts tests
uv run --no-sync python -m unittest discover -s tests
uv run --no-sync python scripts/validate_dataset.py
```

## Ограничения

- Только текст редакции **IFAB 2026/27**: картинки и схемы из PDF не используются.
- Оценочный датасет составлен и сверен с PDF AI-ассистентом; экспертной проверки арбитром не было.
- PDF правил IFAB/РФС защищены авторским правом издателей и не входят в репозиторий. Код распространяется по лицензии [MIT](LICENSE).
