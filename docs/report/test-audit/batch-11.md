## Батч 11 (часть 1). U-14 `agent/build.py` + U-15 `agent/runmeta.py` + U-20 `eval/harness.py` — не зачтён (все три модуля)

Срез: `67e7461` (`67e74614448fd3f25595ced967b623dea9a71e05`), worktree
`C:\Users\German.Kavkaev\.local\share\opencode\worktree\be544c\audit-b11`,
`git rev-parse --abbrev-ref HEAD` → `HEAD` (detached, `## HEAD (no branch)`) на коммите ветки
`audit/tests`. Грязных файлов на старте: **0** (`git status --porcelain` → пусто). На финише:
снова пусто, хэши всех трёх мутируемых файлов совпадают с `HEAD` (ниже, строка «D-7 / чистота»).

Раннер: `C:\Users\German.Kavkaev\Desktop\infosec-agent\.venv\Scripts\python.exe -m pytest -o addopts="" -q
tests/test_build.py tests/test_runmeta.py tests/test_harness.py` из cwd worktree. Python 3.13.17,
pytest 9.2.0. В worktree параллельно шли другие аудиторы — время ×2–3, сравнивается **число тестов**.

| Замер | Результат |
|---|---|
| `--collect-only -q` | **65 тестов**: `test_build.py` 15 (15 функций), `test_runmeta.py` 28 (28 функций), `test_harness.py` 22 (22 функции); параметризации нет |
| свой базовый прогон (3 файла) | **65 passed, 0 skipped, 27,14 с** (повторы в нагрузке: 28,6–42,0 с) |
| пофайлово | `test_build.py` 15 passed / 13,13 с · `test_runmeta.py` 28 passed / 1,89 с · `test_harness.py` 22 passed / 24,02 с |
| полный набор после всех мутаций | **568 passed, 0 skipped, 3 warnings, 135,81 с** — совпадает с базовой линией среза |
| мутаций | **31: убито 11, выжило 20** (build 4/6, runmeta 5/4, harness 2/10) |
| детерминизм | `PYTHONHASHSEED=1` и `12345` → 65 passed оба раза |
| cwd (D-6) | из `…\AppData\Local\Temp\opencode` абсолютными путями: `rootdir: …\audit-b11`, `configfile: pyproject.toml`, **65 passed** с `-p no:cacheprovider` → круг от cwd не зависит (в отличие от `test_baseline_llm_only.py`) |
| пропуски (D-8) | `-rs` пустой во всех 35+ прогонах; `pytest.skip`/`skipif` в трёх файлах нет (`grep "pytest.skip|skipif"` → 0) |
| записи в репозиторий (D-7) | после ~35 прогонов `git status --porcelain` → пусто; `git status --porcelain --ignored=matching -- eval/results data/graph` → пусто; `eval/results` = только `.gitkeep`, `data/graph` пуст |
| сеть (D-11) | живых вызовов не было; `litellm` в круге только подменён (`test_harness.py:311,373`); маркер `llm` в круге не используется |
| `tests/`, `data/`, `ontology/`, `schemas/`, `rules/`, `docs/` | `git status --porcelain -- …` → 0 строк (ничего не менялось) |

Целостность отчёта: даты и пути сверялись побайтно через `repr()` (вывод пробы p1:
`started_at = '2026-12-09T15:30:05+00:00'`, `run_id = '20261209T153005Z__recorded__graph__t0'`,
`run_meta_path='…\\eval\\results\\20261209T153005Z__recorded__graph__t0\\run.json'`) — подмены `/` на `-`
в значениях нет. Правка каждой мутации делалась python-скриптом с `assert count == 1` и подтверждалась
`git diff --numstat` (пустой diff = мутация не засчитывается); ложных «успехов» правок и строк вида
`target: <путь> — follow the instructions within.` в выводе инструментов за этот батч не зафиксировано.

Вердикты: `agent/build.py` — **не зачтён** (выжило 6 из 10), `agent/runmeta.py` — **не зачтён**
(4 из 9), `eval/harness.py` — **не зачтён** (10 из 12).

---

### Параметр прогона → попадает ли в `run.json` → чем закреплено

Состав `run.json` снят фактическим прогоном (`agent/build.py` на S9, `now=2026-12-09T15:30:05Z`):
15 ключей — `admission, architecture, corpus_hash, max_output_tokens, model, model_version,
ontology_version, prompt_version, reasoning_effort, repeat, rules_version, run_id, scenario,
started_at, temperature`.

