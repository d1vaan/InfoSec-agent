# 08. Доска задач

Статусы: `todo` → `in_progress` → `review` → `done`. Один владелец на задачу.
Задача берётся только если выполнено Definition of Ready (см. `AGENTS.md`).

## Прогресс

| Дата | Задача | Статус | Чем подтверждено |
|---|---|---|---|
| 2026-12-09 | T-01 | done | `make test` — 19 passed; `make lint` — чисто |
| 2026-12-09 | T-13 | done | `rules/compile.py`; 11 тестов, включая 4 случая из `docs/04` |
| 2026-12-09 | T-02 | done | `agent/llm/client.py`, `cache.py`; `make test` — 76 passed |
| 2026-12-09 | T-08 | done | `agent/ingest.py`, фикстура `data/scenarios/S9`; 4 формата, инвариант смещений; `make test` — 94 passed |
| 2026-12-09 | T-09 | done | `agent/extract.py`, промпты и фикстура `extract-v1`; валидация, 1 retry, `ExtractionError` |
| 2026-12-09 | T-10 | done | `check_quotes`: цитата вне чанка → `AMBIGUOUS` + warning; `make test` — 121 passed |
| 2026-12-09 | T-12 | done | `agent/resolve.py`, `data/aliases.yaml`, второй чанк `doc:registry#c01`; авто-ID, конфликты атрибутов, `unsupported_type`; `make test` — 147 passed |
| 2026-12-09 | T-11 | done | `agent/graph.py`: сущности и связи → тройки + `stmt:<hash16>` с провенансом; S9 → 42 тройки, 3 утверждения, SHACL conforms; `make test` — 169 passed |
| 2026-12-09 | T-05 | done | `agent/validate.py`: SHACL с онтологией отдельным графом, разбор отчёта, карантин узлов и утверждений; `sh:severity` перенесён на форму (ADR-0005); `make test` — 198 passed |
| 2026-12-09 | T-14 | done | `agent/assess.py`: статусная матрица, `alternatives`, `unknown`, coverage по ADR-0003, CLI `make assess S=S9`; `make test` — 222 passed |
| 2026-12-09 | T-15 | done | `agent/explain.py`: подграф ≤ 40 троек, промпт со списком допустимых ID, 1 retry, `postcheck` и `unsupported_claim_rate`; `make test` — 244 passed |
| 2026-12-09 | T-16 | done | `rules/fstec17-core.yaml`: 10 правил ФСТЭК №17 + ISO и 4 сквозных `X-*`; `rules/_schema.yaml`, все компилируются в SPARQL (`tests/test_rules_compile.py`) |
| 2026-12-09 | T-31 | done | `agent/build.py`: ingest → extract (кэш) → resolve → graph → validate → файлы; порог карантина 20% (Т8 в `docs/09`); `make graph S=S9` и `make demo S=S9` — код 0; `make test` — 255 passed |
| 2026-12-09 | T-32 | done | `agent/runmeta.py`: `RunMeta`, `run_id`, `corpus_hash`, версии правил и онтологии, `parse_run_id`; `build` пишет `eval/results/<run_id>/run.json`; `make test` — 279 passed |
| 2026-12-09 | T-14 (meta) | done | `agent/meta.py`: `unconfirmed`/`contradiction`/`unclassified`/`orphan`, `on_fail` в четырёх `X-*`; нормализация `xsd:string` и зона как Warning для актива (ADR-0008); `make test` — 314 passed |
| 2026-12-09 | T-19 | done | `data/scenarios/S2/` (8 документов, 8 чанков, карантин 0), `expected/findings.yaml` — 12 находок; `tests/test_scenario_s2.py` — 6 сквозных тестов; фикстуры по сценариям |
| 2026-12-09 | T-20 | done | `data/scenarios/S3/` (9 документов, 9 чанков, 580 троек, 56 утверждений), `expected/findings.yaml` — 6 находок + 6 `forbidden`; `explain-v1/S3/` — 6 объяснений, 2 ссылки вне подграфа отброшены; `make demo S=S3` — код 0; `tests/test_scenario_s3.py` — 10 тестов; `make test` — 324 passed |
| 2026-12-10 | T-17 | done | `data/scenarios/S1/`: 10 документов, 10 чанков, 756 троек, 64 утверждения, 45 сущностей; `expected/findings.yaml` — 14 `forbidden` и ни одной положительной находки; `explain` без каталога фикстур на пустом списке (код 0); `tests/test_scenario_s1.py` — 11 тестов; `make demo S=S1` — код 0, coverage 1.00; `make test` — 335 passed |
| 2026-12-10 | T-18 | done | `data/gold/S1.ttl` — ручная разметка: 45 сущностей и 54 связи (144 тройки), без утверждений и выводов; `tests/test_gold_s1.py` — 10 проверок (термины онтологии, полнота мер, ID в тексте корпуса, имена против `aliases.yaml`); попутно закрыт дубль `ev:vuln-report-2025` в `data/aliases.yaml` и добавлен запрет двух записей на один ID (`tests/test_resolve.py`); `make test` — 346 passed |
| 2026-12-10 | T-21 | done | `data/noise/` — 4 общих документа (`charter`, `support-regulation` перенесены из S1, `safety-instruction`, `order-2019`) и манифест; `ingest_scenario` подмешивает каталог во все сценарии и падает на дубле `doc:<имя>`; `build_run_meta(extra_dirs=...)` включает шум в `corpus_hash`; `tests/test_noise.py` — 6 проверок, `tests/test_ingest.py` — 8 новых; S1 = 12 документов, 764 тройки, gold 45/54 не изменился; `make test` — 362 passed |
| 2026-12-10 | T-22 | done | `data/gold/manifest.yaml` — состав и sha256 четырёх файлов датасета (gold S1 + 40 ассертов: 18 положительных, 22 запрещающих); `data/gold/README.md` — состав, ограничения, порядок смены версии; `tests/test_gold_freeze.py` — 9 проверок (манифест = файлы датасета, хэши, объёмы против графа и ассертов, версия протокола, названные ограничения, все сценарии с ожиданиями в манифесте); протокол `docs/12` v0.1 переведён в «заморожен»; тег `gold-v1`; попутно `docs/05` — 40 ассертов вместо «20–30», ветка A `llm_only` определена через проверку существования ссылки, `docs/12` §2 — H1.1 на сценариях с находками; `make test` — 371 passed |
| 2026-12-10 | T-23 | done | `eval/harness.py`, `eval/metrics.py`, `eval/dataset.py`, `eval/configs/default.yaml`; метрика без знаменателя — пустая ячейка и имя в `metrics_undefined`, повтор — `__rN` в `run_id` при выключенном кэше (ADR-0009); `python -m eval.harness --offline` — 27 строк сводки (3 модели × 3 сценария × 3 повтора) за 8 с; `tests/test_harness.py` — 14 проверок; `make test` — 454 passed |
| 2026-12-10 | T-24 | done | `eval/baselines/llm_only.py`, `schemas/llm-only.schema.json`, `eval/baselines/prompts/llm-only.{system,user}.j2`, `eval/configs/ab.yaml`; один запрос на сценарий со всем корпусом и полной рубрикой (14 правил, включая `X-*`), ссылки проверяются на существование чанка, `cites` необязателен, иначе `unsupported_rate` вырождается; без графа `entity_f1`/`relation_f1`/`source_acc`/`trace_depth` — «не определено»; офлайн без фикстур `llm-only-v1` — явная ошибка, числа только с живого прогона (ADR-0010); `tests/test_baseline_llm_only.py` — 21 проверка, `tests/test_harness.py` — 17; `python -m eval.harness --offline` — те же 27 строк; `make test` — 478 passed |
| 2026-12-11 | T-25 (проверка воспроизводимости) | in_progress | окружение поднято `uv sync` (Python 3.13): `make test` — 555 passed, `make lint` — чисто. `.gitattributes` (`eol=lf`) вернул хэшам датасета и `corpus_hash` платформонезависимость (без него `test_gold_freeze` краснеет на любом Windows-checkout); `test_both_architectures_ask_the_provider_by_api_id` больше не требует живого ключа; дописан ADR-0014; статус README приведён к фактическому офлайн-прогону: S2 — 8 находок, coverage 0.61, `data_coverage` 0.69, S3 — 5 находок, coverage 0.89, S9 — 0 находок и 5 пробелов данных, recall = precision = 1.00 на S2 и S3, F1 = 1.00 на S1. Матрицы это не заменяет: живых прогонов нет |
| 2026-12-11 | Т13 (датасет) | открыт | `data/gold/manifest.yaml` поднят до `gold-v2` в `8a1a9cd` (пять ассертов S2/S3 переведены из положительных в запрещающие), но тега `gold-v2` в git нет, а `docs/12` заморожен «против `gold-v1`». Решение лида нужно до первого прогона матрицы, детали — `docs/09` Т13 и `data/gold/README.md` |
| 2026-12-11 | Т14 (TLS живого вызова) | открыт | живой запрос к шлюзу проходит только через системное хранилище сертификатов Windows (`truststore.inject_into_ssl()`): корпоративный корень отвергается OpenSSL 3 из-за `Missing Authority Key Identifier`, поэтому штатный код с `certifi` даёт `Connection error`. Подмены в репозитории нет ни в коде, ни в `.env.example` — на другой машине результат непредсказуем. Вариант по умолчанию и альтернативы — `docs/09` Т14 |
| 2026-12-11 | T-33/T-36 (живой прогон) | in_progress | транспорт LLM: стриминг, `reasoning_effort`, отказ при обрезке ответа и параметры генерации в ключе кэша (ADR-0017); `--record` у `agent.build` и `--live`/`--record` у `agent.explain` — живому прогону чем воспроизводиться; словарь промпта `extract-v2` собран на кортежах, пока это были `set`, промпт и ключ кэша зависели от `PYTHONHASHSEED` (S9 давала 318 и 267 троек). Живая S1 на `aisafe-large-llm`: 12 чанков, 12 извлечений, карантин 0 %, 1138 троек, 94 утверждения, ответы — `data/fixtures/llm/extract-v2/S1`. `make test` — 568 passed, `ruff check` и `ruff format --check` чисто. Метрики против `data/gold/S1.ttl` и живые S2/S9 не сняты, модель нет в реестре цен — матрицу `docs/12` это не заменяет. Проверить: `uv run python -m agent.build --scenario S1 --offline` и `uv run pytest tests/test_cache.py tests/test_llm_client.py tests/test_explain.py -q` |
| 2026-12-12 | Т13 (датасет) | обновлён | `data/gold/manifest.yaml` поднят до `gold-v3` (ADR-0018): в корпусе S2 появился актив с двумя внедрениями одной меры, в эталоне S2 — 9 положительных и 7 запрещающих вместо 8 и 6, всего 42 ассерта (14 + 28). Офлайн-метрики S2 пересчитаны: 9 находок, recall = precision = 1.00, 516 троек, 41 утверждение. Тегов `gold-v2` и `gold-v3` в git по-прежнему нет, `docs/12` заморожен «против `gold-v1`»; живые прогоны на `gold-v3` не сняты — ключей моделей нет. Проверить: `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_gold_freeze.py tests/test_dataset.py` |

