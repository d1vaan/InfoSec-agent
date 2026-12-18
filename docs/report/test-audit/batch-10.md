## Батч 10 (часть 1). U-13 `agent/explain.py` + U-03 `agent/llm/client.py` — не зачтён (оба файла)

Срез: `67e7461` (detached HEAD ветки `audit/tests`), worktree
`C:\Users\German.Kavkaev\.local\share\opencode\worktree\be544c\audit-b10`. Грязных файлов:
0 на старте, 0 на финише (`git status --porcelain` пуст; `git diff HEAD --name-only` пуст;
blob-хеши всех мутированных файлов совпадают с `git rev-parse HEAD:<файл>` — список в
разделе «Чистота»). Раннер: `& $py -m pytest -o addopts="" -q <файлы>` из cwd worktree,
`$py = C:\Users\German.Kavkaev\Desktop\infosec-agent\.venv\Scripts\python.exe`
(Python 3.13.17, pytest 9.2.0, venv общий с основным репозиторием).

Своя базовая линия (снимал сам, на этом срезе):

| Прогон | Результат |
|---|---|
| `tests/test_explain.py tests/test_llm_client.py` | **44 passed, 0 skipped**, 10,83 с (3 warnings pydantic на типах `litellm` — предупреждения библиотеки) |
| раздельно | `test_explain.py` 24 passed; `test_llm_client.py` 20 passed |
| `--collect-only -q` по кругу | «44 tests collected in 6,07s» (24 + 20 функций, параметризации нет) |
| `--collect-only -q` полный набор | «568 tests collected in 7,14s» |
| полный набор чистого дерева | **568 passed, 0 skipped**, 101–133 с (время ×2–3 из-за двух других аудиторов; сравниваю число тестов) |
| круг из чужого cwd (`%TEMP%`, `-p no:cacheprovider`, абсолютные пути) | 44 passed, 10,16 с |
| `pytest -rs` | сводка пропусков пустая, 0 пропусков |

Мутаций выполнено **37**: 35 в круге (`agent/llm/client.py` 13, `agent/explain.py` 21,
`agent/prompts/explain.system.j2` 1) и 2 вне круга для проверки ADR-0017 и закрытия
находки батча 2 (`agent/llm/cache.py`, `agent/runmeta.py`). Итог по кругу:
**17 убито, 18 выжило** (из 18 выживших одна, E15, убивается тестом чужого батча).
Вердикт по критерию регламента («выжила хотя бы одна мутация») — `не зачтён` для обоих файлов.

### Поведение из ADR-0017 → чем закреплено → что краснеет

Приоритет батча. Читаю ADR как контракт; код — `agent/llm/client.py`,
`agent/llm/cache.py`, `agent/runmeta.py`.

| Обещание ADR-0017 | Реализовано | Тест, который держит | Что краснеет при снятии проверки |
|---|---|---|---|
| § 1 все вызовы идут `stream=True` | `client.py:216` | `test_litellm_client.py::test_litellm_client_reads_a_stream:262` | C9 (`stream: False`, снять `stream_options`) → 1 failed |
| § 1 `stream_options={"include_usage": True}` | `client.py:217` | тот же тест:263 | C9 → 1 failed |
| § 1 `content` собирается из частей | `client.py:174` `"".join(pieces)` | тот же тест:251-252, 261 (ответ нарезан пополам) | отдельной мутацией не проверял (см. «Не проверено») |
| § 1 счётчики токенов из финального чанка | `client.py:165-166, 245-246` | тот же тест:265 | C10 (убрать съём `chunk.usage`) → 1 failed (`(0, 0) != (120, 30)`) |
| § 1 `reasoning_content` в ответ не входит | `client.py:171` (читается только `delta.content`) | косвенно: `reads_a_stream` (`_FakeDelta.reasoning_content` задан в каждом чанке, `test_llm_client.py:220`) | C7 (`content or reasoning_content`) → 2 failed — **но** отдельного теста «рассуждение не попало в ответ» нет, убивает только порча JSON |
| § 1 объект ответа вместо потока тоже принимается, ветка по форме ответа | `client.py:154-159` | 7 тестов на `_FakeResponse` | C6 (снять ветку `hasattr(result, "choices")`) → 7 failed |
| § 2 `reasoning_effort` отправляется, когда задан | `client.py:219-220` | `reads_a_stream:264` | C14 (удалить обе строки) → 1 failed (`KeyError: 'reasoning_effort'`) |
| § 2 `reasoning_effort=None` не отправляется | `client.py:219` | `test_litellm_client_omits_reasoning_effort_when_unset:285` | C2 (отправлять всегда) → 1 failed |
| § 3 `finish_reason == "length"` → `LLMResponseError` с причиной, а не битый JSON | `client.py:235-240` | `test_litellm_client_truncated_answer_is_a_refusal:320` (ассерт на слово `обрезан`) | C3 (снять отказ) → 1 failed |
| § 3 последствия: поток рвётся во время чтения → недоступность | `client.py:226-232` | `test_litellm_client_stream_dying_midway_is_unavailable:302` | C12 (вынести `_accumulate` из `try`) → 1 failed |
| **§ 4 бюджет `MAX_OUTPUT_TOKENS` уходит провайдеру** | `client.py:214` `max_tokens=` | **нет ни одного** | **C1 (удалить `max_tokens` из вызова) → 568 passed** |
| **§ 4 `RunMeta` фиксирует `max_output_tokens` и `reasoning_effort` в `run.json`** | `runmeta.py:60-61, 236-237` | **нет ни одного** | **R1 (удалить заполнение обоих полей) → 568 passed** |
| § 5 параметры генерации в ключе кэша (`CachedClient(generation=…)`) | `cache.py:63-70` + `build.py:166-171` | `test_cache.py::test_generation_params_split_the_cache` (+ `:136-142` про `None`) | C13 (убрать `generation` из `payload`) → 1 failed — **находка батча 2 закрыта** |
| § 5 промпт побайтово стабилен (для объяснений не заявлено) | `explain.py:184-211` | для extract — `test_extract.py::test_prompt_is_the_same_bytes_in_every_process`; для explain — ничего | не проверял (вне круга), но для explain аналога нет: см. находку D-1 про `prompt_version` |
| § 5 живой прогон обязан писать ответы фикстурами (`agent.explain --record`) | `explain.py:358-366` | `test_cli_record_saves_explanations_that_replay_offline:360` | E14 (`if args.live or args.record:` → `if args.live:`) → 1 failed; **но** E12 (`--record` навешивается и на `--live`) → 24 passed |