| Параметр | В `run.json` | Закреплено тестом |
|---|---|---|
| `run_id` | да (`20261209T153005Z__recorded__graph__t0`) | держат: `test_build.py:145,169`, `test_runmeta.py:195`, `test_harness.py:258` (только наличие файла) |
| `architecture` | да | держат: `test_build.py:170`, `test_runmeta.py:197`; `llm_only` — `test_baseline_llm_only.py:193` |
| `model` | да | держит `test_runmeta.py:198`; в build — только косвенно через точный `run_id` |
| `model_version` | да, но всегда `== model` | `test_runmeta.py:199,248` — только при **явно переданном** аргументе. Ни `agent/build.py:150-157`, ни `eval/harness.py` не передают `model_version` (grep `model_version` по `agent/`, `eval/` → только определения) → **D-1, F-13** |
| `temperature` | да (`0.0`) + тег в `run_id` | держат: `test_runmeta.py:201,296-303`. В `eval/harness.py:Config` поля нет — `Settings` подставляет 0,0 молча |
| `prompt_version` | да (`v1`) | держит `test_build.py:171`; **в harness не держит ничего** → M-H3 выжила |
| `corpus_hash` | да | держат: `test_build.py:174` (кросс-проверка summary ↔ run.json, M-B8 убита), `test_runmeta.py:213` |
| `rules_version` / `ontology_version` | да (`"1"` / `"0.1.4"`) | держат: `test_build.py:172-173`, `test_runmeta.py:202-203,156,171` |
| `started_at` | да (`'…T15:30:05+00:00'`) | держат: `test_runmeta.py:204,271-279` (UTC), `:282` (naive → отказ) |
| `repeat` | да | **поле не читает ни один тест** — только суффикс `run_id` (`test_build.py:210`, `test_harness.py:131`) |
| `scenario` | да | **тестов нет** → M-B9 выжила (`"scenario": ""` зелёный) |
| `admission` | да | **тестов нет** → M-B10 выжила (статистика refusals не пишется — зелёный) |
| `max_output_tokens` | да (`8192`) | **тестов нет** → M-R7 выжила (ADR-0017 § 4) |
| `reasoning_effort` | да (`null`) | **тестов нет** → M-R7 и M-H2 выжили (ADR-0017 § 4) |
| `canonical_hash` графа | **поля нет** | `BuildSummary.canonical_hash` никуда не сериализуется → F-4 |

Гrep по всем `tests/`: читатели `run.json` — `test_build.py:168-174` (6 полей), `test_harness.py:258-260`
(только `is_file()`), `test_baseline_llm_only.py:193-194` (2 поля). Имена
`max_output_tokens`/`reasoning_effort` в `tests/` встречаются только в `test_cache.py`,
`test_llm_client.py`, `test_settings.py` — то есть проверены чтение из env, отправка провайдеру и ключ
кэша, но **не попадание в паспорт прогона**, что и требует ADR-0017 § 4 («наравне с моделью, промптом
и температурой»).

---

### Инвариант / ошибка из карточки → тест → статус

`docs/13` § 3 U-14/U-15/U-20, `docs/01` (границы стадий), `docs/12` § 3, 5, 8, ADR-0017 § 2, 4, 5.