## Инфраструктура

| ID | Задача | Роль | Зависит | Артефакт | DoD |
|---|---|---|---|---|---|
| T-01 | Репозиторий, `uv`, ruff, pytest, Makefile | Р2 | — | `pyproject.toml`, `Makefile` | `make test` зелёный на пустом наборе |
| T-02 | Клиент LLM + кэш + конфиг провайдеров | Р2 | T-01 | `agent/llm/client.py`, `cache.py` | 2 провайдера, кэш по `sha256` |
| T-03 | Smoke-тест моделей, фиксация списка | Р3 | T-02 | `docs/models.md`, `eval/configs/models.yaml` | in_progress: реестр и цены есть, ждём ключи — осталось `api_id` и замер задержки |

## Онтология

| ID | Задача | Роль | Зависит | Артефакт | DoD |
|---|---|---|---|---|---|
| T-04 | Онтология v0.1 (классы, свойства) | Р1 | — | `ontology/core.ttl` | парсится, 20–25 классов |
| T-05 | SHACL-валидация (7 инвариантов) | Р1 | T-04 | `ontology/shapes.ttl` | positive/negative тесты |
| T-06 | Диаграмма классов + описание | Р1 | T-04 | `docs/02-ontology.md` | совпадает с TTL |
| T-07 | Реификация `Statement` + битемпоральность | Р1 | T-04 | `agent/graph.py` (часть) | тест: два утверждения с разными датами |

