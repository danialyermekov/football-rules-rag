# Football Rules RAG

Двуязычный (RU/EN) RAG-ассистент по официальным правилам **IFAB Laws of the Game 2026/27**: спрашиваешь в терминале, получаешь ответ Gemini со ссылками на страницы PDF.

> Учебный проект по устройству RAG-систем.

## Как это работает

```text
PDF (IFAB EN + РФС RU)
  └─► ingest ─► clean ─► chunk (по структуре правил, до 1000 символов + заголовок, 843 чанка)
                            │
              ┌─────────────┴─────────────┐
              ▼                           ▼
    Qwen3-Embedding-4B (nf4)         BM25 Okapi
       (Qdrant Local)               (in-memory)
              └─────────────┬─────────────┘
                            ▼
            RRF (k=20) по корпусу языка + добавка чанкам того же правила
                            │
                            ▼  (опционально, /rerank)
                   Qwen3-Reranker-0.6B
                            │
                            ▼
              Context packing (RU 4400 / EN 2800 токенов)
                            │
                            ▼
         Gemini → JSON {status, answer, citations}
```

Подробнее о модулях: [docs/architecture.md](docs/architecture.md).

## Быстрый старт

Нужны **Python 3.13+**, [uv](https://docs.astral.sh/uv/) и ключ Google Gemini API.

```powershell
# 1. Зависимости (NVIDIA GPU на Windows; без GPU см. ниже)
uv sync --locked --extra cuda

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

Эмбеддинги по умолчанию: `Qwen3-Embedding-4B` в 4-bit (загрузка около 8 ГБ, проверено на RTX 3060 6 ГБ). **Без GPU** нужна лёгкая модель: поставьте `--extra cpu` и до шага 3 задайте переменную, она действует на все команды:

```powershell
$env:FOOTBALL_RULES_EMBEDDING = "0.6b"
```

У каждой модели свой индекс: после переключения один раз выполните `football-rules index`. Разово модель выбирает флаг `--embedding 0.6b`.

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

В образе по умолчанию модель 0.6B, индекс для неё: `football-rules index --embedding 0.6b`.

Образ не содержит PDF и весов, они монтируются из `data/`:

```powershell
docker build -t football-rules-rag .
docker run --rm -it --env-file .env -v "${PWD}/data:/app/data" football-rules-rag
docker run --rm --env-file .env -v "${PWD}/data:/app/data" football-rules-rag ask "Можно ли забить гол с вбрасывания?"
```

## Качество

Метрика **Complete Evidence Rate (CER)**: доля вопросов, для которых собранный контекст покрывает ≥80% текста каждого нужного фрагмента правил. Датасет: 71 dev-ситуация, 142 вопроса RU/EN.

### Структурные чанки и раздельные настройки RU/EN (эта ветка)

CER при равном бюджете 2800 токенов, без reranker; подробности и ограничения в
[журнале экспериментов](docs/experiments/cer-improvement.md):

| Пайплайн | dev RU | dev EN | test RU | test EN |
|---|---:|---:|---:|---:|
| прежний `main` | 67.61% (48/71) | 78.87% (56/71) | 65.22% (15/23) | 78.26% (18/23) |
| **новый** | **84.51% (60/71)** | **94.37% (67/71)** | **69.57% (16/23)** | **91.30% (21/23)** |

На 50 новых вопросах, написанных до запуска поиска, прирост меньше: RU 68% → 80%,
EN 74% → 82% (бюджет 2800); с `--embedding 4b` 84% / 88%.

### Прежняя конфигурация в `main` (токенизатор Qwen3, бюджет 2800 токенов)

| Конфигурация | Бюджет (токенизатор) | CER RU | CER EN | Средний контекст RU / EN |
|---|---|---:|---:|---:|
| Qwen3-0.6B + BM25 + RRF60 (контроль на Qwen3) | 2048 (Qwen3) | 59.15% (42/71) | 76.06% (54/71) | 2015.2 ток. (7.85 ч.) / 2028.7 ток. (11.11 ч.) |
| **Qwen3-0.6B + BM25 + RRF60 (default)** | **2800 (Qwen3)** | **67.61% (48/71)** | **78.87% (56/71)** | **2765.0 ток. (10.55 ч.) / 2782.9 ток. (15.06 ч.)** |
| То же + Qwen3-Reranker-0.6B (`/rerank`) | 2800 (Qwen3) | 69.01% (49/71) | 85.92% (61/71) | 2769.8 ток. (10.82 ч.) / 2781.3 ток. (15.80 ч.) |

Бюджет `2800` токенов Qwen3 выбран как ближайший круглый эквивалент прежних `2048` токенов BGE-M3 для русского текста (токенизатор Qwen3 дробит RU в `1.346×` мельче: `2048 × 1.346 ≈ 2756`). Увеличение бюджета расширило и английский контекст (`11.11 → 15.06` чанка).

### Историческое сравнение методов (исследовательские прогоны, бюджет 2048 токенов BGE-M3)

| Конфигурация | CER RU | CER EN |
|---|---:|---:|
| Dense `BAAI/bge-m3` (исторический baseline) | 56.34% | 69.01% |
| BM25 Okapi | 59.15% | 70.42% |
| Qwen3-0.6B + BM25 + RRF60 (E10) | 66.20% | 76.06% |
| То же + Qwen3-Reranker-0.6B (`/rerank`, E15) | 70.42% | 77.46% |

Как получены эти числа и что ещё пробовали (query rewriting, stemming, русская лемматизация `pymorphy3` и стоп-слова, learned sparse, сравнение промптов и моделей Gemini): [docs/experiments-summary.md](docs/experiments-summary.md). Код ранних экспериментов лежит в git-истории (тег `archive/research-experiments`).

Перемерить текущую конфигурацию (без вызовов Gemini, ключ не нужен):

```powershell
uv run --no-sync python scripts/evaluate.py            # dev
uv run --no-sync python scripts/evaluate.py --rerank
```

`evaluate.py` гоняет тот же `RetrievalPipeline`, что и чат, с бюджетом языка из `config.py` (`--budget 2800` задаёт общий). Test-сплит (25 ситуаций) запускался на четырёх готовых конфигурациях (см. журнал экспериментов), но не использовался при выборе конфигурации: `--split test` стоит запускать только для финальной проверки.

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