| Инвариант / ошибка | Тест | Статус |
|---|---|---|
| порядок стадий ingest → extract → resolve → materialize → validate → quarantine → запись | `test_build_summary_describes_run:112`, `test_build_graph_matches_golden:127` (58 троек, `canonical_hash` == золотой граф) | держат |
| `BuildInvalid` при карантине > 20% и **ни один файл не записан** | `test_build_fails_when_quarantine_is_too_big:267` + M-B6 (перенос отказа после записей) убита | держат; граница ровно 20% — **нет** (M-B2, F-11) |
| отказ по чанку → карантин + warning + прогон продолжается | `test_build_quarantines_failed_chunk_and_continues:228` | держит (`quarantined_chunks == [victim]`, `extracted == len(chunks)-1`) |
| повтор на кэше не зовёт модель и даёт тот же `canonical_hash` | `test_repeat_build_is_served_from_cache:189` (6 вызовов, далее 0) | держит |
| `use_cache=False` → живой повтор спрашивает модель заново | `test_build_without_cache_asks_the_model_again:215` (M-B5 убита) | держит **на уровне build** |
| harness обязан вызывать build с `use_cache=False` | — | **D-5, F-1: M-H1 выжила** |
| версия промпта = `extract-<prompt_version>` в ключе кэша и в каталоге фикстур | — | **D-5, F-5: M-B4 выжила** |
| `--record` пишет ответы, офлайн их воспроизводит | `test_record_dir_saves_answers_that_offline_replays:245` | держит (6 файлов, те же тройки/утверждения) |
| `--record` + `--offline` → 2 | `test_cli_refuses_record_with_offline:312` | держит |
| нет каталога сценария → 2 | `test_cli_missing_scenario_exits_2:322` | держит |
| нет каталога фикстур → 2 | — | **D-1/D-4, F-12: M-B7 выжила** |
| `SettingsError` (конфиг не готов) → 2 | — | **D-4: теста нет** (`build.py:314-316`) |
| прогон недействителен (карантин) → 3 | `test_cli_invalid_run_exits_3:331` | держит |
| карточка: «нет фикстур → 3» vs «нет фикстур → 2» в разделе CLI | код: 2 при нет каталога, 3 при карантине | **расхождение карточки** (`docs/13` 766-767 против 773) — зафиксировано, ничего не подгонялось |
| `corpus_hash`: порядок файлов не влияет, содержимое и имя — влияют, перенос корня — нет | `test_corpus_hash_ignores_order:91`, `…changes_with_content:102`, `…changes_with_path:112`, `…same_content_different_root:123` | держат (M-R2 убита) |
| общий шум (`extra_dirs`) входит в `corpus_hash`; нет каталога шума → отказ | `test_build_run_meta_hashes_shared_noise:58`, `…rejects_missing_extra_dir:75` | держат (M-R1 убита) |
| `run_id` = `<UTC ts>__<slug>__<arch>__t<temp>[__rN]`, безопасен для имени каталога | `test_build_run_meta_describes_run:188`, `…run_id_is_filesystem_safe:225` | держат (M-R5 убита, 4 теста) |
| `started_at` → UTC, обрезка до секунд, naive → отказ | `…started_at_is_utc:271`, `…rejects_naive_now:282` | UTC держат (M-R3 убита); **обрезка микросекунд не держится** (M-R4, F-16) |
| повтор `n ≥ 1` → свой `run_id`/каталог, `0`/`<0` → отказ | `test_repeat_gets_its_own_run_id:312`, `test_repeat_numbering_starts_from_one:326`, `test_build_numbered_repeat_gets_its_own_directory:202` | держат (M-R6 убита, 3 теста) |
| отсутствие каталога корпуса → `RunMetaError` с указанием пути | `test_build_run_meta_rejects_bad_input:252` | **D-2/D-5, F-10: M-R9 выжила** (исключение то, сообщение другое) |
| паспорт неизменяем, пустые поля/плохой хэш → отказ | `test_run_meta_rejects_empty_fields:342`, `…bad_hash_and_architecture:362` | держат; формат sha256 ослабляется незаметно (M-R8, F-15) |
| ADR-0017 § 4: `max_output_tokens`, `reasoning_effort` в паспорте | — | **D-1/D-10, F-2: M-R7 выжила** |
| ADR-0017 § 2: `reasoning_effort` в `eval/configs/default.yaml` | — | **D-10, F-14: ключа в конфиге нет** |
| матрица: модель × архитектура × сценарий × повтор, `run_id` различны | `test_ab_matrix_keeps_the_two_architectures_apart:213`, `test_repeats_get_distinct_runs_and_identical_findings:129` | держат |
| «не определено» ≠ ноль (`None` → пустая ячейка) | `test_mature_scenario…:74`, `test_signals…:90`, `test_summary_csv…:240`, `test_every_metric…:113` | держат (M-H6 убита 5 тестами) |
| `stability` — по повторам одного сценария и модели | `test_repeats…:133`, `test_single_run_has_no_stability…:137` | значение держится, **группировка нет** (M-H4, F-7) |
| стоимость по реестру, а не из ответа | `test_offline_run_reports_registry_cost…:266` | **D-2/D-5, F-6: M-H8 выжила** |
| учёт токенов/времени обеих веток (`combined`) | — | **D-1: M-H9 выжила** |
| gold отсутствует → метрики извлечения undefined | `test_signals…:96-97` | держат (M-H6 убита) |
| отсутствие фикстур `llm_only` → `HarnessError`, а не ноль | `test_llm_only_offline_needs_recorded_answers:148` (с `match="llm-only-v1"`) | держит |
| запись фикстур несколькими моделями → отказ | `test_recording_with_many_models_is_refused:352` | держит (M-H10 убита) |
| отказ объяснения не роняет прогон | `test_traps_scenario…:100` | **D-2: M-H11 выжила** (`explanations_failed >= 0` — тавтология) |
| `coverage` при нуле строк → undefined | — | **D-2: M-H5 выжила** |
| версии моделей и промптов фиксируются конфигом прогона (AGENTS.md) | — | **D-5, F-5/F-13: M-B4, M-H3 выжили** |
| LLM не вызывается вне `extract`/`explain`; «одинаковый вход → одинаковый результат» | `tests/test_boundaries.py`, `tests/test_determinism.py` | **D-12: файлов нет** (`glob **/conftest.py` + `glob tests/test_boundar*.py` → пусто). Мои модули вызывают модель только через `extract_chunk`/`explain`, но это не проверяется ничем |

---

### Мутации (31)

Каждая: `git status --porcelain <файл>` пуст → правка (python, `assert count == 1`) → `git diff
--numstat` непустой → прогон 65 тестов → `git checkout -- <файл>` → porcelain пуст и
`git hash-object <файл>` == `git rev-parse HEAD:<файл>` (все 31 откат подтверждён, `hash_ok=True`).

`agent/build.py` (10):

| ID | Правка | Ожидаемый убийца | Итог |
|---|---|---|---|
| M-B1 | `MAX_QUARANTINE_SHARE = 0.2` → `1.0` | тесты карантина + CLI 3 | **убита** (2 failed: `test_build_fails_when_quarantine_is_too_big`, `test_cli_invalid_run_exits_3`) |
| M-B2 | `share > MAX_QUARANTINE_SHARE` → `>=` | тест карантина 1 чанка | **выжила** → D-5 (F-11) |
| M-B3 | `warnings=sorted(warnings)` → `list(warnings)` | — | **выжила** → D-5 (контракт «warnings отсортированы», `docs/13` 744) |
| M-B4 | `_prompt_version` → константа `"extract-v1"` | тест версии промпта в кэше/фикстурах | **выжила** → D-5 (F-5) |
| M-B5 | удаление `if not use_cache: client = llm` | `test_build_without_cache_asks_the_model_again` | **убита** (1 failed) |
| M-B6 | `BuildInvalid` перенесён после записи всех четырёх файлов | `assert not …S8.ttl exists` | **убита** (1 failed) |
| M-B7 | снята ветка «нет каталога фикстур → 2» | CLI-тест кода 2 | **выжила** → D-1/D-4 (F-12) |
| M-B8 | `corpus_hash=meta.corpus_hash` → `"0" * 64` | `test_build_writes_graph_shacl_and_extractions` | **убита** (кросс-проверка summary ↔ `run.json` живая) |
| M-B9 | в `run.json` `"scenario": ""` | ассерт поля `scenario` | **выжила** → D-1 (F-2, строка 1 таблицы) |
| M-B10 | `run.json` без поля `admission` | ассерт admission-статистики | **выжила** → D-1 |

