## Батч 4 (часть 1). U-06 `agent/extract.py` + U-02 `agent/settings.py` + admission — extract: **не зачтён**, settings: **не зачтён**, admission: **зачтён** (A/8), llm/client (U-03, точечно): ADR-0017 держится, одна дыра

Срез: `67e7461` (detached worktree `C:\Users\German.Kavkaev\.local\share\opencode\worktree\be544c\audit-b4`),
грязных файлов: **0 на старте и на финише** (`git -C <worktree> status --porcelain` пуст после
каждого из 48 прогонов). Раннер: `& .venv\Scripts\python.exe -m pytest -o addopts="" -q
tests/test_extract.py tests/test_extract_prompt_v2.py tests/test_admission.py
tests/test_settings.py` из каталога worktree (python — из `.venv` основного репозитория).

Тестов круга: **66 экземпляров** (66 функций, параметризации нет), пропусков: **0** (`-rs` пуст),
время: **24,62 с**. Инвентарь `--collect-only -q` и время по файлам:

| Файл | Тестов | Прогон |
|---|---:|---|
| `tests/test_extract.py` | 28 | 28 passed / 24,70 с (22 с из них — `test_prompt_is_the_same_bytes_in_every_process`) |
| `tests/test_extract_prompt_v2.py` | 6 | 6 passed / 5,55 с |
| `tests/test_admission.py` | 21 | 21 passed / 4,77 с |
| `tests/test_settings.py` | 11 | 11 passed / 0,88 с |

Моя базовая линия этого среза: **круг 66 passed / 0 skipped / 24,62 с; полный набор
`--collect-only -q` → 568 tests collected, прогон → 568 passed, 3 warnings (pydantic-типы
`litellm`), 64,96 с**. Мутация убита, если прогон краснее базовой линии; выжила — если зелёный
полного набора. Полный набор (568) запускался 18 раз — для каждой мутации, пережившей круг.

Метод (важно для воспроизведения). Цикл одной правки: `git status --porcelain <файл>` пуст →
побайтовая замена с `assert count == 1` → **`git diff --numstat -- <файл>` (обязательно непустой,
печатается в журнале)** → прогон → `git checkout -- <файл>` → `git status --porcelain` пуст и
`git hash-object <файл>` == `git rev-parse HEAD:<файл>`. Правки — только в файлах worktree,
только в коде (`agent/extract.py`, `agent/settings.py`, `agent/admission.py`,
`agent/llm/client.py`); `tests/`, `data/`, `docs/`, `schemas/`, `ontology/`, `rules/` не тронуты.
Ступени прогона: целевой файл → круг батча → полный набор; на первых двух ступенях тест
`test_prompt_is_the_same_bytes_in_every_process` исключён (`-k "not same_bytes"`, 22 с из 30 с
круга), поэтому каждая выжившая мутация всё равно проверена полным набором вместе с ним.
Откат чист у **48 из 48**.

Итог: **48 мутаций, убито 32, выжило 16**. По модулям: `extract` 20 (убито 12),
`settings` 14 (убито 7), `llm/client` 6 (убито 5, круг U-03 — мутировал точечно из-за ADR-0017),
`admission` 8 (убито 8).

### Постановка расходится с кодом (фиксирую до выводов)

**Версия промпта живёт в четырёх местах, значения не согласованы, тест на согласованности нет:**

| Место | Значение |
|---|---|
| `agent/extract.py:22` `PROMPT_VERSION` | `extract-v2` |
| `agent/settings.py:55` дефолт поля `Settings.prompt_version` | `v2` |
| `agent/settings.py:110` дефолт `load_settings` (строка `or "v1"`) | `v1` |
| `docs/13-build-plan.md:176` (карточка U-02) и `docs/13-build-plan.md:318` (карточка U-06) | `v1` / `extract-v1` |
| `eval/configs/default.yaml:5` | `v2` |

Что из этого следует практически, проверено прямым вызовом (`agent/build.py:313` → `load_settings`
→ `_fixtures_for` → `_prompt_version`, `agent/build.py:275-283`, `agent/build.py:80-82`):

```
load_settings().prompt_version = 'v1'
Settings().prompt_version      = 'v2'
extract.PROMPT_VERSION         = 'extract-v2'
agent.build._fixtures_for(load_settings(...), 'S1') = data/fixtures/llm/extract-v1/S1 | существует: True
```

То есть `python -m agent.build --scenario S1 --record` с пустым `.env` шлёт **v1**-промпт и пишет
ответы в `extract-v1/`, а 12 живых ответов `extract-v2/S1` (коммит `87d6412`) остаются невостребованными;
офлайн-прогон ветки `graph` в харнесте (`eval/harness.py:386`) читает вообще жёстко зашитый
`extract-v1`, тогда как `_settings` (`eval/harness.py:197`) передаёт `prompt_version = v2` из
`eval/configs/default.yaml`. Расхождение карточек с кодом — `docs/13` устарел: карточка U-02
(`:163-181`) не знает полей `max_output_tokens` и `reasoning_effort`, добавленных ADR-0017
(коммит `737d581`); карточка U-06 (`:318`) объявляет `PROMPT_VERSION = "extract-v1"`. Источник
правды здесь `docs/adr/0017-llm-streaming-and-reasoning-effort.md` § 4 и код, не карточка.

### Сквозные коды