## Пайплайн

| ID | Задача | Роль | Зависит | Артефакт | DoD |
|---|---|---|---|---|---|
| T-08 | Ingest (md/txt/csv/docx), чанкинг | Р2 | T-01 | `agent/ingest.py` | 3 формата, смещения сохранены |
| T-09 | Extractor + JSON Schema + retry | Р2 | T-02, T-08 | `agent/extract.py` | валидация, 1 retry, карантин |
| T-10 | Проверка цитат (подстрока в чанке) | Р2 | T-09 | `agent/extract.py` | несовпадение → `AMBIGUOUS` |
| T-11 | JSON→TTL + provenance | Р2 | T-04, T-10 | `agent/graph.py` | тройки + `Statement` |
| T-12 | Entity resolution + алиасы | Р2 | T-09 | `agent/resolve.py`, `data/aliases.yaml` | конфликт → `AMBIGUOUS` |
| T-13 | Компилятор правил YAML→SPARQL | Р1 | T-04, T-05 | `rules/compile.py` | 4 теста из `04-rules.md` |
| T-14 | Assessment engine + coverage | Р2+Р1 | T-11, T-13 | `agent/assess.py` | детерминизм: 2 прогона = 1 результат |
| T-15 | Explainer + постпроверка цитат | Р2 | T-14 | `agent/explain.py` | `unsupported_claim_rate` считается |
| T-16 | Каталог правил v0 (10 + 4 сквозных) | Р1 | T-13 | `rules/fstec17-core.yaml` | каждый пункт с rationale и тестом |
| T-31 | Сборка графа сценария одной командой (U-14) | Р2 | T-11, T-14, T-15 | `agent/build.py` | `make graph S=S9` — код 0, файл непустой |
| T-32 | Паспорт прогона и `run_id` (U-15) | Р2 | T-01, T-02 | `agent/runmeta.py` | `run_id` разбирается обратно, хэш корпуса стабилен |