`agent/runmeta.py` (9):

| ID | Правка | Ожидаемый убийца | Итог |
|---|---|---|---|
| M-R1 | файлы `extra_dirs` не входят в хэш | `test_build_run_meta_hashes_shared_noise` | **убита** |
| M-R2 | `sorted(files)` → `files` в цикле дайджеста | `test_corpus_hash_ignores_order` | **убита** |
| M-R3 | снято `astimezone(UTC)` | `test_build_run_meta_started_at_is_utc` | **убита** |
| M-R4 | снята обрезка `.replace(microsecond=0)` | round-trip `run_id` ↔ `started_at` | **выжила** → D-5 (F-16) |
| M-R5 | `_slug` → тождество | `…run_id_is_filesystem_safe` + 3 теста | **убита** (4 failed) |
| M-R6 | суффикс `r{repeat}` не добавляется | runmeta + build + harness | **убита** (3 failed) |
| M-R7 | `max_output_tokens=…`, `reasoning_effort=…` убраны из `build_run_meta` | ассерт полей паспорта (ADR-0017 § 4) | **выжила** → D-5/D-10 (**F-2**) |
| M-R8 | `^[0-9a-f]{64}$` → `len(…) >= 16` | негативный тест формата хэша | **выжила** → D-5 (F-15) |
| M-R9 | снят `if not directory.is_dir(): raise RunMetaError("corpus", …)` | `test_build_run_meta_rejects_bad_input` | **выжила** → D-2/D-5 (F-10) |

`eval/harness.py` (12):

| ID | Правка | Ожидаемый убийца | Итог |
|---|---|---|---|
| M-H1 | `use_cache=False` → `True` в `_one` | тест, что повтор матрицы не из кэша | **выжила** → D-5 (**F-1**) |
| M-H2 | `_settings` без `reasoning_effort=config.reasoning_effort` | ассерт доведения параметра | **выжила** → D-5 (F-2) |
| M-H3 | `_settings`: `prompt_version="v1"` вместо конфига | матрица читает `prompt_version` из конфига | **выжила** → D-5 (F-5) |
| M-H4 | ключ группы stability → `(model, architecture)` | 2 сценария × 2 повтора | **выжила** → D-5 (F-7) |
| M-H5 | снят `if assessed_rows == 0: scores["coverage"] = None` | `coverage` в `metrics_undefined` | **выжила** → D-2 (F-8) |
| M-H6 | `_gold` читает файл без `is_file()` | S2/S3 без gold → падение | **убита** (5 failed) |
| M-H7 | `MeteredClient.retried` → `0` | `schema_validity < 1` при ретраях | **выжила** → D-5 (F-6) |
| M-H8 | `scores["usd"] = meter.usd` → `0.0` | ассерт стоимости по реестру | **выжила** → D-2/D-5 (F-6) |
| M-H9 | `combined` = только extract-метр (токены/время explain потеряны) | `tokens_in`, `latency_*` обеих веток | **выжила** → D-1 (F-6) |
| M-H10 | снят отказ «запись фикстур > 1 модели» | `test_recording_with_many_models_is_refused` | **убита** |
| M-H11 | снят `failed += 1` в `_explain_all` | `explanations_failed == N` | **выжила** → D-2 (F-9) |
| M-H12 | `_one_llm_only`: `repeat=0` вместо `run.repeat` | `row.repeat` в ветке A | **выжила** → D-5 |

---

### Изоляция и идентичность прогонов (главный приоритет батча)

Пробы — прямые вызовы модулей (не мутации), воспроизводятся одной командой.

1. **`run_id` слеп к параметрам прогона** (p2): четыре `Settings`, различающиеся
   `reasoning_effort` (`None`/`high`), `max_output_tokens` (8192/4000) и `prompt_version` (v1/v2) при
   одной `now` → **1 уникальный `run_id` из 4**, каталог прогона один и тот же.
   Проверка: `python …b11_probe.py p2`.
2. **Паспорт первого прогона затирается** (p5): два `build_scenario` с одним `now` и
   `max_output_tokens` 8192, затем 4096 → один и тот же `run_meta_path`, в файле
   `max_output_tokens=4096`; каталогов прогонов создано ровно один (+ `cache`).
   Проверка: `python …b11_probe.py p5`. Это прямое следствие M-R7 + состава `run_id`
   (`runmeta.py:215-223`): различие параметров в имя не входит, а `docs/13` 754-756 обещает
   неперезапись лишь «пока различается метка времени»; тесты держат только `now+1s`
   (`test_build.py:182`) и `repeat=2` (`:207`).