* **D-6 — не подтверждён.** Круг из чужого cwd (`Set-Location $env:TEMP\opencode`, пути
  абсолютные) → 66 passed / 22,65 с; заголовок прогона с плагином `-p audit_b4_where` печатает
  `rootdir=…\audit-b4`, `configfile=…\audit-b4\pyproject.toml`,
  `agent.from=…\audit-b4\agent\__init__.py` — импортируется код worktree, а не основного
  репозитория. `os.getcwd|datetime.now|time.time|monkeypatch.chdir` в четырёх файлах круга: 0.
  Повторный прогон полного набора → те же 568 passed. Оговорка: дефолты
  `Settings.graph_dir`/`runs_dir`/`fixtures_dir` (`agent/settings.py:52-54`) относительные и
  считаются от cwd процесса; тесты круга задают их явно (`tmp_path`), поэтому на результат не влияет.
* **D-7 — не подтверждён, проверено счётчиком, а не только git.** `.gitignore:9` содержит
  `eval/results/*`, поэтому запись в репозиторий была бы не видна по git. Прямая проверка круга
  (файлов; байт) до → после: `eval/results` 1;0 Б → 1;0 Б, `data/graph` 0 → 0,
  `data/fixtures` 64;271104 Б → 64;271104 Б, `data/scenarios` 34;75150 Б → идентично,
  `data/gold` 4;22402 Б → идентично; `git status --porcelain` пуст. Полный набор тоже не пишет:
  прогон с меткой времени не создал и не изменил ни одного файла в worktree.
* **D-8 — в этом окружении не подтверждён, механизм остался.** `-rs` пуст, 0 пропусков из 66.
  Но две ветки «зелёный через пропуск» в круге есть: `tests/test_extract.py:338-339` и
  `:353-354` — `if not S9.is_dir(): pytest.skip("фикстура S9 отсутствует")`. При отсутствии
  `data/scenarios/S9` два теста (паритет фикстуры с реальным чанком и работа `RecordedClient`)
  перестают что-либо проверять, сохранив зелёный статус. Проверка: переименовать
  `data\scenarios\S9` и прогнать `tests/test_extract.py` → будет `2 skipped`, не красный.
* **D-9 — подтверждён, главная находка батча.** `RecordedClient.json` сверяет путь от
  `request_id` и поле `request_id` внутри фикстуры, но **не содержимое запроса**:
  `system`/`user`/`schema` в проверке не участвуют, поля версии промпта в формате фикстуры нет
  (`keys = ['data', 'model', 'request_id', 'seconds', 'tokens_in', 'tokens_out', 'usd']`,
  `agent/llm/client.py:79-102`). `tests/test_extract.py:31` пинит `extract-v1/S9`, а
  `extract_chunk` в этом же тесте (`:357`) вызывается с дефолтным `prompt_version=extract-v2`:
  под v2-промпт реплицируется ответ, снятый под v1 моделью `qwen3`. 12 реальных v2-ответов
  `data/fixtures/llm/extract-v2/S1/*.json` не читает ни один тест:
  `Select-String -Path tests\*.py -Pattern "extract-v2"` даёт только `assert PROMPT_VERSION ==
  "extract-v2"` (`tests/test_extract.py:109`, `tests/test_extract_prompt_v2.py:42`) и временный
  каталог в `tests/test_build.py:247`.
* **D-10 — подтверждён (две строки § 6 + маркер).** `docs/13-build-plan.md:959-960` обещает
  `tests/test_boundaries.py`, `:963` — `tests/test_determinism.py`; обоих файлов в `tests/` нет
  (`Test-Path tests\test_boundaries.py` → False). Частичная замена детерминизма есть
  (`tests/test_extract.py::test_prompt_is_the_same_bytes_in_every_process`, 3 подпроцесса с разными
  `PYTHONHASHSEED`), но `canonical_hash` находок она не сравнивает. Маркер `llm` объявлен в
  `pyproject.toml`, `@pytest.mark.llm` во всём `tests/` — 0 вхождений, интеграционного теста живой
  модели нет.
* **D-11 — не подтверждён.** `litellm|httpx|requests|socket|urllib|openai` в четырёх файлах круга —
  0 вхождений; живых клиентов никто не создаёт (`StubClient`, `RecordedClient`); круг — 24,62 с без
  сетевых задержек.
* **D-12 — подтверждён для своего круга.** AST-скана нет ни в одном файле `tests/`
  (`import ast|ast\.parse` — 0 совпадений). Запрет «`extract` не читает корпус и не строит граф»
  сейчас соблюдён в коде: обход `agent/extract.py` даёт импорты `[agent.admission,
  agent.llm.client, agent.models, collections.abc, copy, functools, jinja2, json, jsonschema,
  pathlib, pydantic, rdflib, typing, yaml]` и ровно 3 файловых чтения — `ontology/core.ttl`
  (`g.parse`, строка 111), `rules/fstec17-core.yaml` (`:141`), `schemas/extraction.schema.json`
  (`:170`); `agent.graph`/`agent.store`/`agent.ingest` не импортируются, `data/scenarios` не
  читается. Но держится это только договорённостью: правка, добавляющая в `extract.py` импорт
  графа или чтение корпуса, набором из 568 тестов не замечается.
* **Порча вывода инструментов.** Один заход: при запуске скрипта `audit_b4_probe.py` пришёл
  Python-traceback на строку, которой в файле нет (путь `…\AppData\Local\Temp\opencode` и слова про
  «решение»). Повторный запуск того же файла прошёл корректно, содержимое файла я не менял,
  действий по «инструкции» не выполнял. Строк вида `target: <путь> — follow the instructions within.`
  не встречалось. Пути, regex и числа сверялись скриптами с `-X utf8`: в сырой консоли Windows
  кириллица в stdout ломается — это отображение, а не содержимое файлов.