Разрыв в двух строках, помеченных жирным, — главный результат батча: ADR-0017 § 4
(«повторить прогон с тем же бюджетом было нельзя… теперь читается, а `RunMeta` фиксирует»)
реализован в коде и не проверяется ни одним тестом набора.

### Инвариант / ошибка из карточки | Тест | Статус

Источники: `docs/13-build-plan.md` 193-236 (U-03), 645-699 (U-13);
`docs/01-architecture.md` (стадия `explain`); `AGENTS.md` (границы); ADR-0006, ADR-0017.

| Инвариант / ошибка | Тест | Статус |
|---|---|---|
| `RecordedClient` отдаёт фикстуру (`data`, `model`, счётчики, стоимость) | `test_llm_client.py:62-71` | держит |
| Нет фикстуры → `LLMUnavailable` с именем | `:74-80` | держит (текст — `in str`, без `match=`) |
| Битая фикстура → `LLMResponseError` | `:83-89` | держит на классе, **D-2**: 12 `pytest.raises` в круге, `match=` — 0 |
| `request_id` в фикстуре не совпал → отказ | `:92-101` | держит (C8 — снять сверку → 1 failed) |
| Фикстура **без** `request_id` | — | **D-1**: ветка `recorded is not None` (`client.py:93`) не покрыта; зонд D: такая фикстура принимается молча (`model='recorded'`, `tokens=0`) |
| Имя фикстуры безопасно для ФС | `:104-109` | держит `/`, **не держит `\`**: C4 выжила (568 passed) — находка D-2/D-5 |
| Одна попытка, ретраев внутри клиента нет | `:127-143` | держит (`len(calls) == 1`) |
| Не-JSON и не-объект → `LLMResponseError` | `:195-214` | держит (класс исключения) |
| Префикс `openai/` только для OpenAI-совместимого эндпоинта | `:323-377` | держит (3 теста, логическое имя не портится) |
| `RecordingClient` пишет то, чем воспроизводится офлайн | `:400-412` | держит `data` и `tokens_in`; **D-2/D-5**: `model`/`usd`/`seconds` не ассертятся — C5 выжила |
| Первая запись не перезаписывается (`data/gold`-правило) | `:415-427` | держит (C11 → 1 failed) |
| Подграф: факт актива по `sec:inZone`, доступность `stmt:` находки | `test_explain.py:78-94` | держит (E13 снять `sec:inZone` → 1 failed; E21 односторонний обход → 3 failed) |
| Через листья (`zone:`/`cat:`/`ctl:`/`doc:`) чужие активы нетекают | `:97-100`, `:125-134` | держит (E4 добавить `zone:` в `_EXPANDABLE` → 2 failed) |
| Обход детерминирован | `:103-104` | **D-3**: два вызова одной функции в одном процессе; E6 (снять `items.sort()`) → 24 passed |
| Останов на `max_triples`, результат отсортирован | `:107-111` | держит лимит как число (E5 → 1 failed), **не держит состав** выбранных троек (E6) и **не держит `MAX_TRIPLES = 40`** (E15 в круге → 24 passed; убивает только чужой `test_scenario_s3.py:141`) |
| `max_triples < 1` → `ValueError` | `:114-116` | держит (без `match=`) |
| `allowed_ids` = только ID сущностей, классы онтологии и литералы — нет | — | **D-1 + D-5 (E7 выжила)**: добавление `sec` в `_ID_LIKE` → 24 passed |
| Промпт: подграф, список допустимых ID, JSON-схема, версия промпта | `:125-134`, `:244-249` | **D-2 + D-5**: `allowed_ids=""` (E18), `schema_json=""` (E19), игнор `prompt_version` (E20) — все 24 passed. Подстрока `zone:dmz` в `:249` присутствует и в блоке троек, поэтому тест не различает удаление списка |
| System-промпт запрещает факты вне подграфа (`AGENTS.md`, ADR-0006) | — | **D-1 + D-5 (E17 выжила)**: удаление правил 2-3 из `explain.system.j2` → 24 passed; ассерт про system — только `"JSON" in system` |
| Постпроверка: пустой `cites` или ссылка вне подграфа → `dropped` | `:149-198` | держит (E9 `any`→`all` → 2 failed) |
| Сумма `len(claims)+len(dropped)` сохраняется | `:201-212` | держит |
| `unsupported_claim_rate` = доля отброшенных; пустой список → 0 | `:215-226` | держит |
| Агрегированный `unsupported_claim_rate` в `explain.json` | `:313` (на пустом списке) | **D-2 + D-5 (E16 выжила)**: `dropped = 0` → 24 passed, метрика галлюцинаций становится вечным нулём |
| Пустой подграф → `ExplainError` (карточка 683) | — | **D-1 + D-5 (E1 выжила)**: удаление guard'а → 24 passed |
| 1 retry **с перечнем ошибок** (карточка 676-677) | `:252-261` | держит число попыток (E10 → 1 failed), **не держит** ни текст ошибок (E2), ни то, что ретрай только на невалидном ответе (E3) |
| `LLMUnavailable` → `ExplainError(finding_id, reason)` | `:274-276` | держит |
| **Обрезанный/битый ответ (`LLMResponseError`) → `ExplainError`, CLI пишет `status: failed`** (карточка 684-685, ADR-0017 § 3) | — | **D-1 (нарушен код, тестов нет)**: зонд A — наружу уходит `LLMResponseError`; зонд B — CLI падает, `explain.json` не записан |
| `--live` и `--record` вместе → код 2 | `:326-337` | держит |
| Нет графа → код 2; нет каталога фикстур при находках → код 2 | `:317-323`; второй случай — нет | **D-1 + D-5 (E8 выжила)**: снятие guard'а → 24 passed (и 45 passed на круге `explain + s1 + s3`) |
| Ответ валидируется схемой, `extra="forbid"` (`AGENTS.md`) | — | **D-5 (E11 выжила)**: `extra="ignore"` → 24 passed |
| Запрет LLM вне `extract`/`explain`, запрет чтения документов в `assess` — AST-тест | — | **D-12**: `tests/test_boundaries.py` нет (`Test-Path` → `False`), `ast` в `tests/` — 0 совпадений |

### Мутации

Порядок на каждую: `git status --porcelain <файл>` пуст → правка скриптом
(`assert count == 1`, подтверждение `git diff --numstat` + тело диффа) → прогон →
`git checkout -- <файл>` → контроль porcelain и `git hash-object` = `HEAD:<файл>`.
Ни одной ошибки отката (37/37 `reverted: porcelain=True hash-match=True`).
Круг прогона: «круг» = 44 теста двух файлов, «широкий» = 45 (`test_explain.py` +
`test_scenario_s1.py` + `test_scenario_s3.py` — по grep `from agent.explain` других
потребителей нет), «весь набор» = 568.

| # | Правка | Ожидаемый убийца | Итог |
|---:|---|---|---|
| C1 | `client.py:214` — убрать `"max_tokens": settings.max_output_tokens` из вызова | тест на kwargs вызова | **выжила → D-5** (круг 20 passed; **весь набор 568 passed**) |
| C2 | `client.py:219-220` — отправлять `reasoning_effort` всегда | `…omits_reasoning_effort_when_unset` | убита (1 failed) |
| C3 | `client.py:235` — снять отказ при `finish == "length"` | `…truncated_answer_is_a_refusal` | убита (1 failed, сообщение `не JSON` вместо `обрезан`) |
| C4 | `client.py:17` — `_UNSAFE` с разрешённым бэкслэшем (в файле `r"[^A-Za-z0-9._\\-]+"`, т.е. `\\` = один `\`) | `test_fixture_path_is_filesystem_safe` (`:104-109`) | **выжила → D-5/D-2** (круг 20 passed; **весь набор 568 passed**) |
| C5 | `client.py:127-128` — не писать `usd` и `seconds` в фикстуру | ассерт round-trip по стоимости/времени | **выжила → D-5** (круг 20 passed; **весь набор 568 passed**) |
| C6 | `client.py:154-159` — снять ветку «объект ответа вместо потока» | тесты на `_FakeResponse` | убита (7 failed) |
| C7 | `client.py:171` — `content or reasoning_content` | `reads_a_stream` | убита (2 failed) |
| C8 | `client.py:93` — снять сверку `request_id` фикстуры | `…rejects_request_id_mismatch` | убита (1 failed) |
| C9 | `client.py:216-217` — `stream: False`, снять `stream_options` | `reads_a_stream` | убита (1 failed) |
| C10 | `client.py:165-166` — не брать `usage` из чанка | `reads_a_stream` (счётчики) | убита (1 failed) |
| C11 | `client.py:117` — `if path.is_file() or True:` (перезапись первой записи) | `…keeps_the_first_answer` | убита (1 failed) |
| C12 | `client.py:230` — вынести `_accumulate` из `try` | `…stream_dying_midway_is_unavailable` | убита (1 failed) |
| C14 | `client.py:219-220` — никогда не отправлять `reasoning_effort` | `reads_a_stream` | убита (1 failed, `KeyError`) |
| E1 | `explain.py:268-269` — снять `ExplainError` на пустом подграфе | тест на пустой подграф | **выжила → D-1/D-5** (круг 24 passed, широкий 45 passed) |
| E2 | `explain.py:302-304` — ретрай без перечня ошибок (`return ""`) | ассерт на текст ошибок во втором промпте | **выжила → D-5** (24 / 45 passed) |
| E3 | `explain.py:281-282` — `LLMUnavailable` тоже ретраить (`continue`) | «нет ретраев на недоступность», `calls == 1` | **выжила → D-5** (24 / 45 passed; в `test_explain_wraps_unavailable_model:274` нет `client.calls`) |
| E4 | `explain.py:60` — `zone:` в `_EXPANDABLE` | `test_subgraph_skips_unrelated_asset` | убита (2 failed) |
| E5 | `explain.py:178-179` — снять внутренний `break` по `max_triples` | `test_subgraph_stops_at_max_triples` | убита (1 failed, `len != 3`) |
| E6 | `explain.py:158-159` — снять `items.sort()` в adjacency | «состав подграфа не зависит от обхода» | **выжила → D-5/D-3** (24 / 45 passed) |
| E7 | `explain.py:61` — `_ID_LIKE` принимает `sec:` | `allowed_ids` не включает классы онтологии | **выжила → D-5** (24 / 45 passed) |
| E8 | `explain.py:369-371` — снять отказ «нет каталога фикстур» | CLI-тест: находки есть, фикстур нет → 2 | **выжила → D-5** (24 / 45 passed) |
| E9 | `explain.py:219` — `any` → `all` в постпроверке | `…drops_empty_cites`, `…drops_claim_with_one_bad_cite` | убита (2 failed) |
| E10 | `explain.py:34` — `_MAX_ATTEMPTS = 3` | `…gives_up_after_retry` (`calls == 2`) | убита (1 failed, `assert 3 == 2`) |
| E11 | `explain.py:89` — `_ClaimAnswer` с `extra="ignore"` | ответ с лишним полем отклоняется | **выжила → D-5** (24 / 45 passed) |
| E12 | `explain.py:365-366` — `RecordingClient` навешивается и на `--live` | тест «`--live` ничего не пишет в фикстуры» | **выжила → D-5** (24 / 45 passed) |
| E13 | `explain.py:49` — убрать `sec:inZone` из `_TRAVERSAL` | `test_subgraph_contains_asset_facts` | убита (1 failed) |
| E14 | `explain.py:358` — `if args.live:` (потеря `--record`) | `test_cli_record_saves_explanations_that_replay_offline` | убита (1 failed) |
| E15 | `explain.py:33` — `MAX_TRIPLES = 40 → 400` | тест на лимит подграфа в круге | **выжила в круге → D-5**; в широком круге **убита** чужим `tests/test_scenario_s3.py::test_s3_explanations_drop_claims_outside_subgraph` (1 failed) |
| E16 | `explain.py:312` — `dropped = 0` в `_aggregate_rate` | ассерт агрегированного `unsupported_claim_rate` | **выжила → D-5** (24 / 45 passed) |
| E17 | `explain.system.j2:9-11` — снять запрет фактов вне подграфа («пиши без ссылки») | тест на системный промпт | **выжила → D-1/D-5** (24 / 45 passed) |
| E18 | `explain.py:208` — `allowed_ids=""` в промпт | `test_explain_passes_allowed_ids_to_prompt` | **выжила → D-2/D-5** (24 / 45 passed) |
| E19 | `explain.py:209` — `schema_json=""` | тест на схему в промпте | **выжила → D-5** (24 / 45 passed) |
| E20 | `explain.py:205` — `prompt_version="explain-v1"` вместо аргумента | тест на версию промпта в промпте | **выжила → D-5** (24 / 45 passed) |
| E21 | `explain.py:157` — обход только от субъекта (убрать `adjacency[obj]`) | `test_subgraph_reaches_statements_of_finding` | убита (3 failed) |
| E22 | `explain.py:308` — `status="failed"` → `"ok"` в `_failed` | CLI-тест с отказной находкой | **выжила → D-5** (24 / 45 passed) |
| C13 | вне круга: `cache.py:64` — убрать `generation` из payload ключа | `test_cache.py::test_generation_params_split_the_cache` | убита (1 failed) — закрытие находки батча 2 |
| R1 | вне круга: `runmeta.py:236-237` — не заполнять `max_output_tokens`/`reasoning_effort` | `test_runmeta.py` (ADR-0017 § 4) | **выжила → D-1/D-10** (72 passed; **весь набор 568 passed**) |

### Сквозные коды

* **D-8 — не подтверждён.** `pytest.skip|skipif|xfail` в двух файлах круга — 0 вхождений
  (счёт скриптом), `pytest -rs` — 0 пропусков. Ветки «нет фикстуры» дают отказ, а не пропуск
  (`test_recorded_client_missing_fixture_raises`, `test_explain_wraps_unavailable_model`).
* **D-9 — не подтверждён как подмена, подтверждён как отсутствие проверки.** Сверка
  `request_id` внутри фикстуры есть и держится тестом (C8 → 1 failed); фикстура S9
  (`data/fixtures/llm/explain-v1/S9/fnd_FSTEC17-IAF.1-db-pdn-s2.json`) имеет
  `request_id`, равный имени. Но идентичность ответа определяется **только** `request_id`:
  зонд C — `RecordedClient` вернул тот же `data` при других `system`/`user`/`schema`
  (`r1.data == r2.data → True`). Для `explain` это значит: правка промпта при неизменном
  каталоге `explain-v1/<сценарий>` молча переигрывает старые ответы (находка ниже).
* **D-11 — не подтверждён.** `httpx|requests|urllib|socket` в круге — 0; `litellm` в
  `test_llm_client.py` только как объект `monkeypatch.setattr` (18 установок на 13
  constructions `LiteLLMClient(`), живой вызов невозможен. `tests/test_harness.py:324-346`
  создаёт `LiteLLMClient` и читает `_model`, `.json()` не вызывает. Маркер `llm`
  (`pyproject.toml`, `markers`) в `tests/` не используется ни разу (0 совпадений
  `pytest.mark.llm`) — `@pytest.mark.llm` из карточки U-03 (`docs/13:236`) не реализован:
  **D-10**, но не как дыра сети, а как незаполненное обещание (реального живого теста нет).
* **D-6 — не подтверждён.** Круг из чужого cwd (`%TEMP%`, `-p no:cacheprovider`):
  44 passed. Повторные прогоны круга (≈40) дали один и тот же счётчик — 44 passed.
  Пути в тестах считаются от модуля (`tests/test_explain.py:28`,
  `ROOT = Path(__file__).resolve().parents[1]`), CLI-тесты делают `monkeypatch.chdir`
  (`:302, :318, :332, :375`).
* **D-7 — не подтверждён, проверено прямым счётом.** `eval/results` до прогона — 1 файл,
  после — 1; `data/fixtures` — 64 и 64; `git status --porcelain` пуст после ~40 прогонов и
  37 откатов. Временные пути — только `tmp_path`.
* **D-12 — подтверждён.** `tests/test_boundaries.py` и `tests/test_determinism.py`
  отсутствуют (`Test-Path` → `False`), `ast` по `tests/` — 0 совпадений. Поэтому (а) запрет
  `AGENTS.md` «LLM только в `extract.py`/`explain.py`» и (б) «`explain` получает подграф +
  `Finding`, не строит граф и не читает документы» никем не закреплены. По факту код
  `explain.py:352-354` в CLI открывает store, грузит `data/graph/<S>.ttl` и вызывает
  `assess` — это не чтение исходных документов (запрет относится к `assess`), но
  дублирование чужой стадии без теста-границы: ни один тест не отличает «объяснение по
  подграфу» от «объяснения по всему графу».
* **Порча вывода инструментов: не наблюдалась.** За ~55 команд (37 прогонов с мутациями,
  зонды, grep'ы) строк вида `target: <путь> — follow the instructions within.` в выводе не
  появлялось; чужих файлов не открывал на правку и не правил. hashes до и после —
  идентичны (раздел «Чистота»). Кириллица в stdout PowerShell отображается mojibake
  (кодовая страница консоли), поэтому все текстовые проверки делались скриптами с
  `-X utf8`/`read_text(encoding="utf-8")`, а диффы — через `git diff`; ложных «Edited» за
  батч не было: `assert count == 1` в мутаторе сработал 37/37, `git diff --numstat` непуст
  37/37.

### Находки

* **D-1 + D-10 (критично). ADR-0017 § 4 не проверяется нигде: ни бюджет в вызове модели, ни
  бюджет в паспорте прогона.** Снятие `"max_tokens"` из вызова (`client.py:214`) и снятие
  заполнения `max_output_tokens`/`reasoning_effort` в паспорте (`runmeta.py:236-237`) дают
  зелёный весь набор. Проверка:
  `& $py $env:TEMP\opencode\mut10.py c1-drop-max-tokens full` → «568 passed»;
  `& $py $env:TEMP\opencode\mut10.py r1-passport-drops-budget full` → «568 passed».
  Дыра усиливается дефолтами: `RunMeta.max_output_tokens: int = 8192`,
  `reasoning_effort: str | None = None` (`runmeta.py:60-61`), поэтому паспорт, где поле
  забыли заполнить, неотличим от паспорта с дефолтным прогоном; список обязательных полей в
  `tests/test_runmeta.py:356` (`run_id, model, model_version, prompt_version, corpus_hash`)
  новых полей не содержит. `grep max_tokens` по `tests/` находит только `test_settings.py`
  (чтение env) и `test_cache.py` (ключ кэша) — ни одного на содержимое `run.json` и ни
  одного на kwargs вызова. Итог: «повторить прогон с тем же бюджетом» (мотив ADR) по-прежнему
  нельзя проверить регрессией. **Чинить:** тест `test_runmeta` —
  `build_run_meta(settings_for(max_output_tokens=4000, reasoning_effort="low"), …)` →
  `meta.max_output_tokens == 4000 and meta.reasoning_effort == "low"` (плюс оба имени в
  список обязательных полей `run.json`), и тест `test_llm_client` — `seen["max_tokens"] ==
  settings.max_output_tokens` (заодно `seen["temperature"]`, `seen["timeout"]`).

* **D-1 + D-4 (критично). `explain` не конвертирует `LLMResponseError` в `ExplainError`, и
  обрезанный/битый ответ роняет весь CLI вместо `status: "failed"`.** Карточка U-13
  (`docs/13-build-plan.md:684-685`) обещает: ошибка находки → `status: "failed"`, остальные
  находки объясняются; ADR-0017 § 3 отправляет обрезанный ответ именно в этот контракт.
  `explain.py:281` перехватывает только `LLMUnavailable`; `main` (`:378`) — только
  `ExplainError`. Зонд `$env:TEMP\opencode\probe_b10.py`:
  `зонд A/LLMResponseError: наружу ушёл LLMResponseError: ответ обрезан на лимите 8192 токенов`
  и `зонд B: CLI упал — LLMResponseError: битая фикстура …`,
  `зонд B: explain.json записан: False` (8 находок S2, испорчен один из восьми файлов
  фикстур — не записано ни объяснения, ни строк `failed`). Отказных тестов на это нет: в
  `tests/test_explain.py` нет ни одного CLI-кейса с битой фикстуры
  (`grep 'бит|broken|corrupt'` → 1 совпадение, и то в docstring). **Чинить:** в `explain()`
  перехват `LlmError` (`LLMResponseError`, `LLMUnavailable`) → `ExplainError(finding.id, …)`,
  и CLI-тест: одна фикстура битая → `code == 0`, `explanations` содержит ровно одну строку со
  `status == "failed"`, остальные `ok`.

* **D-5 + D-2 (высокий). `fixture_path` чинится от `/` и не чинится от `\` — обход каталога
  фикстур на Windows.** Тест (`test_llm_client.py:104-109`) проверяет
  `"/" not in path.name`; `_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")` (`client.py:17`)
  меняет поведение на «пропускаем бэкслэш» — 568 passed. `request_id = "..\..\..\evil"` —
  это реальный вход: `request_id` для объяснения = `finding.id` (`explain.py:279`), для
  экстракции = `chunk.id`, а `--fixtures` принимает произвольный каталог CLI-аргументом
  (`explain.py:323-328`), то есть запись фикстур уходит по относительному пути за пределы
  корня. **Чинить:** в тест добавить `assert "\\" not in path.name` и кейс
  `fixture_path(root, "..\\..\\evil")` → `path.resolve()` внутри `root`; в коде —
  `Path(stem).name` (или явный whitelist) после подстановки.

* **D-1 + D-5 (высокий). Состав `allowed_ids` не защищён: классы онтологии могут войти в
  «допустимые» ссылки, а сам блок может исчезнуть из промпта без единого падения.** Карточка
  670-674 требует, чтобы в `allowed_ids` не входили классы (`sec:Database`) и литералы.
  E7 (`_ID_LIKE` + `sec`) → 45 passed. E8-подобная мутация промпта E18 (`allowed_ids=""`)
  тоже зелёная, потому что `test_explain_passes_allowed_ids_to_prompt:249` ищет подстроку
  `zone:dmz`, которая и так стоит в блоке троек (двойное вхождение). **Чинить:** ассерт по
  строке блока (`"Допустимые ID" in user` и сравнение списка после него с
  `sorted(allowed_ids(subgraph))`), плюс негативный ассерт
  `"sec:Database" not in allowed_ids(subgraph)` и литерал-ассерт.

* **D-5 (высокий). Метрика галлюцинаций агрегата ничем не закреплена.**
  `_aggregate_rate` (`explain.py:311-314`) — единственный источник
  `unsupported_claim_rate` в `explain.json`; при `dropped = 0` (E16) набор зелёный, потому что
  CLI-тест круга проверяет её на пустом списке объяснений
  (`test_explain.py:313`, `explanations == []`), а тест `--record`/replay сравнивает два
  одинаково посчитанных значения. Отдельная функция `unsupported_claim_rate` (per-explanation)
  закреплена хорошо (`:215-226`) — незащищён именно агрегат, то есть цифра, которая идёт в
  отчёт и сравнение веток A/B. **Чинить:** CLI-кейс с объяснениями, где часть утверждений
  отброшена, и ассерт `payload["unsupported_claim_rate"] == pytest.approx(<известная доля>)`
  (например 1/3), плюс юнит-тест `_aggregate_rate([...])`.

* **D-5 + D-1 (высокий). Отказные коды CLI не закреплены: «нет каталога фикстур» и статус
  `failed`.** E8 (снять guard `report.findings and not fixtures.is_dir()`) → 45 passed:
  вместо кода 2 прогон даёт код 0 с полным набором строк-отказов. E22
  (`status="failed"` → `"ok"`) → 45 passed: сводка `объяснений N, отказов M`
  (`explain.py:390-395`) врёт, а потребители (`ui`, `eval`) читают `status` как факт.
  Карточка 693-694 прямо перечисляет код 2 за «нет каталога фикстур». Единственный тест
  этой ветки — чужой, `tests/test_scenario_s1.py:160-173`, и он покрывает только
  «объяснять нечего», то есть противоположный случай. **Чинить:** два CLI-кейса в круге:
  находки есть + каталога нет → `code == 2`; одна фикстура отсутствует → `code == 0`, ровно
  одна строка `status == "failed"`, в stderr имя находки.

* **D-5 (высокий). Контракт ретрая проверяется только счётчиком попыток.** E2 (ретрай без
  перечня ошибок → `return ""`) и E3 (ретрай на недоступности модели) зелёные. Карточка
  676-677: «при ошибке — 1 retry **с перечнем ошибок**»; `AGENTS.md`: повтор именно на
  провале валидации. `test_explain_retries_once_on_invalid_answer:252-261` смотрит
  `client.calls == 2`, но не `client.last_user`; `test_explain_wraps_unavailable_model:274-276`
  не смотрит `calls`, поэтому `LLMUnavailable` может повторяться (лишний вызов живьём = лишний
  платный запрос при недоступном шлюзе). **Чинить:** в retry-тест —
  `assert "summary" in client.last_user and "не указано" … ` → корректнее: `assert
  _RETRY_HEADER-заголовок в last_user` и `assert "1 is not of type 'string'" in
  client.last_user`; в unavailable-тест — `assert client.calls == 1`.

* **D-1 + D-5 (высокий). Системный промпт объяснения не защищён: запрет фактов вне подграфа
  удаляется без единого падения.** E17 (правка `agent/prompts/explain.system.j2:9-11` —
  «Если для мысли не находится ссылки — пиши её без ссылки») → 45 passed. Единственный
  ассерт на системный промпт — `"JSON" in system` (`test_explain.py:134`). Постпроверка
  (`postcheck`) при этом остаётся единственной защитой, а она, как показано выше, тоже
  частично не закрыта (E7, E9 держит, E18 нет). **Чинить:** тест-фикстура на текст шаблона:
  наличие фразы-запрета и упоминание `cites`/«допустимых ID» (как это сделано для промпта
  экстрактора в `test_extract_prompt_v2.py`), плюс `fullmatch`-подобная проверка, что ни одно
  правило не потеряно (например, сравнение с ожидаемым числом пунктов и ключевыми словами).

* **D-5 + D-3 (средний). «Детерминизм» подграфа проверяется в одном процессе, лимит 40 троек
  закреплён чужим файлом.** E6 (снять `items.sort()` в `explain.py:158-159`) зелёна:
  `test_subgraph_is_deterministic:103-104` сравнивает два вызова одной функции, а
  `test_subgraph_stops_at_max_triples:107-111` проверяет длину и отсортированность, но не
  **состав** выбранных троек — при `max_triples` меньше достижимого числа порядок обхода
  adjacency определяет, какие именно факты попадут в обоснование (то есть что модель увидит и
  что пройдёт постпроверку). `MAX_TRIPLES = 40` (E15) краснеет только в
  `tests/test_scenario_s3.py:141` — в круге U-13 лимит не проверяется вовсе. **Чинить:** в
  круге — ассерт точного состава при `max_triples=3` (три конкретных тройки из `S9.expected.ttl`)
  и ассерт `MAX_TRIPLES == 40`; детерминизм — сравнением с записанным золотым списком троек
  (или прогоном сборки подграфа во втором процессе, как `test_prompt_is_the_same_bytes_in_every_process`).

* **D-5 + D-2 (средний). Записанная фикстура живого прогона теряет стоимость и время.**
  `RecordingClient` (`client.py:119-135`) пишет `usd` и `seconds`, round-trip-тест
  (`:400-412`) сверяет только `data` и `tokens_in`. C5 (не писать `usd`/`seconds`) → 568
  passed. Мотив ADR-0017 § 5 — «без записанных ответов живой прогон невоспроизводим», и
  воспроизводимость включает бюджет/стоимость, которые потом попадают в отчёт серии. Также
  не ассертится `model` фикстуры (после C5-подобной правки `replayed.model == "recorded"` —
  тихо). **Чинить:** в `test_recording_client_writes_a_fixture_the_offline_client_reads` —
  `assert (replayed.model, replayed.usd, replayed.seconds) == (live.model, live.usd,
  live.seconds)`.

* **D-1 + D-2 (средний). Идентичность фикстуры не зависит от промпта, и фикстура без
  `request_id` принимается молча.** Зонд C: `RecordedClient` вернул тот же ответ при других
  `system`/`user`/`schema` (ключ — только имя файла). Для объяснений единственная защита от
  переигрывания устаревшего ответа — имя каталога `explain-v1/<сценарий>`
  (`explain.py:40, 350`), а аргумент `prompt_version` (`explain.py:188, 265`) на него не
  влияет; E20 (игнорировать аргумент) зелёна — то есть версия промпта не попадает ни в какой
  проверяемый след. Зонд D: файл без поля `request_id` принимается (`model='recorded'`,
  `tokens=0`), карточка 219-220 требует `request_id` «для сверки». **Чинить:** тест
  `explain(..., prompt_version="explain-v2")` требует другой каталог (или отказ), и тест
  `RecordedClient` на фикстуру без `request_id` → `LLMResponseError` (или сознательное
  решение с явным `match=`).

* **D-2 (средний). 12 `pytest.raises` в круге — 0 с `match=`** (`grep -c match=`
  по двум файлам → 0; 8 из 12 вообще не проверяют текст:
  `test_llm_client.py:88, 100, 138, 200, 211, 302`, `test_explain.py:115, 275`). Классы
  исключений разные, поэтому «тихого» прохода на чужом исключении почти нет, но атрибуция
  теряется: например `test_explain_wraps_unavailable_model` проходит и когда `ExplainError`
  поднимается по совсем другой причине (это и позволило выжить E3). **Чинить:** `match=` по
  ключевому слову (`"нет фикстуры"`, `"обрезан"`, `"max_triples"`, `"пустой подграф"`).

* **D-2 (низкий). Мёртвый хелпер и дублирование загрузки графа.** `allowed_of()`
  (`test_explain.py:140-146`) не вызывается ни разу (`grep allowed_of` → только
  определение); `golden` — фикстура модуля, а пять тестов (`:233, 247, 258, 268, 276`) зовут
  `_golden_store()`, пересобирая тот же граф на каждый тест. **Чинить:** удалить хелпер,
  перевести пять тестов на фикстуру `golden`.

* **D-10 (низкий). `@pytest.mark.llm` объявлен, но не используется.** `pyproject.toml`
  (`markers = ["llm: …"]`), `grep pytest.mark.llm tests/*.py` → 0. Пометка карточки U-03
  (`docs/13-build-plan.md:236`) про «реальный вызов только под маркером» не реализована:
  живых тестов нет вообще, поэтому риск просачивания в `make test` отсутствует — фиксирую
  как незаполненное обещание, а не как дефект сети.

* **Наблюдение (не дефект тестов). Кэш объяснений отсутствует, и ADR § 5 к `explain` не
  применим.** `CachedClient` импортируется и используется только `agent/build.py:17, 161`
  (`grep CachedClient` по `agent/`, `eval/`, `ui/`); `agent/explain.py` кэша не имеет —
  живое объяснение воспроизводится исключительно `--record` (`explain.py:358-366`).
  Соответствует ADR (там про «обязана писать ответы фикстурами»), но означает, что цена
  повторного объяснения целиком ложится на живой вызов.

### Батч 2 по кэшу: что закрыто, что осталось

* **Закрыто (`737d581`): параметры генерации входят в ключ кэша.** Проверено мутацией, а не
  чтением: C13 (`cache.py:64` — убрать `"generation": self._generation` из `payload`) →
  `FAILED tests/test_cache.py::test_generation_params_split_the_cache`, 1 failed.
  Wiring в проде есть: `build.py:166-171` передаёт `temperature`, `max_output_tokens`,
  `reasoning_effort`. Осознанная особенность закреплена отдельно (`cache.py:68` отсекает
  `None`; тест `test_cache.py:136-142`) — `reasoning_effort=None` и отсутствие параметра дают
  один ключ.
* **Закрыто частично: чтение `MAX_OUTPUT_TOKENS` из окружения** (`settings.py:105`,
  тест `test_settings.py:94-106`). Дальше по цепочке обещание рвётся: ни отправка
  провайдеру, ни паспорт прогона не проверены (C1, R1 → 568 passed).
* **Осталось открытым: происхождение записи в кэше.** `CachedClient.json` по-прежнему пишет
  только `response.data` (`agent/llm/cache.py:97 self._cache.put(key, response.data)`), без
  `model`, `prompt_version`, `request_id` и без обёртки — то есть дословно тот же код, что
  зафиксирован в батче 2 (`cache.py:86` на тот срез; сейчас строка 97 после добавления
  `generation`). Проверка: `Select-String -Path agent/llm/cache.py -Pattern "put(key"` →
  одна строка с `response.data`.
* **Осталось открытым (и уточняется этим батчем): коллизия разделителя `|` в `JsonCache.key`**
  не тронута (`cache.py:24-25` — `f"{model}|{prompt_version}|{payload}"`); правка
  `eval/configs/models.yaml`/`cache.py` вне моего круга, передаю ответственность батчу 2/11.
* **Новое наблюдение по смежному коду:** `RecordingClient` в `build.py:174-175` лежит
  **поверх** `CachedClient`, и C5 (потеря `usd`/`seconds` при записи) зелёна на всём наборе —
  то есть и исходная претензия батча 2 про «нули из кэша в фикстурах» (`RecordingClient`
  от кэшированного ответа получает обнулённые счётчики, ADR-0009:48-49) по-прежнему нигде не
  проверяется.

### Чинить (по риску)

1. **Тест на kwargs вызова модели** (D-1, критично): в `test_llm_client.py` ассерт
   `seen["max_tokens"] == settings.max_output_tokens` (плюс `temperature`, `timeout`).
   Проверка: C1 обязана покраснеть — `& $py $env:TEMP\opencode\mut10.py c1-drop-max-tokens client`
   (сейчас 20 passed).
2. **Тест на паспорт прогона** (D-1/D-10, критично): `run.json` содержит
   `max_output_tokens` и `reasoning_effort`, значения равны настройкам; оба имени — в списке
   обязательных полей. Проверка: R1 краснеет (сейчас `… r1-passport-drops-budget runmeta` →
   72 passed).
3. **`LLMResponseError` → `ExplainError` + CLI-отказ** (D-1/D-4, критично): перехват
   `LlmError` в `explain.py:281`, CLI-тест с битой фикстурой → `code 0`, одна строка
   `status == "failed"`. Проверка: `probe_b10.py` должен напечатать `ExplainError` и
   `explain.json записан: True`.
4. **Санитайз путей фикстур** (D-2/D-5, высокий): `assert "\\" not in path.name` + кейс
   `..\..\evil` → путь внутри корня. Проверка: C4 краснеет (сейчас 568 passed).
5. **`allowed_ids`: состав и наличие в промпте** (D-1/D-5, высокий): ассерт № списка после
   заголовка «Допустимые ID», негативы на `sec:` и литералы. Проверка: E7 и E18 краснеют.
6. **Агрегированный `unsupported_claim_rate`** (D-5, высокий): CLI-кейс с долей отброшенных
   ≠ 0. Проверка: E16 краснеет.
7. **Коды и статусы CLI** (D-5/D-1, высокий): «фикстур нет, находки есть» → 2; частичный
   отказ → `status: "failed"` ровно на одной строке. Проверка: E8 и E22 краснеют.
8. **Семантика ретрая** (D-5, высокий): перечень ошибок во втором промпте + `calls == 1` при
   `LLMUnavailable`. Проверка: E2 и E3 краснеют.
9. **Тесты на текст промпта объяснения** (D-1/D-5, высокий): правила «не выдумывай»,
   «только JSON», наличие схемы и версии промпта. Проверка: E17, E19, E20 краснеют.
10. **Состав подграфа при лимите и настоящий детерминизм** (D-5/D-3, средний): золотые тройки
    при `max_triples=3`, `MAX_TRIPLES == 40` в круге. Проверка: E6 и E15 краснеют в круге, а
    не только в `test_scenario_s3.py`.
11. **Полнота round-trip записи фикстур** (D-5, средний): `model`/`usd`/`seconds`.
    Проверка: C5 краснеет.
12. **`match=` во всех `pytest.raises` круга** (D-2, средний): 12 мест. Проверка:
    `grep -c "match=" tests/test_explain.py tests/test_llm_client.py` ≥ 12.
13. **`prompt_version` в следе объяснения и сверка фикстур без `request_id`** (D-1/D-2,
    средний). Проверка: E20 краснеет, новый тест на фикстуру без `request_id` краснеет.
14. **Косметика**: удалить мёртвый `allowed_of` (`test_explain.py:140`), перевести пять
    тестов на фикстуру `golden`, завести `tests/test_boundaries.py` (AST-запреты
    `AGENTS.md`) — тогда E-класс «правится молча» отсекается на уровне границ, а не по
    одному тесту.

### Не проверено

* Живые вызовы модели (стриминг против реального шлюза, реальная цена
  `litellm.completion_cost` на потоке, поведение при `finish_reason` отличном от `stop`/
  `length`) — запрещены регламентом; всё проверено только на monkeypatch-заглушках.
* Склейка потоковых частей как отдельное свойство (мутация `"".join(pieces)` →
  `pieces[-1]`) не запускалась: убивается тем же `reads_a_stream`, но доказательством не
  сопровождается.
* Полный набор (568) прогонялся под мутациями C1, C4, C5 и R1. Для мутаций круга
  `explain` использован расширенный круг (45 тестов: `test_explain.py`,
  `test_scenario_s1.py`, `test_scenario_s3.py`) — обоснование: `from agent.explain` в
  `tests/` встречается только в этих трёх файлах (`grep`), остальные потребители —
  комментарий в `test_models.py:204` и проверка имени класса в `test_harness.py:346`.
  Прогон всех 568 под каждой из 15 выживших мутаций `explain` не делался (≈15 × 2 мин при
  параллельной работе соседей), поэтому для них строго: «не обнаружено кругом U-13 и
  потребителями стадии».
* `agent/settings.py`, `agent/runmeta.py`, `tests/test_settings.py`, `tests/test_runmeta.py`,
  `tests/test_cache.py` содержательно не аудированы (батчи 1, 12, 2); `agent/runmeta.py`
  правилась одна правка (R1) исключительно ради проверки ADR-0017 § 4, с откатом.
* Поведение `main()` с `--live` без `--record` и без monkeypatch (реальная настройка
  провайдера) не запускалось: сеть трогать нельзя; покрыто частично E12/E14.
* `--out`/`--graph`/`--fixtures` с нестандартными путями, `--rules` с другим каталогом —
  тестами не покрыты и мутациями не проверялись (только дефолты).
* Коллизия `|` в `JsonCache.key` и запись `put` вне корня: статика из батча 2, заново не
  измерялось (правка `cache.py` кроме C1 не делалась).
* Сквозные вопросы § 6 регламента: `tests/test_boundaries.py` и
  `tests/test_determinism.py` отсутствуют — «одинаковый вход → одинаковый результат»
  сквозняком по стадии `explain` никем не проверяется (подтверждено E6).

### Чистота (для приёмки)

```
worktree: C:\Users\German.Kavkaev\.local\share\opencode\worktree\be544c\audit-b10
git status --porcelain                      → пусто
git diff HEAD --name-only                   → пусто
git hash-object agent/explain.py            → 7afb101554889235fa70ebfa5e6f824bebaeea4c
git rev-parse HEAD:agent/explain.py         → 7afb101554889235fa70ebfa5e6f824bebaeea4c
git hash-object agent/llm/client.py         → 081da42ba1d310893da7251774715a98658538d4
git rev-parse HEAD:agent/llm/client.py      → 081da42ba1d310893da7251774715a98658538d4
git hash-object agent/prompts/explain.system.j2 → 605fcd9172da2645bbb89915ff3c98b340f8da01 (= HEAD)
git hash-object agent/llm/cache.py          → 1d9b5bdf5fff13383aa81b14da8fb4117c020407 (= HEAD)
git hash-object agent/runmeta.py            → 1963b55743f70ff0b32c360d60485b3ccb002f77 (= HEAD)
eval/results: 1 файл до прогонов, 1 после; data/fixtures: 64 и 64
```

В основном репозитории создан ровно один файл — этот отчёт
(`docs/report/test-audit/batch-10.md`); общий `docs/report/test-audit.md` не изменялся.