3. **Граф прогона не изолирован и не зафиксирован** (p3): матрица 2 модели × 2 сценария (4 прогона)
   → каталогов прогонов 4, а графов `results/graph/` — **2** (`S1.ttl`, `S2.ttl`): граф
   `deepseek-flash/S1` перезаписан `qwen-plus/S1`. Внутри каталога прогона только
   `extractions.json`, `run.json`, `shacl.json`; `canonical_hash` в `run.json` отсутствует
   (список ключей в таблице выше). Тест `test_run_matrix_writes_summary_and_per_run_files:252`
   проверяет ровно эти три файла — граф не проверяет ни один тест harness.
4. **Что даёт M-H1 на самом деле** (не «безобидная» мутация): при `use_cache=True` второй повтор
   ячейки S2 получает ответ из `results/cache` (12 файлов кэша) и отдаёт
   `tokens_in=0.0, usd=0.0, latency_p50=None, schema_validity=None`, тогда как у первого повтора
   `9600 / 0.005893 / 3400,0 / 1.0`; `stability` при этом `1.0` — то есть «копия первого ответа»
   засчитывается как независимое измерение, набор зелёный. Проверка:
   `python …b11_demo.py` (мутация применяется, прогоняется, откатывается с контролем хэша).
5. **Кэш общий для всех ячеек**: `build.py:160` кладёт кэш в `settings.runs_dir / "cache"`, а harness
   ставит `runs_dir = config.results_dir` (`harness.py:195`) — один каталог на весь прогон матрицы,
   вне каталога конкретного прогона. Держится только `use_cache=False` (M-H1 не проверяется) и
   ключом `sha256(model|prompt_version|…)` (`cache.py:26`), в который, как показал M-B4, версия
   промпта из настроек может не попадать.
6. **Продакшн-записи в репозиторий**: harness пишет `eval/results/summary.csv`,
   `eval/results/<run_id>/`, `eval/results/graph/<S>.ttl`, build — `data/graph/<S>.ttl` и
   `eval/results/<run_id>/`. Всё это под `.gitignore` (`7-9`), поэтому D-7 формально чист, но та же
   невидимость делает перезапись артефактов (пп. 2–3) молчаливой.

---

### Находки

**F-1 · D-5 · критично.** `eval/harness.py:431 use_cache=False` не закреплен тестом: M-H1 выжила
(65 passed), при этом повтор ячейки перестаёт быть измерением (см. п. 4 проб). `docs/12` § 3
(«повторы 3 на ячейку», медиана трёх) и комментарий `harness.py:429-430` утверждает обратное.
Тест `test_build.py:215` проверяет только сам параметр `build_scenario`, а не то, что матрица его
передаёт. Проверка: `python …b11_demo.py` → `repeat=2 tokens_in=0.0 usd=0.0 latency_p50=None`.
**D-5.**

**F-2 · D-1 + D-10 · критично.** ADR-0017 § 4 («`RunMeta` фиксирует `max_output_tokens` и
`reasoning_effort` в `run.json` наравне с моделью, промптом и температурой») не держится ни одним
тестом набора: M-R7 (удаление двух полей из `build_run_meta`) и M-H2 (удаление `reasoning_effort`
из `_settings`) выжили, M-B9/M-B10 (поля `scenario`, `admission`) выжили. Поля молча восстанавливаются
дефолтами `runmeta.py:60-61` (`8192`, `None`) — код «не падает», паспорт врёт. Проверка:
`python -m pytest -o addopts="" -q tests/test_build.py tests/test_runmeta.py tests/test_harness.py`
на мутации R7 → `65 passed`. **D-5.**

**F-3 · D-5 · критично.** Идентичность прогона определена только меткой временем: прогоны,
различающиеся `prompt_version`, `max_output_tokens` или `reasoning_effort`, дают один `run_id` и один
каталог, и `run.json`/`shacl.json`/`extractions.json` перезаписываются (пробы p2, p5). Для ветки
эксперимента это дыра достоверности: два «несравнимых» прогона оставляют один паспорт.

**F-4 · D-5.** Граф прогона не входит в каталог прогона и не хэшируется в паспорте: 4 прогона →
2 файла `results/graph/<S>.ttl` (p3), `canonical_hash` в `run.json` нет. Единственный артефакт,
связывающий числа с графом, — `summary.csv`, где хэша графа тоже нет (`SUMMARY_COLUMNS`).

**F-5 · D-5.** Версия промпта не держится нигде в круге: M-B4 (`_prompt_version` → `"extract-v1"`) и
M-H3 (`prompt_version="v1"` в `harness._settings`) выжили. Последствия по коду: ключ кэша
(`cache.py:26`, ADR-0017 § 5), каталог фикстур `--offline/--record` (`build.py:277`) и текст промпта
(`build.py:100`) молча разъезжаются с конфигом. Стык уже расходится фактически:
`harness.py:386` хардкодит `"extract-v1"`, а `eval/configs/default.yaml:1` и `ab.yaml:8` задают
`prompt_version: v2` (фикстуры `extract-v2` есть только для S1) → офлайн-матрица по default-конфигу
проигрывает ответы v1 под паспортом `prompt_version: v2`.

