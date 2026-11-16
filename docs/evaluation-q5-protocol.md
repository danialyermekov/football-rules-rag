# Q5 — пилот whole-answer judge

Протокол до вызовов, `experiment/q5-whole-answer-judge`. Это **реальный LLM judge**, не очередная проверка формата. Исследовательский оценщик для сохранённых ответов; не training, не новая генерация и не независимая экспертная оценка. Defaults/Ragas/gold/test не менять.

## Гипотеза и критерии

Судья получает QUESTION, весь исходный ANSWER (Q4 envelope), ordered CONTEXT с источниками и reference/rubric Q1. В отличие от claim-level decomposition, он не перефразирует ответ перед проверкой. Эпизодические факты берёт из QUESTION, футбольные нормы из CONTEXT; reference/rubric — ориентир, не безошибочный или исчерпывающий источник правил. Три раздельных критерия — как в Q1:

1. `decision_correct`: основной исход следует из вопроса и предоставленных правил; обоснованный отказ допустим.
2. `required_consequences_complete`: названы существенные применимые последствия; не требовать выдумывания при недостаточном источнике.
3. `claims_grounded`: существенные утверждения поддержаны CONTEXT плюс фактами QUESTION; условие не превращать в факт.

Каждый verdict строго `yes/no/unknown` с rationale; `unknown` сохранять отдельно, не превращать в pass/fail. Если случай неприменим или данных недостаточно — unknown. Никакого общего score и сопоставления разных конструктов как идентичных: Faithfulness измеряет поддержку claims, FC — совпадение с кратким reference; они не измеряют полноту решения.

Проверен каталог MLflow: generic `Correctness`/`Completeness` используют inputs/outputs, а `RetrievalGroundedness` требует RETRIEVER span. Здесь семантические критерии зависят от явного разграничения QUESTION vs supplied CONTEXT и неполного reference. Кодовые exact/regex checks не решают семантику; generic built-ins не задают эту специфическую политику и их пороги не откалиброваны. Поэтому фиксированный source-controlled @scorer/native evaluate для согласия с существующими Q1 labels плюс модельная оценка в traced predict; это пилот, не утверждение превосходства над built-ins.

## Выборка без подгонки

Источник Q1 `0efab3b7199845e9b4ba2942399f106c` FINISHED и его48 frozen dev snapshots, с проверкой source hashes/оригинальных fingerprints. Исключить целиком сценарии, встречавшиеся в Q4: FR005/FR009/FR019/FR065/FR094/FR095. Из оставшихся scenario IDs отсортировать по SHA256(`q5-seed-20261101:` + scenario ID) и взять первые8; внутри каждого выбрать минимальный SHA256(`q5-seed-20261101:` + snapshot fingerprint). Всего8 различных ситуаций, без подбора по scores/labels и без зависимых вариантов в пилоте. Это ранее изученный dev, не независимый holdout; calibration/validation и обучение не выполняются. Никакой перенастройки prompt после smoke и выборочного повтора успешных ответов.

Q1 Phase A primary reviewer: Q001–016 reviewer1, Q017–032 reviewer2, Q033–048 reviewer3. Для общих кейсов сохранить все мнения отдельно, не усреднять молча; спорность и null указать. Q1 labels — **AI ориентир, не expert gold**. Новая модель и Q1 reviewers не гарантированно независимы, их agreement не accuracy. Раскрывать labels только scorer/анализу, не predict/judge. По каждому критерию: распределения yes/no/unknown модели и Q1 true/false/null, совпадение только на парных non-null с числителем и знаменателем, перечень расхождений и все неизвестные. Показать старые Faithfulness/FC рядом на тех же случаях без преобразования их в accuracy и без сравнения «до/после» для разных задач.

## Модель, бюджет, воспроизводимость

Gemini `gemini-2.5-flash-lite`, temp0, output2048, один вызов на случай, no hidden retries (`attempts=1`), JSON schema. Smoke первые3 из8; сохранить ответы и переиспользовать строго по fingerprint запроса в полном запуске; максимум8 запросов на все фазы. Не повторять failed call без отдельного решения. Deadline запроса60s, smoke240s/full400s. Provider retries disabled; не включать embeddings/поиск/генерацию ответов.

Локальный потолок $0.05, existing `ApiBudget`, reserve до отправки с консервативными bytes+4096 и output2048, failed reservations сохраняются; ledger и реальные usage сохранить. Google [Standard pricing](https://ai.google.dev/gemini-api/docs/pricing), просмотрено 31.10.2026: $0.10/1M input и $0.40/1M output включая thinking. Estimate ≠ биллинг; баланс не проверен. Только вопрос, ответ и предоставленные excerpts/rubric уходят Google. Free tier может использовать content для улучшения продуктов; paid tier по документации не использует.

До любого paid call зафиксировать source hashes/selection/protocol/code в Git. Snapshot answers неизменны. Native MLflow datasets (discover/reuse/create, `to_df`, copy on merge), `mlflow.genai.evaluate`, три direct source-controlled deterministic scorers сравнения с Q1; persistent registration не включать из-за локальной security policy. Scorers для неизвестного не добавляют фиктивный bool; числа применимости и null отдельно. Trace CHAIN+LLM, без API key; свежий smoke trace с разовым readback≤60s до full. Сохранить MLflow results, raw responses, evidence rationales, ledgers, hashes, source/version и exact input fingerprint. Smoke валиден только если все3 ответа/схемы и trace readback успешны; иначе остановиться и не расходовать budget на full. Full только matching smoke. Если доступа к provider нет — сообщить ошибку, не подменять выдуманным результатом.

## Решение

Показать результаты per criterion и case, включая non-applicable/unknown, проверку citations/логики disagreement без претензии на статистическую значимость. Не менять production scorer по результатам8 ранее изученных сценариев. Для следующей стадии нужны независимые expert labels и новый scenario-disjoint validation set; до этого назвать judge экспериментальным.