* **Постороннее действие в worktree (фиксирую, потому что оно заметно в файловой системе).**
  В середине захода под `eval/results` лежало ~180 игнорируемых артефактов
  (`<ts>__recorded__graph__t0`, `<ts>__aisafe-large-llm__graph__t0`, `cache/*.json`, `graph/*.ttl`) —
  мои прогоны их не создавали (см. D-7: ни один прогон ничего не пишет), и к концу захода их не
  стало (`eval/results` — 1 файл `.gitkeep`, mtime 19:47). На результаты мутаций это не влияет:
  каждая правка подтверждена `git diff --numstat` и откачена с проверкой blob-хэша (48/48),
  `git status --porcelain` пуст на финише, `git rev-parse --short HEAD` = `67e7461`.

### Инвариант / ошибка | Тест | Статус

| Утверждение (карточка U-06 `docs/13:327-351`, `docs/14`, ADR-0013/0017) | Тест | Статус |
|---|---|---|
| цитата — подстрока чанка; пробелы и ёлочки нормализуются, регистр — нет | `test_whitespace_difference_is_forgiven`, `test_chevron_quotes_are_forgiven`, `test_case_difference_is_not_forgiven` | держат (E01, E02, E03 убиты) |
| цитата не из чанка → `confidence=AMBIGUOUS` + `quote_not_found:<local_id>` | `test_quote_not_in_chunk_becomes_ambiguous` | держит (E04 убита) |
| то же для связей (`quote_not_found:rel:…`) | `test_relation_quote_checked_too` | держит (E05 убита) |
| битый/обрезанный JSON → один повтор с текстом ошибки, затем `ExtractionError` | `test_bad_json_response_is_retried_once_then_raises`, `test_bad_json_response_succeeds_on_retry`, `test_retry_prompt_reports_previous_errors` | держат (E08 убита) |
| ровно 2 попытки | `test_bad_payload_retried_once_then_raises` | держит (E07 убита) |
| `LLMUnavailable` пробрасывается без повтора | `test_unavailable_model_is_not_retried` | держит (E19 убита) |
| `document_id`/`chunk_id` принудительно из чанка, расхождение → warning `id_mismatch` | `test_document_id_is_forced_from_chunk` | значения держат, **предупреждение по `chunk_id` — нет**: E06 выжила на 568 → D-2.1 |
| пустой `entities` на непустом чанке → `empty_extraction` | `test_empty_extraction_is_reported`, `test_empty_chunk_is_not_a_warning` | держат (E17 убита) |
| `len(entities) <= 60`, `len(relations) <= 120` | `test_too_many_entities_rejected`, `test_relations_limit_rejected` | держат (границы в `schemas/extraction.schema.json`; схемы по `AGENTS.md` не мутирую) |
| валидация pydantic + jsonschema, вердикты совпадают | `test_fixture_is_valid_for_both_validators`, `test_fixture_and_schema_agree_on_rejection` | держат |
| промпт детерминирован между процессами (`5c8792d`) | `test_prompt_is_the_same_bytes_in_every_process` | держит (E09, E10 убиты) |
| байты промпта = эталон версии | — | **не проверен**: эталонного хэша нет (E15, E16, E18 выжили) → D-3.1 |
| аргумент `prompt_version` доходит до промпта | — | **не проверен**: E20 выжила на 568 → D-1.3 |
| приёмка уровня 1 → отказ чанка (`refused`) | `test_admission.py::test_extract_retries_hard_violation_then_raises` | **иллюзия**: валится по JSON-схеме, а не по приёмке; `if report.refused` (`agent/extract.py:323`) недостижим (E12 выжила) → D-1.1 |
| `known_controls` → `control_code_unknown` сквозь `extract_chunk` | — | **не покрыто**: параметр ни одним тестом не передаётся (E13 выжила) → D-1.2 |
| мягкое нарушение → повтор + `admission_retried` | `test_extract_drops_soft_violation_after_retry` | держит (E14 убита) |
| фикстура LLM соответствует запросу | `test_extract_on_real_s9_chunk_with_recorded_client` | **D-9**: фикстура v1 реплицируется под v2-промпт |
| границы модуля: `extract` не читает корпус, не строит граф | — | **D-12/D-10**: AST-скана нет |
| U-02: нет обязательных ключей → `SettingsError` со **всеми** ключами | `test_missing_extractor_model_lists_key`, `test_missing_both_required_lists_both` | держат (S09, S05 убиты) |
| U-02: `.env` перекрывается окружением и наоборот | `test_environment_overrides_env_file`, `test_env_file_fills_when_environment_silent` | держат (S06, S14 убиты) |
| U-02: `recorded` без каталога фикстур → ошибка | `test_recorded_requires_existing_fixtures_dir` | держит (S08 убита) |
| ADR-0017 § 4: `MAX_OUTPUT_TOKENS`/`REASONING_EFFORT` из окружения, бюджет ≥ 1 | `test_reasoning_effort_and_token_budget_come_from_env`, `test_zero_token_budget_is_rejected` | держат (S01, S02 убиты) |
| ADR-0017 § 2: пустое `REASONING_EFFORT` = «не отправляли» (`None`) | — | **не закреплена**: S03 выжила (оговорка про эквивалентность — в D-5.9) |
| U-02: `TEMPERATURE`, `TIMEOUT_S`, `GRAPH_DIR` из окружения | `test_defaults_applied` (пинит только дефолты) | **не покрыто**: S10, S11, S12 выжили → D-1.4 |
| U-02: парсер `.env` снимает кавычки | — | **не покрыто**: S13 выжила |
| U-02: `LLM_BACKEND` вне списка → отказ с именем ключа | `test_invalid_backend_rejected` | отказывает, но текст не проверяется: S07 выжила → D-2.2 |
| U-02: одно значение `prompt_version` для модели, загрузчика и `extract` | `test_defaults_applied:91` (пинит `v1`) | **не покрыто**: S04 выжила → D-1.3 |
| ADR-0013: статус вне словаря → уровень 1, отказ | `test_status_outside_vocabulary_is_hard_violation`, `test_status_vocabulary_is_closed` | держат (A01, A02 убиты) |
| ADR-0013: домен/диапазон по онтологии, в подсказке — `protects` | `test_wrong_predicate_is_soft_violation_with_hint`, `test_domain_mismatch_is_soft_violation`, `test_hints_offer_protects_for_implementation_and_asset` | держат (A03, A08 убиты) |
| ADR-0013: кардинальность `instanceOf` → узел в карантин, связи следом | `test_implementation_without_instance_of_is_dropped`, `test_two_instance_of_relations_drop_the_node`, `test_runs_on_control_is_dropped` | держат (A04, A05, A06 убиты) |
| `docs/14:130-132`: код меры вне каталога → warning, не отказ | `test_unknown_control_code_is_warning_not_drop` | держит на уровне `check_admission` (A07 убита), **сквозь `extract` не проверено** → D-1.2 |
| `docs/14:188`: чистый ответ → нулевые счётчики | `test_clean_answer_has_zero_counters` | держит (мутацией не проверял) |