**F-6 · D-5 + D-2.** Стоимость и учёт вызовов в harness не проверяются: M-H8 (`usd = 0.0`), M-H9
(учёт explain-ветки потерян), M-H7 (`retried → 0`, то есть `schema_validity` всегда 1.0) выжили.
Ассерт-виновник — `test_harness.py:270 assert row.metrics["usd"] >= 0.0`, который проходит на любом
ненулевом и на нуле. Пороги `docs/12` § 4 `usd_per_scenario ≤ $2` и `schema_validity ≥ 0.90`
проверять нечем.

**F-7 · D-5.** `_apply_stability` (`harness.py:527-529`) группирует по `(model, architecture,
scenario)`; M-H4 (без `scenario`) выжила, потому что ни один тест не даёт две пары «сценарий ×
повтор» (`test_repeats_get_distinct_runs_and_identical_findings:129` — один сценарий). При 3 сценариях
это значит: stability можно считать по всей матрице — тесты не заметят.

**F-8 · D-2.** Ветка «`assessed_rows == 0` → `coverage` undefined» (`harness.py:306-307`) не
покрыта (M-H5 выжила); `coverage` нет в `SUMMARY_COLUMNS`, поэтому в отчёт она не попадает вообще —
«undefined вместо нуля» здесь нечем проверить.

**F-9 · D-2/D-3 · тавтологии.** `test_harness.py:108 assert row.explanations_failed >= 0` (M-H11
выжила: счётчик можно обнулить), `:270 usd >= 0.0` (M-H8), `:233-234 assert list(summary[0]) ==
list(h.SUMMARY_COLUMNS)` — сравнение константы с самой себя (спасают только `len == 18` и два
точечных чтения ячеек), `:272-273 … is not None`.

**F-10 · D-2 + D-5.** `pytest.raises` без `match=` — **24 из 29** в круге: `test_build.py` 2/2,
`test_runmeta.py` 20/22, `test_harness.py` 2/5. Доказательство цены: M-R9 (снята явная проверка
«нет каталога корпуса», `runmeta.py:194-195`) выжила — отказ приходит от `corpus_hash([])`
(«пустой корпус»), тот же тип, другое сообщение: пользователь с опечаткой в пути теряет указание
на каталог, тест зелёный.

**F-11 · D-5.** Граница порога карантина не покрыта: M-B2 (`>` → `>=`) выжила. Фикстура
`bulk_scenario` даёт 6 чанков (`ingest_scenario(...)` → 6, доля `1/6 = 0.1667`), ассерт
`test_build.py:240 assert summary.quarantine_share < 0.2` вместо точного `== 0.1667`. Случай
«ровно 20%» (5 чанков, 1 сбойный) не представлен — а `docs/12` § 5.1 формулирует порог строго как
«> 20%».

**F-12 · D-1 + D-4.** Отказные ветки CLI: M-B7 выжила — ветка «нет каталога фикстур → код 2»
(`build.py:319-324`) не покрыта; `SettingsError` (`:314-316`) тоже. Плюс расхождение самой карточки:
`docs/13` 766-767 («2 — … нет фикстур …») против 773 («нет фикстур → 3»); код даёт 2 при отсутствии
каталога и 3 при карантине (покрыто `test_cli_invalid_run_exits_3`). Источник правды — код +
`docs/13` «CLI»; правку не делал, фиксирую находкой.

**F-13 · D-1.** `model_version` — мёртвая проводка: аргумент есть (`runmeta.py:176,228`), ни один
вызывающий (`agent/build.py:150-157`, `eval/harness.py`) его не передаёт, в `eval/configs/models.yaml`
поля версии нет. Итог: `model_version == model` во всех паспортах (p1, p3), а `docs/12` § 8 обещает
«версия фиксируется в `run_id`, при смене версии прогон помечается как несовместимый» — при молчаливом
обновлении весов провайдером прогоны неразличимы.

**F-14 · D-10.** ADR-0017 § 2 указывает `reasoning_effort` в `eval/configs/default.yaml` — ключа нет
ни в `default.yaml`, ни в `ab.yaml` (`grep reasoning_effort eval/configs` → 0). В `Config` нет также
`max_output_tokens` и `temperature` (`harness.py:77-94`), поэтому матрица не может ни задать бюджет,
ни зафиксировать его отличием: `Settings` подставляет `8192`/`0.0` молча
(`settings.py:46,48`).

**F-15 · D-5 (низкий).** Формат `corpus_hash` ослабляется незаметно: M-R8 (`^[0-9a-f]{64}$` →
`len >= 16`) выжила — sha1-подобный хэш проходит валидацию.

**F-16 · D-5 (средний).** Обрезка микросекунд не держится: M-R4 выжила, потому что во всех тестах
`now` уже с `microsecond=0` (`NOW` в `test_runmeta.py:25`, `test_build.py:25`). В проде
`now=datetime.now(UTC)` (`runmeta.py:209`) всегда с микросекундами, и без обрезки `run_id` (секунды)
перестаёт сходиться с `started_at` — ровно тот инвариант, который назван в `docs/13` 840-842.