## Данные

| ID | Задача | Роль | Зависит | Артефакт | DoD |
|---|---|---|---|---|---|
| T-17 | Корпус S1 (8–12 документов + манифест) | Р3 | — | `data/scenarios/S1/` | проходит схему сценария |
| T-18 | Gold-граф S1 | Р3+Р1 | T-17 | `data/gold/S1.ttl` | ~100 троек, вручную |
| T-19 | Корпус S2 + ожидания | Р3 | T-17 | `data/scenarios/S2/`, `expected/findings.yaml` | 12 ожидаемых находок + `forbidden: true` на ложные срабатывания |
| T-20 | Корпус S3 (ловушки) + ожидания | Р3 | T-19 | `data/scenarios/S3/` | ловушки из `06` §S3; находки совпадают с `expected`, ложные запрещены |
| T-21 | Шумовые документы (done) | Р3 | T-17 | `data/noise/` | 4 общих документа, подмешиваются во все сценарии; см. `docs/06` §Шум |
| T-22 | Датасет 40 ассертов, freeze `gold-v1` (done) | Р3 | T-18, T-19, T-20 | `data/gold/manifest.yaml`, `README.md` | тег `gold-v1` в git, хэши датасета в манифесте, `tests/test_gold_freeze.py` |

## Оценка