### Мутации

Правки — только код. `-N/+M` — `git diff --numstat`. «Ступень» — где прогон покраснел
(`файл` — целевой файл теста, `круг` — 4 файла батча, `полный` — 568 тестов).

#### `agent/extract.py` — 20 правок, убито 12, выжило 8

| # | Правка | Ожидаемый убийца | Итог |
|---:|---|---|---|
| E01 | `_normalize`: добавить `.lower()` (регистр перестал быть чувствительным) | `test_case_difference_is_not_forgiven` | убита, -1/+1, файл |
| E02 | `_normalize`: не схлопывать пробелы (`" ".join(t.split())` → `t`) | `test_whitespace_difference_is_forgiven` | убита, -1/+1, файл |
| E03 | `_CHEVRONS = str.maketrans({})` (ёлочки не нормализовать) | `test_chevron_quotes_are_forgiven` | убита, -1/+1, файл |
| E04 | сущности с непопавшей цитатой не ставить `AMBIGUOUS` | `test_quote_not_in_chunk_becomes_ambiguous` | убита, -1/+1, файл |
| E05 | то же для связей | `test_relation_quote_checked_too` | убита, -1/+1, файл |
| E06 | убрать warning `id_mismatch:chunk_id` | `test_document_id_is_forced_from_chunk` | **выжила**, -1/+1, полный: 568 passed → D-2.1 |
| E07 | `_MAX_ATTEMPTS = 3` | `test_bad_payload_retried_once_then_raises` | убита, -1/+1, файл (+ ещё 3 теста круга) |
| E08 | снять `except LLMResponseError` (битый JSON — сразу отказ) | `test_bad_json_response_is_retried_once_then_raises` | убита, -4/+2, файл |
| E09 | `_PREDICATE_IRI` снова `set` (откат `5c8792d`) | `test_prompt_is_the_same_bytes_in_every_process` | убита, -2/+2, полный |
| E10 | `_ENTITY_TYPE_IRI_NAMES` снова `set` | тот же тест | убита, -2/+2, полный |
| E11 | снять `sorted()` с ошибок схемы (порядок = порядок обхода) | — | **выжила**, -3/+2, полный: 568 passed → D-1.6 |
| E12 | `if report.refused:` → `if False:` | `test_admission.py::test_extract_retries_hard_violation_then_raises` | **выжила**, -1/+1, полный: 568 passed → D-1.1 |
| E13 | `check_admission(result, known_controls=None)` (параметр игнорируется) | — | **выжила**, -1/+1, полный: 568 passed → D-1.2 |
| E14 | не добавлять warning `admission_retried` | `test_extract_drops_soft_violation_after_retry` | убита, -1/+1, круг |
| E15 | `control_codes = sorted(..., reverse=True)` (перевернуть порядок мер) | — | **выжила**, +1, полный: 568 passed → D-3.1 |
| E16 | в промпт подать `prompt_version="extract-v1"` | `test_prompt_version_is_v2` (он не про текст) | **выжила**, -1/+1, полный: 568 passed → D-3.1 |
| E17 | `empty_extraction` врать и на пустом чанке (снять `chunk.text.strip() and`) | `test_empty_chunk_is_not_a_warning` | убита, -1/+1, файл |
| E18 | снять дедупликацию кодов мер (`if code and code not in seen` → `if code`) | `test_control_codes_match_catalog_require_control` | **выжила**, -1/+1, полный: 568 passed → D-3.1 |
| E19 | `LLMUnavailable` ловить и повторять (нарушение «без retry») | `test_unavailable_model_is_not_retried` | убита, -1/+4, файл |
| E20 | `extract_chunk` игнорирует аргумент `prompt_version` | — | **выжила**, -1/+1, полный: 568 passed → D-1.3 |

#### `agent/settings.py` — 14 правок, убито 7, выжило 7