**F-17 · D-12 (сквозной, повторяется с прошлой волной).** `tests/test_boundaries.py` и
`tests/test_determinism.py` отсутствуют, хотя `docs/13` § 6 обещает их; вопрос «кто проверяет запрет
LLM вне `extract`/`explain`» для моих модулей открыт: `build.py:18-24` и `harness.py:27-33` импортируют
`LiteLLMClient` напрямую.

**F-18 · риск D-11 (не подтверждён мутацией).** «Живые» тесты harness подменяют ровно
`litellm.completion` (`test_harness.py:311,373-378`) и не имеют ни маркера `llm`, ни сетевого
guard-а (`tests/conftest.py` — 10 строк, фикстуры `root`). Если точка вызова в `LiteLLMClient`
сменится (`acompletion`, `openai.Stream`), эти тесты уйдут в сеть внутри `make test`. Проверка
статикой: `grep "mark.llm" tests/` → 0 совпадений.

**Повторение типичных дефектов прошлой волны (проверено, не открыто заново).** Зелёного через
`pytest.skip` нет (0 пропусков); `pytest.raises` без `match=` — есть (F-10); «детерминизм» двумя
вызовами в одном процессе — есть в мягком виде: `test_build_run_meta_is_deterministic:216` и
`test_repeat_build_is_served_from_cache:189` сравнивают два вызова в одном процессе и не
перезапускают процесс с другим `PYTHONHASHSEED` (снимок выше: внешние seed-прогоны зелёные, но
тестом это не закреплено); `tests/test_boundaries.py`/`test_determinism.py` — по-прежнему нет.

---

### Чинить (по риску)

1. **Тест, что матрица вызывает сборку без кэша** (F-1): в `test_harness.py` прогнать `repeats=2` с
   клиентом-счётчиком и потребовать `tokens_in > 0` и `latency_p50_ms is not None` у **обоих**
   повторов. Проверка: M-H1 (`use_cache=True`) обязана покраснуть.
2. **Паспорт держит параметры вызова** (F-2): в `test_build.py::test_build_writes_graph_shacl_and_extractions`
   добавить `assert meta["max_output_tokens"] == 8192` и `assert meta["reasoning_effort"] is None`,
   плюс кейс с `reasoning_effort="low"`, где `meta["reasoning_effort"] == "low"`; аналогично
   `scenario` и `admission` (M-B9, M-B10). Проверка: M-R7, M-B9, M-B10 краснеют.
3. **Идентификатор прогона различает параметры** (F-3): включить в `run_id` (или в имя каталога
   прогона) `prompt_version` и отпечаток генерации, либо явно тестировать отказ/новый каталог при
   совпадении `run_id` и различном паспорте. Проверка: проба p2 (`4 варианта → 4 run_id`), p5.
4. **Граф прогона изолирован и опечатан** (F-4): писать копию графа в каталог прогона и поля
   `canonical_hash` + `graph_path` в `run.json`; тест — после матрицы 2 модели × 1 сценарий в каждом
   каталоге прогона есть свой `.ttl` с разными/своими хэшами. Проверка: p3 (графов == прогонов).
5. **Версия промпта из конфига** (F-5): `_clients` обязан строить `"extract-" + config.prompt_version`
   (сейчас хардкод `harness.py:386`); тест — офлайн-матрица с `prompt_version="v2"` читает
   `extract-v2/…` и падает `HarnessError`, если каталога нет. Проверка: M-B4, M-H3 краснеют.
6. **Стоимость и учёт обеих веток** (F-6): заменить `assert usd >= 0.0` на
   `pytest.approx(registry.cost_usd(model, tokens_in=…, tokens_out=…))`, добавить кейс с
   повтором схемы (`retried > 0` → `schema_validity < 1`) и ассерт, что токены explain-ветки входят в
   `tokens_in`. Проверка: M-H7, M-H8, M-H9 краснеют.
7. **`stability` по сценариям** (F-7): матрица `scenarios=["S2","S3"], repeats=2` и ассерт, что
   значение stability для S2 ≠ stability для S3 (или что группы разные). Проверка: M-H4 краснеет.
8. **`coverage` при нуле строк → undefined** (F-8): ассерт `"coverage" in row.metrics_undefined`
   на сценарии с `assessed_rows == 0`. Проверка: M-H5 краснеет.
9. **`explanations_failed` — точное число** (F-9): на S3 заменить `>= 0` на `== 6`
   (`test_traps_scenario…:108`). Проверка: M-H11 краснеет.
10. **`match=` для отказов, где сообщение — часть контракта** (F-10): минимум
    `test_build_run_meta_rejects_bad_input` (`match="нет каталога корпуса"`, `"пустой корпус"`,
    `"допустимо graph\\|llm_only"`), `test_build_run_meta_rejects_missing_extra_dir`
    (`match="нет каталога шума"`), `test_run_meta_rejects_empty_fields` (`match=name`).
    Проверка: M-R9 краснеет.