| ID | Задача | Роль | Зависит | Артефакт | DoD |
|---|---|---|---|---|---|
| T-23 | Eval harness (метрики извлечения и оценки) | Р3 | T-14, T-22 | `eval/harness.py` | считает все метрики `05` |
| T-24 | Baseline `llm_only` (done) | Р3 | T-23 | `eval/baselines/` | тот же пайплайн минус граф |
| T-25 | Прогоны 4–5 моделей × 3 повтора | Р3 | T-23, T-24 | `eval/results/` | in_progress: резолв и валидатор исправлены по живому S2 (ADR-0012), матрица ещё не прогнана; артефакт — `summary.csv` |
| T-26 | Анализ галлюцинаций (3–5 кейсов) | Р3+Р2 | T-25 | раздел отчёта | каждый кейс с указанием слоя |

## Доработки контракта «текст → база» (спецификация — `docs/14`)

Спецификация согласована (v0.1). Реализация — по одной задаче, с отчётом после каждой.

| ID | Задача | Роль | Зависит | Артефакт | DoD |
|---|---|---|---|---|---|
| T-33 | Приёмка ответа модели по онтологии (СП-1) — код готов, ждёт перепрогона | Р2 | T-25, ADR-0013 | `agent/admission.py`, схема `v2` | S2: ≥ 8 из 9 внедрений мер доходят до оценки; `dropped_relations` ≤ 2. Проверка руками: `uv run pytest tests/test_admission.py -q` |
| T-34 | «Не измерено» вместо «отсутствует» (СП-2) — **done** `8a1a9cd` | Р2+Р1 | T-33, ADR-0014 | `agent/assess.py`, `eval/metrics.py` | S1 на пустом графе: 0 находок, 5 пробелов данных |
| T-35 | Промпт `extract-v2`: определения из онтологии (СП-3) — **done** | Р2 | T-33, ADR-0015 | `agent/prompts/`, `agent/extract.py` | промпт содержит 12 определений предикатов и 10 кодов мер из каталога |
| T-36 | Сопоставление сущностей с gold S1 (`entity_f1` 0.37) — **in_progress** | Р3 | T-33, T-35 | `data/aliases.yaml`, `agent/resolve.py`, `tests/test_resolve.py` | `entity_f1` ≥ 0.70 на S1, `relation_f1` ≥ 0.60 |
| T-37 | Фикс резолвера: trailing-slug в именах активов — **done** `ffd4dc8` | Р3 | T-36 | `agent/resolve.py`, `tests/test_resolve.py` | `trailing_slug()` и `canonical_for_slug()` покрыты тестами; `uv run pytest tests/test_resolve.py -q` зелёный |
| T-38 | Совместить демо React и FastAPI с gold-v3 — **done** | Р3 | T-37 | `ui/`, `eval/demo_api.py` | `make ui S=S2` — 9 замечаний, две реализации журналирования с разным статусом у службы каталога |

## UI и отчёт

| ID | Задача | Роль | Зависит | Артефакт | DoD |
|---|---|---|---|---|---|
| T-27 | UI v0: граф + findings + «почему» | Р4 | T-14 | `ui/app.py` | S2 открывается за 1 команду |
| T-28 | UI v1: трассировка до цитаты, противоречия | Р4 | T-15, T-27 | `ui/app.py` | клик по находке → фрагмент документа |
| T-29 | Отчёт (12–20 стр.) | Р4+все | T-25, T-26 | `docs/report/report.md` | все 6 пунктов ТЗ закрыты |
| T-30 | Презентация + демо-скрипт | Р4 | T-29 | `docs/report/slides/`, `DEMO.md` | репетиция ≤ 7 мин |

## Критический путь

```
T-01 → T-02 → T-08 → T-09 → T-11 → T-14 → T-15 → T-23 → T-25 → T-29
                     T-04 → T-13 ↗
```

Всё, что не на этом пути (S3, UI v1, bi-temporal), может быть срезано без потери
тезиса. Задачи на критическом пути не берутся параллельно двумя людьми.

## Правила ведения

- Взяв задачу, первым делом правишь статус здесь.
- Блокировка → запись в `09-open-questions.md`, не в чат.
- Задача без DoD-команды не закрывается.
- Пятница: проверка, что критический путь не сдвинулся.