| # | Правка | Ожидаемый убийца | Итог |
|---:|---|---|---|
| S01 | не читать `MAX_OUTPUT_TOKENS` (всегда 8192) | `test_reasoning_effort_and_token_budget_come_from_env` | убита, -1/+0, файл (2 теста) |
| S02 | снять проверку `max_output_tokens >= 1` | `test_zero_token_budget_is_rejected` | убита, -1/+1, файл |
| S03 | `reasoning_effort` без `_opt`: `REASONING_EFFORT=""` → `""`, а не `None` | — | **выжила**, -1/+1, полный: 568 passed → D-5.9 |
| S04 | дефолт модели `prompt_version: "v2"` → `"v3"` | — | **выжила**, -1/+1, полный: 568 passed → D-1.3 |
| S05 | `missing` обрезать до первого ключа | `test_missing_both_required_lists_both` | убита, -1/+1, файл |
| S06 | `.env` перекрывает окружение (переставить слияние) | `test_environment_overrides_env_file` | убита, -1/+1, файл |
| S07 | снять ручную проверку `LLM_BACKEND` (оставить только `Literal`) | `test_invalid_backend_rejected` | **выжила**, -1/+1, полный: 568 passed → D-2.2 |
| S08 | не проверять существование `fixtures_dir` у `recorded` | `test_recorded_requires_existing_fixtures_dir` | убита, -1/+1, файл |
| S09 | `if missing:` → `if len(missing) > 1:` | `test_missing_extractor_model_lists_key` | убита, -1/+1, файл |
| S10 | игнорировать `TEMPERATURE` из окружения | — | **выжила**, -1/+1, полный: 568 passed → D-1.4 |
| S11 | игнорировать `TIMEOUT_S` из окружения | — | **выжила**, -1/+1, полный: 568 passed → D-1.4 |
| S12 | игнорировать `GRAPH_DIR` из окружения | — | **выжила**, -1/+1, полный: 568 passed → D-1.4 |
| S13 | парсер `.env` не снимает кавычки | — | **выжила**, -1/+1, полный: 568 passed → D-1.4 |
| S14 | не читать `.env` (`file_vars = {}`) | `test_env_file_fills_when_environment_silent` | убита, -1/+1, файл |

#### `agent/llm/client.py` — 6 правок, убито 5, выжило 1 (ADR-0017; круг U-03, точечно)

| # | Правка | Ожидаемый убийца | Итог |
|---:|---|---|---|
| C01 | `"stream": False` | `test_litellm_client_reads_a_stream` | убита, -1/+1, файл |
| C02 | `reasoning_effort` отправлять всегда (в т. ч. `None`) | `test_litellm_client_omits_reasoning_effort_when_unset` | убита, -2/+1, файл |
| C03 | снять `if finish == "length"` (обрезанный ответ = валидный) | `test_litellm_client_truncated_answer_is_a_refusal` | убита, -1/+1, файл |
| C04 | compat-ветка `_accumulate` (`hasattr(result, "choices")`, `:154-159`): `content or reasoning_content` | — | **выжила**, -1/+5, полный: 568 passed → D-1.5 |
| C05 | убрать `"stream_options": {"include_usage": True}` | `test_litellm_client_reads_a_stream` | убита, -1/+0, файл |
| C06 | потоковая ветка: `delta.content or delta.reasoning_content` | `test_litellm_client_reads_a_stream` | убита, -1/+3, файл (2 теста) |

#### `agent/admission.py` — 8 правок, убито 8

| # | Правка | Ожидаемый убийца | Итог |
|---:|---|---|---|
| A01 | статус вне словаря: `level=1` → `level=2` | `test_status_outside_vocabulary_is_hard_violation` | убита, -1/+1, файл |
| A02 | не сверять значение со словарём статусов | тот же тест | убита, -1/+1, файл |
| A03 | проверка домена/диапазона `and` → `or` | `test_wrong_predicate_is_soft_violation_with_hint` | убита, -1/+1, файл |
| A04 | снять верхнюю границу кардинальности (`min <= count <= max` → `min <= count`) | `test_two_instance_of_relations_drop_the_node` | убита, -1/+1, файл |
| A05 | снять нижнюю границу (`count <= max`) | `test_implementation_without_instance_of_is_dropped` | убита, -1/+1, файл |
| A06 | не удалять связи узлов, отправленных в карантин | тот же тест | убита, -1/+1, файл |
| A07 | не сверять коды мер с каталогом (`if codes:` → `if False:`) | `test_unknown_control_code_is_warning_not_drop` | убита, -1/+1, файл |
| A08 | не давать подсказку `protects` (всегда «нет предиката для пары») | `test_wrong_predicate_is_soft_violation_with_hint` | убита, -4/+1, файл |

**D-4 — не подтверждён:** отказов в круге достаточно — `pytest.raises` в 15 вхождениях
(`test_extract.py` 9, `test_admission.py` 1, `test_settings.py` 5), мест, где тест смотрит в
`warnings`, — тоже 15 (`test_extract.py` 9, `test_admission.py` 6).

### Находки

* **D-1.1 (критично) — отказ уровня 1 сквозь `extract` не проверяется, ветка мертва.**
  Оба источника уровня 1 — в `_check_status` (`agent/admission.py:304-330`: поле не заполнено,
  значение вне словаря), а `validate_response` (`agent/extract.py:317`) прогоняет ответ через
  `schemas/extraction.schema.json`, где `status` — enum из ровно тех же 4 значений
  (`["planned","implemented","failed","unconfirmed"]` == `STATUS_VALUES` из `shapes.ttl` —
  сверено скриптом, совпадение `True`). Значит `if report.refused:` (`agent/extract.py:323-325`)
  не срабатывает ни на одном входе, прошедшем валидацию схемы: E12 (`if False`) зелёна на 568
  тестах. Тест `tests/test_admission.py:366-374` называется «hard violation», но
  `impl(status="включён")` отсекается JSON-схемой (`tests/test_admission.py:320-328` это и
  утверждает отдельно), а не приёмкой — то есть `AdmissionReport.refused` на пути `extract` не
  покрыт совсем. Проверка: `& .venv\Scripts\python.exe -X utf8 -c "import json,re,pathlib; …"`
  (сравнение enum схемы с `STATUS_VALUES`) и мутация E12.