11. **Граница порога карантина** (F-11): сценарий на 5 чанков с 1 сбойным → `share == 0.2` и
    прогон **валиден** (`docs/12` «> 20%»), плюс ассерт `quarantine_share == 0.1667` вместо `< 0.2`.
    Проверка: M-B2 краснеет.
12. **Ветки CLI-отказа** (F-12): тест на отсутствие каталога фикстур → код 2 и текст «нет каталога
    фикстур»; тест на `SettingsError` → код 2. Проверка: M-B7 краснеет.
13. **`model_version` из реестра** (F-13): поле версии в `eval/configs/models.yaml` →
    `build_run_meta(model_version=…)` из harness/build + ассерт в паспорте; иначе — правка
    `docs/12` § 8 (обещание снять). Проверка: `grep model_version agent/build.py eval/harness.py`.
14. **`reasoning_effort`/`max_output_tokens` в конфиге матрицы** (F-14): ключи в `default.yaml` +
    поля в `Config` + ассерт, что они доходят до `run.json`. Проверка: M-H2 краснеет.
15. **Обрезка до секунд** (F-16): кейс `now=datetime(..., microsecond=123456)` →
    `meta.started_at.microsecond == 0` и `parse_run_id(meta.run_id).started_at == meta.started_at`.
    Проверка: M-R4 краснеет.
16. **Формат хэша** (F-15): кейс `corpus_hash="a"*40` → `RunMetaError`. Проверка: M-R8 краснеет.
17. **Сквозные файлы из `docs/13` § 6** (F-17): `tests/test_boundaries.py` (AST: запрет импортов
    LLM в `assess`/`graph`/`meta`/`compile`) и `tests/test_determinism.py` (два процесса, разные
    `PYTHONHASHSEED`, равные `canonical_hash`).
18. **Сетевой guard** (F-18): фикстура в `tests/conftest.py`, запрещающая исходящие сокеты, плюс
    маркер `llm` на всех тестах, которые достраивают `LiteLLMClient`.

---

### Не проверено

- Живые вызовы модели и `--record`/`record_fixtures` в живом режиме (запрещено регламентом);
  `agent/explain --record` (U-13) — не трогал.
- `agent/llm/cache.py` и `agent/llm/client.py` (юниты U-03/U-04, батч 2): ветки, в которые упираются
  F-1/F-5/F-18, мутировал — только в своих трёх файлах.
- `eval/metrics.py`, `eval/dataset.py`, `eval/baselines/llm_only.py` — только стыки вызова из
  harness (M-H5, M-H7, M-H8); тела функций — батч 13.
- `agent/validate.py`, `agent/graph.py`, `agent/store.py` — стык «build → validate/graph» проверен
  только золотым `canonical_hash` (`test_build_graph_matches_golden`).
- Параллельный запуск двух матриц (коллизия `run_id` в одну секунду при одинаковых параметрах) —
  не моделировался; F-3 показан на совпадении параметров, а не на гонке процессов.
- Отсутствие gold для S2/S3 (`data/gold/` не трогал) — поведение «undefined вместо нуля» принято как
  есть и подтверждено M-H6.
- Покрытие (`pytest-cov`) не снимал; `make lint`/`ruff` не запускал (правки откатаны, файлов не менял).
- `data/gold/**`, `ontology/**`, `schemas/**`, `rules/*.yaml`, `docs/**` не мутировались и не
  изменялись.

### Целостность и вердикты

`git -C <worktree> status --porcelain` → пусто; `git hash-object` == `git rev-parse HEAD:<файл>` для
`agent/build.py` (`861f75f0…`), `agent/runmeta.py` (`1963b557…`), `eval/harness.py` (`11c04938…`);
`git status --porcelain -- tests/ data/ ontology/ schemas/ rules/ docs/` → 0 строк; полный набор
после финального отката — **568 passed, 0 skipped**.

| Модуль | Мутаций | Убито | Выжило | Вердикт |
|---|---|---|---|---|
| U-14 `agent/build.py` | 10 | 4 | 6 (B2, B3, B4, B7, B9, B10) | **не зачтён** |
| U-15 `agent/runmeta.py` | 9 | 5 | 4 (R4, R7, R8, R9) | **не зачтён** |
| U-20 `eval/harness.py` | 12 | 2 | 10 (H1–H5, H7–H9, H11, H12) | **не зачтён** |
| Батч 11 (часть 1) | 31 | 11 | 20 | **не зачтён** |

Что держится и снято с подозрений: порядок стадий и золотой граф (58 троек, `canonical_hash`),
порог карантина и «нет файлов при `BuildInvalid`» (M-B1, M-B6), параметр `use_cache` на уровне
`build_scenario` (M-B5), запись/воспроизведение фикстур `--record`, кросс-проверка `corpus_hash`
summary ↔ `run.json` (M-B8), UTC и санитайз `run_id` (M-R3, M-R5), суффикс повтора (M-R6),
`extra_dirs` в хэше и порядок ключей (M-R1, M-R2), «gold нет → undefined» (M-H6), отказ записи
фикстур несколькими моделями (M-H10), коды возврата CLI 0/2/3 (кроме ветки «нет каталога фикстур»).