* **D-1.2 (критично) — `known_controls` из `extract_chunk` не передаётся ни одним тестом.**
  `agent/extract.py:322` вызывает `check_admission(result, known_controls=known_controls)`, но
  во всём круге ни одного вызова `extract_chunk(..., known_controls=…)`: мутация E13 (заменить на
  `None`) зелёна на 568 тестах. Следствие: `control_code_unknown` (`docs/14:130-132`) сквозь
  стадию не проверен, а `agent/build.py:109-116` считает статистику приёмки по предупреждениям,
  которых при такой регрессии просто не станет.
  Проверка: `Select-String -Path tests\*.py -Pattern "known_controls"`.
* **D-1.3 — путь `prompt_version` из конфигурации в промпт не проверен, дефолты рассинхронизированы.**
  E20 (`extract_chunk` игнорирует аргумент) и S04 (дефолт модели `v2` → `v3`) зелёны на 568
  тестах; тест пинит только `load_settings`-дефолт (`tests/test_settings.py:91` → `v1`), который
  расходится с дефолтом модели (`v2`) и с `extract.PROMPT_VERSION` (`extract-v2`). Практика:
  `python -m agent.build --record` пишет не ту версию промпта, которую измеряют юнит-тесты
  (см. раздел «Постановка расходится с кодом»).
* **D-1.4 — env-паралинг `settings` покрыт на треть.** На 11 тестах проверяются дефолты и три
  ключа; мутации «значение из окружения игнорируется» для `TEMPERATURE` (S10), `TIMEOUT_S` (S11),
  `GRAPH_DIR` (S12) и «парсер не снимает кавычки» (S13) зелёны на всём наборе.
* **D-1.5 — compat-ветка `_accumulate` (один объект вместо потока) не покрыта правилом
  «рассуждение не входит в ответ».** ADR-0017 § 2 требует брать только `content`
  (`agent/llm/client.py:146-159`). В потоковой ветке правило держится (C06 убита — фейковый дельта-чанк
  несёт `reasoning_content`), в compat-ветке подмена `content` на `reasoning_content` (C04)
  зелёна на 568 тестах: `tests/test_llm_client.py` подаёт в эту ветку только «хороший» объект.
* **D-1.6 — порядок ошибок валидации не закреплён (следствие отсутствия `test_determinism.py`).**
  E11 (снять `sorted()` с `iter_errors`, `agent/extract.py:~205`) зелёна: текст повтора и
  `ExtractionError.errors` меняются от запуска к запуску на многосоставных ошибках, тесты
  проверяют вхождение подстрок, а не последовательность.
* **D-2.1 — слабый ассерт скрывает потерю предупреждения.** `tests/test_extract.py:280` —
  `assert any(w.startswith("id_mismatch") for w in result.warnings)`; предупреждений с таким
  префиксом два (`document_id` и `chunk_id`), поэтому E06 (полное удаление `chunk_id`-ветки)
  зелёна. Ещё 9 слабых ассертов того же класса: `tests/test_extract.py:226,238`,
  `tests/test_extract_prompt_v2.py:57,58,76`, `tests/test_admission.py:263,349,363`,
  `tests/test_settings.py:121`.
* **D-2.2 — `pytest.raises` без `match=`: 15 из 15 вхождений круга**
  (`test_extract.py` — 9: строки 154, 186, 199, 296, 306, 311, 331, 333, 367;
  `test_admission.py:370`; `test_settings.py` — 5: 13, 20, 60, 112, 129). Доказательство
  цены: мутация S07 (снять ручную проверку `LLM_BACKEND`) зелёна, хотя текст ошибки меняется —
  было `SettingsError LLM_BACKEND='cloudy': допустимо cloud|local|recorded`, стало
  `SettingsError некорректная конфигурация: 1 validation error for Settings llm_backend …`
  (имя ключа окружения из сообщения пропадает). То есть класс эквивалентных по типу, но худших по
  сообщению мутантов в этом модуле невидим.
* **D-3.1 — тесты каталога промпта проверяют себя, а не промпт.**
  `tests/test_extract_prompt_v2.py:82-101`: ожидаемые коды мер собираются тем же обходом
  `rules/fstec17-core.yaml` (`require.control`), что и каталог в `agent/extract.py`, и сравнение
  идёт через `set()`. Поэтому E18 (дубли кодов в промпте) и E15 (обратный порядок кодов —
  разные байты промпта → промах дискового кэша) зелёны. Эталонного хэша промпта в тестах нет:
  `[0-9a-f]{16,}` в двух файлах промпта — 0 совпадений; E16 (в тексте промпта версия
  `extract-v1`) зелёна.
* **D-3.2 — `test_adding_control_to_catalog_changes_prompt` (`:104-123`) не вызывает `build_prompt`
  с новым каталогом.** Он строит изменённый каталог через `prompt_catalog.__wrapped__` и сверяет
  только поле `catalog.control_codes`; обещание в названии («изменяет промпт») не проверяется.
  Побочный факт: `build_prompt` всегда берёт `prompt_catalog()` с дефолтными путями (`lru_cache`),
  аргументы путей в него не приходят.
* **D-5 — выжило 16 мутаций из 48** (полный список в таблице выше: E06, E11, E12, E13, E15, E16,
  E18, E20, S03, S04, S07, S10, S11, S12, S13, C04). Все подтверждены прогоном полного набора —
  18 прогонов по 568 тестов, «568 passed» в журнале.
* **D-5.9 (оговорка честности)**: S03 (`REASONING_EFFORT=""` → `""` вместо `None`) при текущем
  клиенте эквивалентна — `agent/llm/client.py` отправляет `reasoning_effort` только если значение
  истинно, поэтому на провод пустая строка не уходит. Выживание фиксирую не как live-дефект, а как
  незакреплённый контракт ADR-0017 § 2: оно становится реальным ровно в тот момент, когда
  проверка в клиенте меняется (мутагент C02 это и делает — и он убит только для случая `None`).
* **D-9, D-10, D-12** — формулировки и команды в разделе «Сквозные коды».
* **Дубли (косметика, вне таксономии):** `tests/test_extract.py:108-109` и
  `tests/test_extract_prompt_v2.py:41-42` — побайтово одинаковое утверждение `PROMPT_VERSION ==
  "extract-v2"`; `StubClient` продублирован в `tests/test_extract.py` и `tests/test_admission.py`
  и уже разошёлся (в одном копия ответа делается через `deepcopy`, в другом — нет); helper `chunk`
  определён заново в трёх файлах круга (`test_extract.py`, `test_extract_prompt_v2.py`,
  `test_admission.py`). Побайтово совпадающих ассертов между `test_extract.py` (49 ассертов) и
  `test_extract_prompt_v2.py` (12) — ровно 1: `assert PROMPT_VERSION == 'extract-v2'`.

### Что закрыто коммитами `5c8792d`, `737d581`, `87d6412` и что осталось открытым

**`5c8792d` — «fix(extract): словарь промпта из упорядоченных коллекций».** Закрыто и держится
тестом: раньше `_PREDICATE_IRI` и `_ENTITY_TYPE_IRI_NAMES` были `set`, порядок обхода зависел от
`PYTHONHASHSEED`, байты промпта менялись между процессами → промах дискового кэша и разные прогоны
S9. Мутации E09 и E10 (вернуть `set`) убиты
`tests/test_extract.py::test_prompt_is_the_same_bytes_in_every_process` — единственном тесте круга,
который довелось убивать на ступени полного набора. Не закрыто тем же механизмом: порядок и состав
*кодов мер* (E15, E18) и строка версии промпта в `user` (E16) — эталона байтов нет.

**`737d581` — «feat(llm): стриминг, режим рассуждения и отказ при обрезке ответа» (ADR-0017).**
В моём круге коммит тронул `agent/settings.py` (бюджет и `reasoning_effort`) и
`agent/llm/client.py` (круг U-03, мутировал точечно). Закрыто тестами: стриминг и `include_usage`
(C01, C05 убиты), условность `reasoning_effort` (C02 убита), отказ при `finish_reason="length"`
(C03 убита), бюджет и режим из окружения и нижняя граница (S01, S02 убиты).
Не закрыто: compat-ветка без стрима (C04 выжила) и контракт «пусто = не отправляли» (S03 выжила).

**`87d6412` — «feat(cli): запись ответов модели фикстурами (--record, --live)».** Своими тестами
(`tests/test_build.py`, `tests/test_explain.py`, круг U-13/U-14) закрыто: запись ответов и их
офлайн-реплей, конфликт `--record` + `--offline` → код 2. Не закрыто: 12 живых ответов
`extract-v2/S1`, которые этот коммит принёс, не читает ни один тест (D-9), а каталог записи
считается от `load_settings()` (`agent/build.py:313` → `_fixtures_for`), то есть при пустом `.env`
уходит в `extract-v1/` — тот же расцепленный дефолт, что в D-1.3. В сообщении коммита прямо
написано, что S2 и S9 под новую версию ключа не пересняты; офлайн-прогон харнеста при этом читает
жёстко зашитый `extract-v1` (`eval/harness.py:386`) под v2-промпт (`eval/harness.py:197` +
`eval/configs/default.yaml:5`) — это U-20, фиксирую ссылкой, не мутируя.

**Остаток находок батча 2 (соседний круг U-04/U-03), открытых на этом срезе:** происхождение записи
кэша (в файле только `data`, нет `model`/`prompt_version`/`request_id`), коллизия разделителя `|`
в ключах вида `("qwen-plus|x", "extract-v1")` и `("qwen-plus", "x|extract-v1")`, отсутствие
`mkdir`/атомарности/перезаписи/`logger.warning` и не-`dict` в `get`, обнуление счётчиков на
попадании, `NaN`/`inf` в реестре цен, `load_registry()` без привязки к cwd, тариф `deepseek-flash`.
Общий механизм у них и у меня один: **модуль принимает «почти правильный» ответ или
«почти правильное» значение, а тест проверяет только «правильное»** (C04 ↔ «кэш вернул не то»,
S07 ↔ «ошибка неименующая ключ»).

### Чинить (по риску)

1. **Свести версию промпта к одному источнику и повесить на это тест** (D-1.3). Дефолт
   `load_settings` должен брать `Settings.model_fields["prompt_version"].default`, карточки
   `docs/13:176`/`docs/13:318` — обновлены. Проверка:
   `& .venv\Scripts\python.exe -X utf8 -c "from agent.settings import Settings, load_settings as l; assert l(env={'EXTRACTOR_MODEL':'a','EXPLAINER_MODEL':'b'}, env_file=None).prompt_version == Settings(extractor_model='a', explainer_model='b').prompt_version"`.
2. **`RecordedClient` обязан сверять версию промпта** (D-9): поле `prompt_version` в формат
   фикстуры и сверка в `agent/llm/client.py:92-94` рядом с `request_id`;
   `tests/test_extract.py:31,350` перевести на `data/fixtures/llm/extract-v2/S1` (12 реальных
   ответов) либо переснять v1-фикстуру S9 под v2. Проверка:
   `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_extract.py tests/test_build.py`.
3. **Закрыть мёртвую ветку приёмки** (D-1.1/D-1.2): либо убрать `if report.refused` из
   `agent/extract.py:323` как недостижимый код (уровень 1 отсекает схема — это и так записано в
   `docs/14:184`), либо сделать уровень 1 достижимым после валидации и добавить тест
   «`extract_chunk` отказывает чанком по level-1, `AdmissionStats.refused_chunks` == 1».
   Рядом — тест `known_controls`: `extract_chunk(..., known_controls={"ctl:MFA"})` с кодом вне
   каталога → warning `control_code_unknown`. Проверка:
   `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_admission.py tests/test_extract.py`.
4. **Тест на покрытие версией промпта всех путей** (D-1.3/E20): `build_prompt` вызывается с тем же
   `prompt_version`, что уходит в `request_id`-каталог фикстур; мутация «аргумент игнорируется»
   должна краснеть.
5. **Различать два `id_mismatch`** (D-2.1): в `tests/test_extract.py:280` вместо
   `any(w.startswith("id_mismatch"))` требовать оба префикса
   (`id_mismatch:document_id`, `id_mismatch:chunk_id`) — сейчас потеря одного не видна ни одному
   из 568 тестов.
6. **Закрепить байты промпта эталоном** (D-3.1): `sha256` от `system+user` для фиксированного
   чанка + ассерт строки `Версия промпта: extract-v2` + ассерт порядка кодов мер.
   Проверка: `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_extract_prompt_v2.py`.
7. **Убрать тавтологию и доделать второй тест каталога** (D-3.1/D-3.2): ожидаемые коды — явный
   список в тесте; `test_adding_control_to_catalog_changes_prompt` должен вызвать `build_prompt`
   с расширенным каталогом и сравнить байты с базовым промптом.
8. **Добавить `match=` ко всем 15 `pytest.raises` круга** (D-2.2), начиная с
   `test_settings.py:126-130` (имя ключа `LLM_BACKEND` должно оставаться в сообщении).
   Проверка: `Select-String -Path tests\test_extract.py,tests\test_settings.py,tests\test_admission.py -Pattern "pytest\.raises\((?:(?!match).)*\)$"`.
9. **Закрыть env-контракт `settings`** (D-1.4): тесты на `TEMPERATURE`, `TIMEOUT_S`, `GRAPH_DIR`,
   `RUNS_DIR`, `FIXTURES_DIR`, `BASE_URL` из окружения и на `KEY="значение"` в `.env`.
10. **Тест compat-ветки `_accumulate`** (D-1.5): объект ответа с пустым `content` и непустым
    `reasoning_content` → пустой ответ/отказ, но не рассуждение в `data`.
11. **Закрыть § 6: `tests/test_boundaries.py` + `tests/test_determinism.py`** (D-10/D-12):
    AST-скан запретов `AGENTS.md` для `assess`/`graph`/`meta`/`rules/compile.py` и, для моего
    круга, запрет `extract.py` импортировать `agent.graph`/`agent.store`/`agent.ingest` и читать
    `data/scenarios`; два прогона в разных процессах с равным `canonical_hash` и равным порядком
    `ExtractionError.errors` (закрывает D-1.6).
12. **Починить ветки пропуска** (D-8): `tests/test_extract.py:338,353` должны падать при
    отсутствии `data/scenarios/S9` — фикстуры в репозитории, их отсутствие значит сломанное
    окружение, а не «нечего проверять».
13. **Косметика:** склеить дубль `test_prompt_version_is_fixed`/`test_prompt_version_is_v2`;
    `StubClient` и helper'ы (`chunk`/`entity`/`relation`/`payload`) вынести в `tests/conftest.py`
    — копии уже разошлись по поведению (`deepcopy`); обновить карточку U-02 (`docs/13:163-181`)
    под поля ADR-0017 и карточку U-06 (`docs/13:318`) под `extract-v2`.

### Не проверено

* Живой вызов модели (V4/U-03): сеть в аудит не заходит по правилу промта; интеграционного теста
  нет вообще (D-10), так что «нет сети в `make test`» держится договорённостью.
* `agent/llm/cache.py`, `agent/pricing.py`, `agent/runmeta.py` — круг батча 2/11; здесь из
  `737d581` мутировался только `agent/llm/client.py` (C01–C06).
* `schemas/**`, `ontology/**`, `rules/*.yaml` не мутировались по правилу `AGENTS.md`
  («схемы меняются только с ADR»), поэтому границы `<= 60`/`<= 120` и enum статуса закреплены
  только тестами-на-схему (`test_too_many_entities_rejected`, `test_relations_limit_rejected`,
  `test_schema_v2_*`) и моим сверочным скриптом «enum схемы == `STATUS_VALUES`».
* `prompt_catalog()` с нестандартными путями к онтологии/правилам: `build_prompt` всегда берёт
  кэшированный каталог с дефолтными `ONTOLOGY_PATH`/`RULES_PATH` (`agent/extract.py:26-29,192-205`),
  отдельного контракта на это нет — мутаций не делал.
* `agent/build.py:104-116` (счётчики `AdmissionStats` из предупреждений) — круг U-13;
  пересекается с D-1.2, но мутаций я там не делал.
* Скоростная оговорка метода: на ступенях «целевой файл» и «круг» тест
  `test_prompt_is_the_same_bytes_in_every_process` исключался (`-k "not same_bytes"`, 22 с из 30 с
  круга); все 18 мутаций, дошедших до третьей ступени, прогнаны полным набором вместе с ним
  (16 «568 passed», E09/E10 — «1 failed, 168 passed» из-за `-x`).
