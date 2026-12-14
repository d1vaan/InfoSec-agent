# Реестр правок тестов по итогам аудита

> Источник: `docs/report/test-audit.md`, раздел «Чинить» и детали в
> `test-audit/batch-NN.md`. Формат — под `docs/08-tasks.md`: одна спецификация — одна задача, у
> каждой команда проверки одной строкой. Всего **55 задач**: `F-01…F-28` (батчи 1–14),
> `F-29…F-48` (батчи 4, 10, 11 — раздел G), `F-49…F-55` (живой контур и сеть — раздел H).
> Порядок исполнения — в разделе «Декомпозиция для исполнения»: 55 спецификаций собраны в **33
> правки** (правка = один кластер файлов, одна команда, один коммит) и в очередь на общие файлы.
>
> **Нумерация:** в `batch-11.md` находки названы `F-1…F-18` — это **внутренняя** нумерация
> батча, она не совпадает с ID этого реестра. Соответствие — в скобках колонки «Держит»
> (`б11-F-3` и т. п.).
>
> **В `docs/08-tasks.md` сознательно не записано**: аудит завершён, но перенос `F-xx` → `T-xx`
> требует явного решения пользователя — заводить ли эти задачи в бэклог проекта. ID здесь
> временные (`F-xx`), при переносе получат следующий `T-xx`.
>
> Поля: **Что делать** — объём работы; **Проверка** — команда, которая падает до правки и
> проходит после; **Держит** — какие выжившие мутации это убивает.

## Статус на срезе `67e7461`

Реестр сверен с кодом заново (скрипт `%TEMP%\opencode\backlog_check.py`, вывод
`backlog_check.txt`; счётчики — подстроки файлов, не память о предыдущей волне):

| Пункт | Стало |
|---|---|
| `F-17` | **наполовину закрыт кодом.** Параметры генерации вошли в ключ (`agent/llm/cache.py:61-80`, коммит `737d581`), три мутации ведущего это держат. Осталось в том же пункте: происхождение записи (`put` пишет только `json.dumps(value)` — строка 47, `request_id` в модуле встречается только как параметр вызова, строки 83 и 96) и экранирование `\|` в склейке полей |
| `F-09` | открыт: `.match(` ×2, `.fullmatch` — 0, `.strip()` — 0; `ctl:` в `models.py` — `^ctl:[A-Za-z][A-Za-z0-9]*$` |
| `F-10` | открыт: `ctl:MFA2` в `tests/test_ingest.py` — 0 вхождений |
| `F-11` | открыт: `1800` и `1801` в `tests/test_ingest.py` — по 0 вхождений |
| `F-12` | открыт: `DISTINCT`, `NOT EXISTS`, `isIRI` в `agent/graph.py` — по 0 |
| `F-13` | открыт: `.endswith(` ×2, `type(v) is str` — 0 |
| `F-14` | открыт: `payload = f"{subject}\|{predicate}\|{obj}\|{doc}\|{quote}"` (`agent/graph.py`) — склейка без экранирования, коллизия `(doc, quote)` воспроизводима и на этом срезе |
| `F-16` | открыт: `FILTER(false)` ×1, `FILTER(1 = 2)` — 0 |
| `F-19` | открыт: `isfinite` — 0, `isnan` — 0; `usd < 0.5` в тесте — 1 |
| `F-20` | открыт, но формулировка исправлена: `sec:name` в `tests/test_gold_freeze.py` — 0 вхождений; `gold-v2` появился **до** среза (`8a1a9cd`, предок `38c6004`), и тест в том же коммите правили. Живое расхождение другое: `docs/12-protocol.md` разморожен «против `gold-v1`» (слова `gold-v2` в файле нет), тег в git тоже только `gold-v1`, а `test_manifest_version_matches_protocol` сверяет номер протокола и держит версию датасета литералом — расхождение «датасет ↔ протокол» зелёное |
| `F-21` | открыт в исправленном виде: `data/graph/*.ttl` в git **не** отслеживается (`.gitignore:7`), поэтому речь не про «устаревший закоммиченный файл», а про то, что `assess --graph` принимает любой `.ttl` без проверки происхождения и свежести |
| `F-22` | открыт: `load_rules()` без аргумента ×2; пороги `docs/12` § 4 в коде `eval/` — 0 совпадений |
| `F-23` | открыт: по одному `skip` в `test_store_contract.py` и `test_shacl.py` |
| `F-01`, `F-02` | открыт и подорожал: `tests/test_boundaries.py` и `tests/test_determinism.py` не существуют, а `docs/13` § 6 уже ссылается на них как на действующую защиту |

Остальные пункты (`F-03…F-08`, `F-24…F-28`) относятся к файлам, которые на этом срезе не
менялись, — статус прежний. Батчи 4, 10, 11 приняты, их пункты — раздел G ниже
(`F-29…F-48`). Раздел H (`F-49…F-55`) добавлен после снятия запрета на живые вызовы
модели: до `F-52` ни один живой вызов выполнять нельзя.

| `F-49`…`F-51` | открыт, проверено на этом срезе: `addopts = "-q"` без `-m "not llm"`, `mark.llm` в `tests/` — 0 вхождений при объявленном маркере; `make test` = `uv run pytest` (`Makefile:21`) |
| `F-52`…`F-55` | упираются в ключи: `eval/configs/models.yaml` требует `DEEPSEEK_API_KEY`, `QWEN_API_KEY`, `MIMO_API_KEY` (в `.env` их нет, `eval/harness.py:222-226` на это бросает `HarnessError`); точка выхода в сеть в кодовой базе одна — `agent/llm/client.py`, другие сетевые клиенты (`requests`, `httpx`, `socket`, драйверы БД) не встречаются ни разу |

## Нулевой шаг: порядок, в котором правки дешевеют

| Шаг | Задачи | Почему первыми |
|---|---|---|
| 1 | `F-01`, `F-02` | `docs/13` § 6 уже ссылается на `test_boundaries.py` и `test_determinism.py` как на действующую защиту. Ни одна граница (`assess` без LLM, `llm_only` без графа, `extract` без корпуса) не держится ничем, и без этого шага любая следующая правка может быть тихо нарушена в ту же неделю |
| 2 | `F-29`, `F-30`, `F-31`, `F-32` | четыре «зелёных на всём наборе» мутации, каждая из которых меняет результат эксперимента или прячет отказ: бюджет не уходит модели и не попадает в паспорт; обрезанный ответ роняет CLI без `explain.json`; повтор ячейки читается из кэша и засчитывается как измерение; два разных прогона пишут один `run.json` |
| 3 | `F-34`, `F-35`, `F-42` | версии промпта и режимы: `extract-v1`/`v2` расходятся в четырёх местах, офлайн-матрица проигрывает ответы одной версии под паспортом другой, 12 живых ответов `extract-v2` не читает ни один тест |
| 4 | `F-36…F-40`, `F-43…F-47` | молчаливые подмены вывода в `explain`, `build`, харнесте: метрика галлюцинаций, коды отказа, деньги, `stability`, обход каталога фикстур |
| 5 | `F-48`, косметика | тавтологии ассертов, `match=`, дубли helper'ов — дёшево, но мешает читать остальное |
| 6 (до первого живого вызова) | `F-49`, `F-50` | дёшево и обратимо, но порядок важен: сейчас `make test` = `uv run pytest` с `addopts = "-q"`, без `-m "not llm"`, то есть первый же помеченный `llm` тест начнёт дёргать модель и тратить деньги при каждой проверке сборки; потолка трат в коде нет, лимиты `docs/12` (≤ $2/сценарий, $50 всего) не проверяются нигде. `F-52…F-55` без этих двух не делаются |

## Декомпозиция для исполнения: 55 спецификаций → 33 правки

Секции A–H — это области ответственности, а не единицы работы. Единица работы — **правка**: один кластер
файлов, одна команда проверки, один коммит, один исполнитель. Поэтому ответ на вопрос «хватает ли секций»:
**спецификации дробить не надо, надо собрать их в правки и разбить 15 склеенных строк** (подраздел
«Что дробить» ниже).

Метрики текущего списка, посчитанные по его таблицам: медиана спецификации — 33 слова, 10 строк ≥ 45 слов,
24 строки содержат ≥ 3 признака склейки (перечисление, «либо», «затем»). Пять спецификаций (`F-24`…`F-28`)
лежат в секции F списком, а не таблицей, и они короче средних — кроме `F-28`, самой склеенной строки реестра.
То есть в среднем строка атомарна, а неудобны именно те, что перечислены в «Что дробить».

### Правки

Трек 1 — «граф и оценка», трек 2 — «контур вызова и прогона», трек 3 — «живой контур».
Порядок задаёт колонка «После»: внутри волны он тоже есть — `P-04` после `P-03`, а `P-29` после
`P-12`, `P-17`, `P-20` и `P-28`. Живой контур (волна 4) стартует только после `P-29`: до него
живой вызов модели не должен быть возможен ни одной кнопкой.

| # | Правка | Спецификации | Файлы | После | Волна | Трек |
|---|---|---|---|---|---|---|
| `P-01` | AST-скан границ модулей | `F-01` | `tests/test_boundaries.py`, `docs/13-build-plan.md` | — | 1 | 1 |
| `P-02` | Детерминизм во втором процессе | `F-02`, `F-03` | `tests/test_determinism.py`, `tests/test_scenario_s1.py`, `tests/test_scenario_s2.py`, `tests/test_scenario_s3.py` | — | 1 | 1 |
| `P-03` | Три молчаливые подмены вывода в оценке | `F-04`, `F-06`, `F-07` | `tests/test_assess.py` | — | 1 | 1 |
| `P-04` | Тот же инвариант на корпусе | `F-05` | `data/scenarios/S2/**`, `data/scenarios/S2/expected/findings.yaml` | `P-03` | 1 | 1 |
| `P-05` | Мета-слой: `DISTINCT` и проверка пустого запроса | `F-08` | `agent/meta.py`, `tests/test_meta.py` | — | 2 | 1 |
| `P-06` | Контракты ID и схема сценария как код | `F-09`, `F-10` | `agent/models.py`, `schemas/*.json`, `rules/_schema.yaml`, `tests/test_models.py`, `tests/test_ingest.py`, `agent/ingest.py` | — | 2 | 1 |
| `P-07` | Границы чанкинга | `F-11` | `agent/ingest.py`, `tests/test_ingest.py` | `P-06` | 2 | 1 |
| `P-08` | Контракт хранилища, карантин снизу, живучесть набора | `F-12`, `F-13`, `F-23` | `tests/test_graph.py`, `tests/test_store_contract.py`, `tests/test_shacl.py` | — | 2 | 1 |
| `P-09` | Второй `materialize` не меняет граф | `F-14` | `agent/graph.py`, `tests/test_graph.py` | `P-08` | 2 | 1 |
| `P-10` | Сортировки `resolve` и `FILTER(false)` | `F-15`, `F-16` | `agent/resolve.py`, `tests/test_resolve.py`, `rules/compile.py` | — | 2 | 1 |
| `P-11` | Кэш: инварианты записи и происхождение записи | `F-17`, `F-18` | `agent/llm/cache.py`, `tests/test_cache.py` | — | 2 | 1 |
| `P-12` | Цены: `isfinite` и границы прайсинга | `F-19` | `agent/pricing.py`, `eval/configs/models.yaml`, `tests/test_pricing.py` | — | 1 | 1 |
| `P-13` | Настоящая заморозка эталона | `F-20` | `docs/12-protocol.md`, `data/gold/manifest.yaml`, `tests/test_gold_freeze.py` | — | 2 | 1 |
| `P-14` | Происхождение и свежесть графа у `assess` | `F-21` | `agent/assess.py`, `agent/build.py`, `tests/test_assess.py` | `P-03` | 2 | 1 |
| `P-15` | Переносимость eval-набора и живой фильтр метрик | `F-22` | `tests/test_baseline_llm_only.py`, `eval/metrics.py`, `tests/test_metrics.py` | — | 2 | 1 |
| `P-16` | Отказные кейсы и точные числа в круге сквозных | `F-24`, `F-25` | `tests/test_scenario_s1.py`, `tests/test_scenario_s2.py`, `tests/test_scenario_s3.py`, `tests/test_gold_s1.py`, `tests/test_smoke.py` | `P-02` | 3 | 1 |
| `P-17` | Клиент: байты запроса, версии, санитайз путей | `F-29`, `F-35`, `F-43` | `agent/llm/client.py`, `agent/runmeta.py`, `tests/test_llm_client.py`, `tests/test_runmeta.py`, `tests/test_build.py`, `tests/test_extract.py` | — | 1 | 2 |
| `P-18` | `explain`: ошибки, постпроверка, коды отказа, ретрай | `F-30`, `F-44`, `F-45`, `F-46` | `agent/explain.py`, `tests/test_explain.py` | — | 1 | 2 |
| `P-19` | Эталонные байты промптов | `F-37` | `tests/test_extract_prompt_v2.py`, `tests/test_explain.py`, `agent/prompts/explain.system.j2` | `P-18` | 2 | 2 |
| `P-20` | Харнест: учёт, деньги, режимы матрицы | `F-31`, `F-38`, `F-42` | `eval/harness.py`, `tests/test_harness.py`, `eval/configs/default.yaml` | — | 1 | 2 |
| `P-21` | `run_id` различает прогоны | `F-32` | `agent/runmeta.py`, `tests/test_runmeta.py` | — | 2 | 2 |
| `P-22` | Граф прогона изолирован и опечатан | `F-33` | `agent/build.py`, `eval/harness.py`, `agent/runmeta.py` | `P-20`, `P-21` | 2 | 2 |
| `P-23` | `build`: порог карантина, коды CLI, версия модели | `F-39`, `F-40`, `F-41` | `agent/build.py`, `tests/test_build.py`, `docs/13-build-plan.md`, `eval/configs/models.yaml`, `eval/harness.py`, `agent/runmeta.py` | `P-14` | 2 | 2 |
| `P-24` | env-контракт и один источник версии промпта | `F-34`, `F-47` | `agent/settings.py`, `agent/extract.py`, `eval/harness.py`, `docs/13-build-plan.md`, `agent/llm/client.py`, `tests/test_settings.py`, `tests/test_llm_client.py` | `P-17` | 2 | 2 |
| `P-25` | Мёртвая ветка приёмки в `extract` | `F-36` | `agent/extract.py`, `tests/test_admission.py`, `tests/test_extract.py` | `P-24` | 2 | 2 |
| `P-26` | Общие helper'ы в `conftest` и константа в alias-тесте | `F-26`, `F-27` | `tests/conftest.py`, `tests/test_scenario_s1.py`, `tests/test_scenario_s2.py`, `tests/test_scenario_s3.py`, `tests/test_build.py`, `tests/test_runmeta.py`, `tests/test_baseline_llm_only.py`, `tests/test_gold_s1.py` | `P-16`, `P-21`, `P-23` | 3 | 2 |
| `P-27` | Косметика набора: ассерты, skip-ветки, мёртвый код | `F-28`, `F-48` | `tests/`, `agent/graph.py`, `agent/build.py`, `agent/assess.py`, `agent/resolve.py`, `agent/runmeta.py`, `agent/llm/client.py` | все правки с тестами | 3 | 2 |
| `P-28` | Защитник маркера `llm` | `F-49` | `pyproject.toml`, `tests/test_network_guard.py` | — | 1 | 3 |
| `P-29` | Потолок трат до вызова | `F-50` | `agent/build.py`, `eval/harness.py`, `agent/pricing.py`, `tests/test_build.py`, `tests/test_harness.py` | `P-12`, `P-17`, `P-20`, `P-28` | 1 | 3 |
| `P-30` | Контур ключа модели | `F-51` | `eval/harness.py`, `agent/build.py`, `agent/explain.py`, `tests/test_harness.py`, `tests/test_settings.py` | `P-29` | 4 | 3 |
| `P-31` | Живой smoke-набор под маркером | `F-52` | `tests/test_llm_live.py`, `agent/llm/client.py`, `agent/explain.py` | `P-29`, `P-30` | 4 | 3 |
| `P-32` | Один живой прогон с протоколом | `F-53` | `docs/report/live-probe.md`, `agent/build.py` | `P-31` | 4 | 3 |
| `P-33` | Пороги числами прогона и фикстуры v2 | `F-54`, `F-55` | `eval/metrics.py`, `tests/test_metrics.py`, `tests/test_pricing.py`, `agent/llm/client.py`, `eval/harness.py`, `data/fixtures/llm/extract-v2/S1`, `tests/test_extract.py` | `P-32` | 4 | 3 |

### Волны

Внутри волны правки идут параллельно: треки 1 и 2 пересекаются всего в семи файлах, очередь на них
— ниже. Между волнами параллельности нет: волна 2 опирается на защиты волны 1, волна 3 трогает
почти все тестовые файлы и потому всегда идёт последней офлайн, волна 4 начинается только после
`P-29` и по отдельному решению.

| Волна | О чём | Правки | Задач |
|---|---|---|---|
| 1 | набор перестаёт зелёным сам на себе | `P-01`, `P-02`, `P-03`, `P-04`, `P-12`, `P-17`, `P-18`, `P-20`, `P-28`, `P-29` | 20 |
| 2 | цифрам прогона можно верить | `P-05`, `P-06`, `P-07`, `P-08`, `P-09`, `P-10`, `P-11`, `P-13`, `P-14`, `P-15`, `P-19`, `P-21`, `P-22`, `P-23`, `P-24`, `P-25` | 24 |
| 3 | хвост набора: helper'ы, точные числа, косметика | `P-16`, `P-26`, `P-27` | 6 |
| 4 | живой слой — только после волны 1 и по вашему решению | `P-30`, `P-31`, `P-32`, `P-33` | 5 |

Из 33 правки **9 не трогают код** (только тесты, данные или настройки): `P-01`, `P-02`, `P-03`,
`P-04`, `P-08`, `P-13`, `P-16`, `P-26`, `P-28`. Три правки затрагивают контракты и потому требуют
ADR по правилам репозитория: `P-06` (`schemas/*.json`, `rules/_schema.yaml`), `P-11` (ключ кэша,
ADR-0006/0017), `P-13` (`data/gold/` — после Д8 только с решением). Четвёртая может к ним
присоединиться: `P-25` закрывает недостижимую ветку приёмки либо удалением кода, либо правкой enum
в `schemas/extraction.schema.json` — второй вариант тоже ADR. Одна правка меняет привычную команду
запуска: `P-28`, после неё `make test` начнёт отсекать живые тесты.

### Что дробить (15 склеенных спецификаций)

Подпункты — это чек-лист внутри одной правки, отдельных ID в таблицах реестра они не получают: номер
спецификации остаётся контрактным, чтобы ссылки из свода и отчётов не разъезжались.

- **`F-48`** (в правке `P-27`) → `.1` `match=` в 51 `pytest.raises` (15 в круге 4, 12 в круге 10, 24 в круге
  11); `.2` две `pytest.skip`-ветки по отсутствию `data/scenarios/S9` заменить падением; `.3` обрезка
  микросекунд, чтобы `run_id` сходилась с `started_at`; `.4` формат `corpus_hash` (40 hex → отказ); `.5`
  round-trip `model`/`usd`/`seconds` в `RecordingClient`; `.6` сортировка `warnings` и требование обоих
  `id_mismatch:*`; `.7` удалить мёртвый `allowed_of` и дубли `StubClient`, helper'ы вынести в
  `tests/conftest.py`.
- **`F-28`** (там же, `P-27`) — 17 перечислений одной строкой: `match=` для `ValidateError`, отсутствующая
  онтология и битый Turtle, `monkeypatch.chdir` вместо `ROOT = Path.cwd()`, прогон `sec:FindingShape`, ассерт
  `sec:date` узла документа и `stats.documents == 1`, `run_date=None`, ветка `bool` в `_literal`,
  идемпотентность `load`, сверка `stats.warnings` целиком, `serialize` — набором троек, `top_gaps ≤ 5`,
  `require.status`, `forbidden`, веса severity, дубли тестов `resolve`, `conflict_with`, расширения файлов.
  Это самая склеенная строка реестра: внутри правки каждая позиция — отдельный маленький коммит.
- **`F-20`** (`P-13`) → `.1` `sha256` самого `data/gold/manifest.yaml`, захардкоженный в тесте; `.2` сверка
  хэшей файлов эталона при загрузке; `.3` синхронизация версии: шапка и § 9 `docs/12-protocol.md` называют
  `gold-v1`, `data/gold/manifest.yaml` — `gold-v2`; `.4` тест, что документ и манифест называют одну версию
  (сейчас расхождение зелёное).
- **`F-21`** (`P-14`) → `.1` sidecar с контрольной суммой рядом с `.ttl`; `.2` `assess --graph` сверяет сумму и
  возраст и отказывает при расхождении; `.3` тест-ловушка на устаревшем графе — та проверка, которую ведущий
  делал руками: 20 строк покрытия на устаревшем файле против 9 на свежем.
- **`F-29`** (`P-17`) → `.1` байты запроса: JSON-режим, `max_output_tokens`, `reasoning_effort`; `.2` версия
  промпта в метрике и в паспорте прогона; `.3` `agent/extract.py:550-558` не подменяет enum-ошибку текстом
  ретрая.
- **`F-38`** (`P-20`) → `.1` стоимость сверять с реестром вместо `usd >= 0`; `.2` `stability` не из `n // 3`;
  `.3` `status = "error"` при нулевой средней стоимости; `.4` порог брать из `docs/12`, а не `0.5` в тесте.
- **`F-02`** (`P-02`) → `.1` два прогона в разных процессах с разным `PYTHONHASHSEED`; `.2` граф с ≥ 2
  доказательствами на `ci` и ≥ 3 внедрениями; `.3` вход `resolve` в обратном алфавитном порядке.
- **`F-13`** (`P-08`) → `.1` честный контракт типов значений (`all(type(v) is str)` вместо `.endswith()`);
  `.2` настоящая кросс-бэкендная сверка `canonical_hash`; `.3` параметризация бэкендами теста порядка вставки с
  предусловием, что «сырой» обход различается; `.4` `load` дважды со сравнением `canonical_hash`, а не двух
  длин из одного `serialize()`.
- **`F-22`** (`P-15`) → `.1` явный путь `rules/` в `load_rules()` внутри тестов; `.2` фикстура, где фильтр
  `relation_set` хотя бы раз срабатывает, либо удаление фильтра; `.3` сверка одиннадцати порогов `docs/12` § 4
  с ассертами тех юнитов, которые их считают.
- **`F-36`** (`P-25`) → `.1` enum `status` в схеме ровно равен `STATUS_VALUES` либо удаляется недостижимая
  ветка `report.refused`; `.2` тест `refused_chunks == 1`; `.3` `known_controls`: код вне каталога → warning
  `control_code_unknown` сквозь `extract_chunk`.
- **`F-52`** (`P-31`) → шесть проверок, уже перечисленных в секции H: каждая своим `test_`-ом с собственным
  `reason=` в skip; ни одна не измеряет стоимость и метрики — это зона `P-32`.
- По два подпункта: `F-35` (`prompt_version` и `model` в `RecordedClient`), `F-50` (оценка стоимости до вызова
  и остановка CLI с кодом отказа), `F-51` (тест на отсутствие ключа и поведение CLI в живом режиме), `F-53`
  (протокол токенов и стоимости и отдельный каталог для ответов, не попадающий в git).

### Параллельность: три трека и очередь на общие файлы

Считаем без `P-27`: косметика по определению идёт последней и трогает слишком много файлов, чтобы
считать её конфликтом. Треки 1 и 2 пересекаются в 7 файлах (`docs/13-build-plan.md`,
`eval/configs/models.yaml`, `tests/test_baseline_llm_only.py`, `tests/test_gold_s1.py`,
`tests/test_scenario_s1.py`, `tests/test_scenario_s2.py`, `tests/test_scenario_s3.py`) — при
очереди ниже они спокойно ведутся двумя-тремя исполнителями одновременно. Пересечения трека 3 с
треком 2 — 6 файлов, с треком 1 — 4, поэтому трек 3 не стартует, пока не влиты `P-17` (клиент) и
`P-24` (настройки), а внутри идёт строго по одному.

| Общий файл | Правки, которые его касаются |
|---|---|
| `agent/build.py` | `P-14` → `P-22` → `P-23` → `P-27` → `P-29` → `P-30` → `P-32` |
| `eval/harness.py` | `P-20` → `P-22` → `P-23` → `P-24` → `P-29` → `P-30` → `P-33` |
| `agent/llm/client.py` | `P-17` → `P-24` → `P-27` → `P-31` → `P-33` |
| `agent/runmeta.py` | `P-17` → `P-21` → `P-22` → `P-23` → `P-27` |
| `tests/test_build.py` | `P-17` → `P-23` → `P-26` → `P-29` |
| `agent/explain.py` | `P-18` → `P-30` → `P-31` |
| `docs/13-build-plan.md` | `P-01` → `P-23` → `P-24` |
| `tests/test_extract.py` | `P-17` → `P-25` → `P-33` |
| `tests/test_harness.py` | `P-20` → `P-29` → `P-30` |
| `tests/test_runmeta.py` | `P-17` → `P-21` → `P-26` |
| `tests/test_scenario_s1.py` | `P-02` → `P-16` → `P-26` |
| `tests/test_scenario_s2.py` | `P-02` → `P-16` → `P-26` |
| `tests/test_scenario_s3.py` | `P-02` → `P-16` → `P-26` |
| `agent/assess.py` | `P-14` → `P-27` |
| `agent/extract.py` | `P-24` → `P-25` |
| `agent/graph.py` | `P-09` → `P-27` |
| `agent/ingest.py` | `P-06` → `P-07` |
| `agent/pricing.py` | `P-12` → `P-29` |
| `agent/resolve.py` | `P-10` → `P-27` |
| `eval/configs/models.yaml` | `P-12` → `P-23` |
| `eval/metrics.py` | `P-15` → `P-33` |
| `tests/test_assess.py` | `P-03` → `P-14` |
| `tests/test_baseline_llm_only.py` | `P-15` → `P-26` |
| `tests/test_explain.py` | `P-18` → `P-19` |
| `tests/test_gold_s1.py` | `P-16` → `P-26` |
| `tests/test_graph.py` | `P-08` → `P-09` |
| `tests/test_ingest.py` | `P-06` → `P-07` |
| `tests/test_llm_client.py` | `P-17` → `P-24` |
| `tests/test_metrics.py` | `P-15` → `P-33` |
| `tests/test_pricing.py` | `P-12` → `P-33` |
| `tests/test_settings.py` | `P-24` → `P-30` |

Правило: одновременно на один файл из таблицы — не больше одного исполнителя; всё остальное делится между
треками без конфликтов.

### Критерий готовности правки

1. Команда проверки из строки реестра падала до правки и прошла после — обе проверки фиксируются в описании
   коммита выводом на пару строк.
2. Весь набор зелёный: `make test` (после `P-28` — это `pytest` без `-q` в командной строке: `-q`
   поверх `addopts`, где `-q` уже есть, даёт verbosity −2 и pytest не печатает строку свода). На срезе
   2026-12-14 — 725 passed, 1 deselected, плюс добавленные. Штатная команда `-o addopts="" -q` тоже
   работает и даёт на один `skipped` больше: под ней живой якорь собирается и пропускается.
3. В `git diff` правки нет ни одного файла вне колонки «Файлы» соответствующих строк реестра.
4. Мутация из отчёта, ради которой делалась правка, после неё умирает: прогон одной мутации из таблицы
   «Держит», а не надежда, что «авось упадёт что-нибудь».
5. Строка реестра получила ссылку на коммит; если менялась схема, онтология или `data/gold/` — есть ADR.

## A. Границы модулей и детерминизм (то, что не закрывает больше никто)

| ID | Что делать | Файлы | Проверка | Держит |
|---|---|---|---|---|
| F-01 | `tests/test_boundaries.py`: AST-скан `assess.py`, `graph.py`, `meta.py`, `rules/compile.py` на `litellm`, `agent.llm`, `agent.ingest`, `open(`, `read_text` (кроме `--graph` в `main`). Сюда же — инвариант «`eval/baselines/llm_only.py` не импортирует `agent.graph`/`agent.store`», которого нет в `docs/13` § 6: заводить оба одновременно | `tests/test_boundaries.py`, `docs/13-build-plan.md` § 6 | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_boundaries.py` | D-12 в восьми батчах; батч 13 M-17 (69 зелёных на `import agent.graph`) |
| F-02 | `tests/test_determinism.py`: два прогона в **разных процессах** с разным `PYTHONHASHSEED` → побайтово равные `assess.json` и `ResolveResult`; граф с ≥ 2 доказательствами на `ci` и ≥ 3 внедрениями; вход `resolve` в обратном алфавитном порядке `(document_id, chunk_id)` | `tests/test_determinism.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_determinism.py` | батч 9 M12, батч 5 M8, батч 14 M-05 |
| F-03 | `test_s*_is_deterministic`: повтор во втором процессе и сравнение байтов `.ttl` и `assess.json`, а не только `canonical_hash` | `tests/test_scenario_s1.py:153-157`, `s2:100-104`, `s3:134-138` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_scenario_s1.py` (на мутанте M-05 обязана упасть) | батч 14 M-05 |

## B. Оценка: три молчаливые подмены вывода

| ID | Что делать | Файлы | Проверка | Держит |
|---|---|---|---|---|
| F-04 | Приоритет `compliant > unconfirmed`: юнит-тест на паре «доказанное + недоказанное» внедрения одного актива | `tests/test_assess.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_assess.py` (на мутанте `PRIORITY` — упасть) | батч 9 M1b |
| F-05 | Тот же инвариант на корпусе: актив с двумя `ci` (одно с `evidencedBy`, другое без) + ожидаемая строка в `expected/findings.yaml` | `data/scenarios/S2/**`, `data/scenarios/S2/expected/findings.yaml` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_scenario_s2.py tests/test_assess.py` | батч 14 X-C (`566 passed` при `PRIORITY` местами) |
| F-06 | Незнакомый/отсутствующий `sec:status` → `unconfirmed`: параметризованный тест на наборе статусов, включая опечатку | `tests/test_assess.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_assess.py` | батч 9 M2 |
| F-07 | Фолбэк `on_partial → on_fail` на правиле без `on_partial` | `tests/test_assess.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_assess.py` | батч 9 M6 (7 из 10 боевых правил) |
| F-08 | Мета-слой: `SELECT DISTINCT` в `unclassified`/`orphan` + тест «два `rdf:type` → одна находка» + настоящий тест дедупа в `X-UNCONFIRMED` (один `ci` с двумя `sec:protects`, чтобы ID оставался в шаблоне `fnd:<rule>-<asset>`) | `agent/meta.py:141,147`, `tests/test_meta.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_meta.py tests/test_assess.py` | батч 12 (`MetaError: две находки с одним ID` при `conforms=True`) |

## C. Контракты ID, схем и границ

| ID | Что делать | Файлы | Проверка | Держит |
|---|---|---|---|---|
| F-09 | Один параметризованный тест на сверку контрактов ID: список значений прогоняется через модель, обе JSON-схемы и `rules/_schema.yaml`. Правка кода (`.fullmatch` + `strip()`) — на строку, сверка контрактов — контракт, то есть ADR | `agent/models.py:59,85`, `schemas/*.json`, `rules/_schema.yaml`, `tests/test_models.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_models.py` | батч 1: `ctl:`/`asset:` в двух формулировках, ID с хвостовым `\n` |
| F-10 | Схема сценария как проверка кода: манифест проходит через `load_manifest` и отвергается по `ctl:MFA2`; отдельно — валидация `$defs/document` для шума (сейчас leak'ит `pydantic.ValidationError`) | `tests/test_ingest.py:227-235`, `agent/ingest.py:56` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_ingest.py` | батч 3 M8, M9 |
| F-11 | Границы чанкинга: точное значение по умолчанию + «1801 символ → 2 чанка, `len ≤ 1800`», резка по предложениям и по символам, инвариант смещений на нескольких чанках | `agent/ingest.py:200-238`, `tests/test_ingest.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_ingest.py` | батч 3 M2 (не краснеет нигде в наборе), M12, M13, M15 |
| F-12 | Карантин не защищён снизу: второй запрос helper'а по объектам (`FILTER NOT EXISTS { ?o a ?t }`, `isIRI(?o)`) и ассерт создания узла документа | `tests/test_graph.py:47-49` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_graph.py` | батч 6 G4 (удаление узла → `50 passed`) |
| F-13 | Честный контракт `store`: `all(type(v) is str ...)` вместо `.endswith()`; настоящая кросс-бэкендная сверка `canonical_hash` (ADR-0007); параметризация бэкендами теста порядка вставки с предусловием, что «сырой» обход различается; `load` дважды + сравнение `canonical_hash` вместо двух длин из одного `serialize()` | `tests/test_store_contract.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_store_contract.py` | батч 6 S1, S2 и типизация `query` |
| F-14 | `graph`: после второго `materialize` — `assert second.triples == 0`; канонический payload `statement_id` (JSON-массив или длина-префикс) + тест-коллизия на `\|` + литерал `stmt:<16 hex>` | `agent/graph.py`, `tests/test_graph.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_graph.py` | батч 6 G1, G7 |
| F-15 | Сортировки вывода и префиксы правил в `resolve` + удалить три заведомо истинных ассерта | `agent/resolve.py`, `tests/test_resolve.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_resolve.py` | батч 5 M5, D-1 по `cat:`/`ctl:`/`req:` |
| F-16 | `FILTER(false)` → `FILTER(1 = 2)` в `rules/compile.py:162` (правка кода, самая дешёвая в списке) | `rules/compile.py:162` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_rules_compile.py` | батч 8 |

## D. Кэш, цены, идентичность прогона

| ID | Что делать | Файлы | Проверка | Держит |
|---|---|---|---|---|
| F-17 | Кэш как часть идентичности прогона: параметры генерации в ключ, происхождение в запись (`model`, `prompt_version`, `request_id`) и отказ при несовпадении — по образцу фикстур replay; экранирование `\|` в склейке полей ключа | `agent/llm/cache.py:25,43-47,86`, `tests/test_cache.py`, ADR-0006/0017 | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_cache.py` | батч 2 M1 и коллизия `("qwen-plus\|x","extract-v1")` ≡ `("qwen-plus","x\|extract-v1")` |
| F-18 | Инварианты записи кэша: `mkdir`, атомарность (`os.replace`), перезапись, `logger.warning` на битом JSON, не-`dict` | `agent/llm/cache.py`, `tests/test_cache.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_cache.py` | батч 2 M2–M7 |
| F-19 | `math.isfinite` рядом с проверкой положительности цены + тест на `.nan`/`.inf` в реестре; тарифы `deepseek-flash` в тестовой сверке; `assert usd < 0.5` привести к порогу H2 (`docs/12` § 4) | `agent/pricing.py`, `eval/configs/models.yaml`, `tests/test_pricing.py:63` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_pricing.py` | батч 2: `.nan`/`.inf` как «положительные» цены |

## E. Эталон, данные, живучесть набора

| ID | Что делать | Файлы | Проверка | Держит |
|---|---|---|---|---|
| F-20 | Настоящая заморозка эталона: `sha256` самого `data/gold/manifest.yaml` в `docs/12-protocol.md` + его сверка в `test_gold_freeze.py`; сверка, что протокол и манифест называют **одну и ту же** версию датасета (сейчас `docs/12` — `gold-v1`, манифест — `gold-v2`, тест держит версию литералом); ассерт `sec:name` сущностей вне `asset:`/`ci:`/`ev:` (зоны, меры, категории); тег на перезамороженный эталон — шаг 3 процедуры, которую `data/gold/README.md` сам называет незавершённой | `docs/12-protocol.md`, `data/gold/manifest.yaml`, `tests/test_gold_freeze.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_gold_freeze.py` | батч 14 опыты C и G3; вед.: расхождение `gold-v1` (протокол) ↔ `gold-v2` (манифест) |
| F-21 | `assess --graph <файл>` не проверяет происхождение и свежесть графа: documented путь `data/graph/S1.ttl` — git-игнорируемый артефакт локальной сборки (`data/graph/*.ttl` в `.gitignore`), и за аудит он сменился под ногами (59 934 → 47 976 байт, пересборка даёт 47 085). Правка — либо проверять в `main()`, что файл совпадает с выводом конвейера (или хотя бы содержит `prov:generatedAtTime` не старше корпуса), либо убрать рекомендацию из документации CLI и работать только через `build` | `agent/assess.py` (`main`), `agent/build.py`, `tests/test_assess.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_assess.py` | вед.: 20 строк чек-листа на устаревшем файле против 9 на свежем |
| F-22 | Переносимость и живучесть eval-набора: явный путь `rules/` в `load_rules()` внутри тестов; фикстура, где фильтр `relation_set` хотя бы раз срабатывает (или удалить фильтр); сверка одиннадцати порогов `docs/12` § 4 с ассертами тех юнитов, которые их считают | `tests/test_baseline_llm_only.py:110,326`, `eval/metrics.py:113`, `tests/test_metrics.py` | из `%TEMP%\opencode`: `& <repo>\.venv\Scripts\python.exe -m pytest -o addopts="" -q <repo>\tests\test_baseline_llm_only.py` | батч 13 M-13, D-6 (2 failed из чужого каталога) |
| F-23 | Набор не должен зеленеть через пропуск: при недоступном `oxrdflib` тесты обязаны краснеть или требовать обоих бэкендов; тест деградации `backend="auto"` в память с warning (`monkeypatch.setitem(sys.modules, "oxrdflib", None)` + `caplog`) — продакшен-путь `agent/build.py:184` | `tests/test_store_contract.py:17`, `tests/test_shacl.py:111` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q -rs tests/test_store_contract.py tests/test_shacl.py` | батчи 6 и 7, D-8 (`40 passed, 10 skipped`) |

## F. Мелкое, но из того же списка

- **F-24** Отказные тесты в круге сквозных: отсутствующая фикстура → `LLMUnavailable`,
  битый манифест → `IngestError`, карантин выше порога → `BuildInvalid` (батч 14, D-4:
  `pytest.raises` в круге — 0 вхождений).
- **F-25** Точные числа вместо `>=`-границ: `statements >= 20` при 39,
  `140 <= total <= 160` при 144, `len(core) >= 200` / `len(shapes) >= 100` (батчи 14, 7).
- **F-26** `settings_for`/`expected`/`built` в `tests/conftest.py` с фикстурой
  `scope="module"`: круг 25 с → ~4 с, заодно исчезает 12 повторяющихся ассертов (батч 14).
- **F-27** `test_names_match_alias_table`: сравнивать с константой, а не тем же
  `normalize_name` с обеих сторон — снятие `casefold()` сейчас зелёное (батч 14 M-08).
- **F-28** Мелочь по списку батчей 6, 7, 9: `match=` для `ValidateError`; тесты на
  отсутствующую онтологию и битый Turtle; `monkeypatch.chdir` против `ROOT = Path.cwd()`;
  прогон `sec:FindingShape`; ассерт `sec:date` узла документа и `stats.documents == 1`;
  `run_date=None`; ветка `bool` в `_literal`; идемпотентность `load`; сравнение
  `stats.warnings` целиком вместо `in`; `serialize` — набором троек; `top_gaps ≤ 5`;
  `require.status`; `forbidden`; веса severity; дубли тестов `resolve`; `conflict_with`;
  расширения файлов.

## G. Прозрачность вызова модели и прогона (батчи 4, 10, 11)

Все пункты раздела найдены мутациями, которые зелены **на всём наборе** (568 passed), если не
сказано иное. «Держит» — коды мутаций аудиторов и мои независимые пробы (`вед.`).

| ID | Что делать | Файлы | Проверка | Держит |
|---|---|---|---|---|
| F-29 | Довести ADR-0017 § 4 до теста с двух сторон: в `test_llm_client.py` ассерт kwargs вызова (`max_tokens == settings.max_output_tokens`, плюс `temperature`, `timeout`), в `test_runmeta.py`/`test_build.py` — ассерт `max_output_tokens` и `reasoning_effort` в `run.json` (в том числе кейс `reasoning_effort="low"`), оба имени — в список обязательных полей паспорта. Дефолты `RunMeta` (`8192`, `None`) при этом убрать: забытое поле должно быть отличием, а не дефолтом | `agent/llm/client.py:212-220`, `agent/runmeta.py:60-61,236-237`, `tests/test_llm_client.py`, `tests/test_runmeta.py`, `tests/test_build.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_llm_client.py tests/test_runmeta.py` | б10 C1, R1; б11 M-R7, M-H2 (б11-F-2); вед.: обе мутации → 568 passed |
| F-30 | `explain` обязан конвертировать `LlmError` в `ExplainError`: сейчас перехватывается только `LLMUnavailable`, поэтому обрезанный ответ (ADR-0017 § 3) или битая фикстура роняют CLI и `explain.json` не записывается. CLI-тест: одна фикстура битая → код 0, ровно одна строка `status: "failed"`, остальные `ok` | `agent/explain.py:281,378`, `tests/test_explain.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_explain.py` | б10 зонды A и B (8 находок S2, файл не записан) |
| F-31 | Тест, что матрица вызывает сборку **без кэша**: `repeats=2` с клиентом-счётчиком, у обоих повторов `tokens_in > 0` и `latency_p50_ms is not None`. Сейчас `use_cache=True` в харнесте зелёен, и второй повтор ячейки — копия первого с нулями | `eval/harness.py:431`, `tests/test_harness.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_harness.py` | б11 M-H1 (б11-F-1); вед. |
| F-32 | `run_id` должен различать параметры прогона: включить в идентификатор (или в имя каталога) `prompt_version` и отпечаток генерации, либо тестировать отказ при совпадении `run_id` и различном паспорте. Сейчас 4 набора `(prompt_version, max_output_tokens, reasoning_effort)` дают один `run_id`, и прогоны перезаписывают друг друга | `agent/runmeta.py` (`run_id`), `tests/test_runmeta.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_runmeta.py` | б11 пробы p2, p5 (б11-F-3); вед.: 4 набора → 1 `run_id` (`…__t0__r1`) при 4 разных паспортах |
| F-33 | Граф прогона изолирован и опечатан: копия `.ttl` в каталог прогона, поля `canonical_hash` и `graph_path` в `run.json`, хеш графа в `summary.csv`. Сейчас матрица 2 × 1 даёт 2 графа на 4 прогона, а числа ничем не привязаны к графу | `agent/build.py`, `eval/harness.py`, `agent/runmeta.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_harness.py tests/test_runmeta.py` | б11 p3 (б11-F-4) |
| F-34 | Один источник версии промпта: `load_settings` берёт дефолт из модели (`Settings.model_fields["prompt_version"].default`), харнест строит каталог фикстур как `"extract-" + config.prompt_version` вместо хардкода `extract-v1`, карточки `docs/13:176,318` приведены к `v2`. Тест на согласованность всех четырёх мест | `agent/settings.py:55,110`, `agent/extract.py:22`, `eval/harness.py:386`, `docs/13-build-plan.md` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_settings.py tests/test_build.py` | б4 S04, E20 (D-1.3); б11 M-B4, M-H3 (б11-F-5); вед.: `harness.py:386` = `extract-v1` при `prompt_version: v2` в обоих конфигах |
| F-35 | `RecordedClient` сверяет не только `request_id`: поле `prompt_version` в формат фикстуры и сверка рядом с `request_id`; `tests/test_extract.py:31,350` перевести на `data/fixtures/llm/extract-v2/S1` (12 живых ответов v2 сейчас не читает ни один тест) либо переснять S9 под v2 | `agent/llm/client.py:53-102`, `tests/test_extract.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_extract.py tests/test_llm_client.py` | б4 D-9 (подмена v1-ответа под v2-промпт); вед. |
| F-36 | Закрыть мёртвую ветку приёмки в `extract`: enum `status` в схеме ровно равен `STATUS_VALUES`, поэтому `if report.refused` недостижим, а «hard violation» валится по схеме. Либо удалить недостижимый код, либо делать уровень 1 достижимым после валидации + тест `refused_chunks == 1`. Рядом — тест `known_controls`: код вне каталога → warning `control_code_unknown` сквозь `extract_chunk` | `agent/extract.py:317-325`, `tests/test_admission.py:366`, `tests/test_extract.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_admission.py tests/test_extract.py` | б4 E12, E13 (D-1.1, D-1.2) |
| F-37 | Эталонные байты промптов: `sha256` от `system+user` для фиксированного чанка в `test_extract_prompt_v2.py` и `test_explain.py`, ассерты порядка кодов мер, наличие схемы, версии промпта и запрета «не выдумывать» в system-шаблоне. Сейчас `explain.system.j2` правится «в молчание» | `tests/test_extract_prompt_v2.py`, `tests/test_explain.py`, `agent/prompts/explain.system.j2` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_extract_prompt_v2.py tests/test_explain.py` | б4 E15, E16, E18; б10 E17, E19, E20 |
| F-38 | Учёт и деньги харнеста: стоимость сверять с реестром вместо `usd >= 0.0`; кейс `retried > 0` → `schema_validity < 1`; токены и время обеих веток в `tokens_in`; `explanations_failed == N` вместо `>= 0`; `coverage` при `assessed_rows == 0` → `metrics_undefined`; `stability` группировать по `(model, architecture, scenario)` и проверять на двух сценариях | `eval/harness.py:305-306,527-529`, `tests/test_harness.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_harness.py` | б11 M-H4…H9, M-H11 (б11-F-6…F-9) |
| F-39 | Граница порога карантина: сценарий «5 чанков, 1 сбойный» → `share == 0.2` и прогон валиден (`docs/12` § 5.1: «> 20%»), плюс точная доля `0.1667` вместо `< 0.2` | `agent/build.py:33`, `tests/test_build.py:240` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_build.py` | б11 M-B2 (б11-F-11) |
| F-40 | Отказные ветки CLI и единый список кодов: «нет каталога фикстур» → 2, `SettingsError` → 2, `--record`+`--offline` → 2; устранить расхождение `docs/13:767-768` («нет фикстур → 2») с `docs/13:773` («→ 3»), источник — код `build.py:307-340` | `agent/build.py:307-340`, `docs/13-build-plan.md` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_build.py` | б11 M-B7 (б11-F-12); вед.: строки 767-768 против 773, код отдаёт 2 |
| F-41 | `model_version` из реестра: поле версии в `eval/configs/models.yaml`, передача из `build`/`harness` в `build_run_meta`, ассерт в паспорте; либо снять обещание `docs/12` § 8 («версия фиксируется в `run_id`») | `eval/configs/models.yaml`, `agent/build.py`, `eval/harness.py`, `agent/runmeta.py:228` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_runmeta.py` | б11 F-13; вед.: `grep model_version agent/build.py eval/harness.py` пуст, в паспорте `model_version == model` |
| F-42 | Режимы генерации в конфиге матрицы: ключи `reasoning_effort`, `max_output_tokens`, `temperature` в `eval/configs/default.yaml` и `ab.yaml`, поля в `Config`, ассерт, что они доходят до `run.json`. Сейчас `Settings` подставляет `8192`/`0.0` молча, и матрица не может ни задать бюджет, ни зафиксировать его отличием | `eval/configs/default.yaml`, `eval/harness.py:77-94` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_harness.py` | б11 F-14 (ADR-0017 § 2); вед.: grep по трём ключам в `default.yaml` — 0 |
| F-43 | Санитайз путей фикстур: `fixture_path` обязан гасить и бэкслэш (сейчас `_UNSAFE` вырезает только `/`), тест `fixture_path(root, "..\\..\\evil")` → путь внутри корня. Это реальный вход: `request_id` = `finding.id`/`chunk.id`, каталог задаётся CLI-аргументом | `agent/llm/client.py:17,53-55`, `tests/test_llm_client.py:104-109` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_llm_client.py` | б10 C4 (568 passed); вед. |
| F-44 | Контракты `explain` по подграфу и постпроверке: точный состав троек при `max_triples=3` и ассерт `MAX_TRIPLES == 40` **в круге**, `allowed_ids` без классов онтологии и литералов, блок «Допустимые ID» присутствует в промпте буквально, детерминизм — сравнением с записанным эталоном, а не двумя вызовами в одном процессе | `agent/explain.py:33,146-160,205-211`, `tests/test_explain.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_explain.py` | б10 E1, E6, E7, E15, E18 |
| F-45 | Метрика галлюцинаций и коды CLI в круге: CLI-кейс с ненулевой долей отброшенных утверждений → `payload["unsupported_claim_rate"] == pytest.approx(1/3)`; «находки есть, каталога фикстур нет» → код 2; частичный отказ → ровно одна строка `status: "failed"` | `agent/explain.py:308-314,369-371`, `tests/test_explain.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_explain.py` | б10 E8, E16, E22 |
| F-46 | Семантика ретрая: второй промпт содержит перечень ошибок валидации (не пустая строка), при `LLMUnavailable` — ровно один вызов. Сейчас проверяется только `calls == 2` | `agent/explain.py:281-304`, `tests/test_explain.py:252-276` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_explain.py` | б10 E2, E3 |
| F-47 | env-контракт `settings` + compat-ветка клиента: тесты на `TEMPERATURE`, `TIMEOUT_S`, `GRAPH_DIR`, `RUNS_DIR`, `BASE_URL` из окружения и на снятие кавычек в `.env`; тест `_accumulate` на не-потоковом объекте с пустым `content` и непустым `reasoning_content` | `agent/settings.py`, `agent/llm/client.py:146-159`, `tests/test_settings.py`, `tests/test_llm_client.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_settings.py tests/test_llm_client.py` | б4 S10–S13, C04 |
| F-48 | Мелкое, но из того же списка: `match=` в 51 `pytest.raises` (15 в круге батча 4, 12 в круге 10, 24 в круге 11); две `pytest.skip`-ветки по отсутствию `data/scenarios/S9` заменить на падение; обрезка микросекунд (`now` с микросекундами → `run_id` сходится с `started_at`); формат `corpus_hash` (40 hex → отказ); round-trip `model`/`usd`/`seconds` в `RecordingClient`; `warnings` отсортированы; требовать оба `id_mismatch:*`; удалить мёртвый `allowed_of`, дубли `StubClient` и helper'ов вынести в `tests/conftest.py` | `tests/` (много), `agent/runmeta.py`, `agent/llm/client.py` | `Select-String -Path tests\*.py -Pattern "pytest\.raises\((?:(?!match).)*\)$" \| Measure-Object` | б4 D-2.1/D-2.2/D-8, б10 C5/D-2, б11 M-R4/M-R8/M-B3 |

## H. Живой контур: сеть, деньги, эндпоинт (снят запрет на живые вызовы)

Единственная точка выхода в сеть во всей кодовой базе — `agent/llm/client.py` (`litellm`);
других сетевых зависимостей нет: хранилище — файлы на диске, интерфейс локальный. Поэтому
«сетевые тесты» здесь тождественны «проверкам против живого LLM-эндпоинта».

Разделение по классам: `F-49…F-51` не делают ни одного вызова (это защита от того, чтобы сеть
не появилась там, где она не нужна, и чтобы траты считались до вызова); `F-52` — реальные вызовы,
но утверждения структурные, иначе слой разрушит детерминизм; `F-53…F-55` — измерения и закрепление
порогов, а не проверки. **Порядок жёсткий: сначала `F-49`/`F-50`, потом всё остальное.**

| ID | Что делать | Файлы | Проверка | Держит / даёт |
|---|---|---|---|---|
| F-49 | **Защитник маркера.** В `addopts` добавить `-m "not llm"`, живой слой запускать отдельной командой (`pytest -m llm`, цель `make eval-live`). Тест-защитник: в `tests/` есть хотя бы один `@pytest.mark.llm` (иначе маркер снова мёртвая строка в конфиге), обычный сбор не собирает ни одного помеченного, `-m llm --collect-only` собирает ровно N | `pyproject.toml:38,40-41`, `Makefile:20-21`, `tests/test_network_guard.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_network_guard.py` | открытый вопрос регламента № 3 («кто проверяет, что `@pytest.mark.llm` не просачивается в `make test`»); D-10/D-11: маркер объявлен, в `tests/` не используется. **Делать до `F-52`** |
| F-50 | **Потолок трат до вызова.** Настроить оценку стоимости по `agent/pricing.py` × число ожидаемых вызовов и останавливать прогон до обращения к сети при превышении; лимиты брать из `docs/12` (≤ $2 на сценарий, $50 на эксперимент), переопределение — `LIVE_BUDGET_USD`. Тест: клиент-заглушка + `LIVE_BUDGET_USD=0` → ни одного вызова, `BuildError`/`HarnessError` с суммой в сообщении | `agent/build.py`, `eval/harness.py`, `agent/pricing.py`, `tests/test_build.py`, `tests/test_harness.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_build.py tests/test_harness.py` | `docs/12` § 4 и H2: «при превышении прогоны останавливаются» — в коде этого нет нигде; рядом с `F-38` (деньги харнеста) и находкой «пороги нигде не закреплены» |
| F-51 | **Контур ключа.** Тест на отсутствующий ключ модели: `_api_key` → `HarnessError` с именем переменной (сейчас поведение есть, проверок нет); CLI-кейсы «живой режим без ключа» → код 2 и внятное сообщение вместо сетевого таймаута; живой режим без `.env` не должен проходить дальше валидации настроек | `eval/harness.py:222-226`, `agent/build.py:307-340`, `agent/explain.py:330-365`, `tests/test_harness.py`, `tests/test_settings.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_harness.py tests/test_settings.py` | продолжение `F-40` (коды отказа); снимает риск «падение в сети вместо отказа» при первом же живом прогоне |
| F-52 | **Живой smoke-набор под маркером `llm`** (запуск только по запросу, в `make test` не входит). Утверждения только структурные: ответ проходит `schemas/extraction.schema.json`, цитата непустая и из чанка, `tokens_in > 0`, `latency_ms is not None`, `usd` в границах; отдельно — что эндпоинт принимает `response_format` и `reasoning_effort` и что `finish_reason = length` трактуется как отказ уровня 2 (ADR-0017 § 3), а не как битый JSON | `tests/test_llm_live.py` (новый), `agent/llm/client.py:208-224`, `agent/explain.py:281` | `& .venv\Scripts\python.exe -m pytest -q -m llm tests/test_llm_live.py` | то, что фикстура проверить не может в принципе: она рисует наш собственный ожидаемый ответ. Зависит от `F-49`, `F-50`, `F-30` |
| F-53 | **Один живой прогон с протоколом** (не тест, а измерение): зафиксировать в `docs/report/live-probe.md` модель, фактические `tokens_in/out`, `usd`, p50/p95 задержки, доли отказов по уровням, настоящие `unsupported_claim_rate` и `stability` (при выключенном кэше — `F-31`). Запись фикстур — в отдельный git-игнорируемый каталог, чтобы не трогать 12 отслеживаемых файлов `data/fixtures/llm/extract-v2/S1` | `docs/report/live-probe.md` (новый), `agent/build.py` (`--record` в иной каталог) | прогон: `& .venv\Scripts\python.exe -m agent.build --scenario S1 --record` (в каталог probes) | закрывает «мы не знаем, что продукт делает на живом входе»; даёт числа для `F-54` |
| F-54 | **Пороги `docs/12` § 4 — числами этого прогона:** `usd_per_scenario ≤ 2`, `latency_p95 ≤ 15 мин`, `finding_recall ≥ 0.70`, `schema_validity ≥ 0.95`, `stability ≥ 0.60` как ассерты над артефактами прогона, а не над выдуманным `usd < 0.5` в `tests/test_pricing.py:63` | `eval/metrics.py`, `tests/test_metrics.py`, `tests/test_pricing.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_metrics.py` | находка «пороги не закреплены там, где их считают»; после `F-53` появляется право на конкретные значения |
| F-55 | **Фикстуры v2 и версия в фикстуре:** по итогам `F-53` решить, переносить ли живые ответы в `data/fixtures/llm/extract-v2/S1`; `RecordedClient` сверяет `prompt_version` записанного ответа с запрошенным; харнест строит каталог фикстур из `config.prompt_version` вместо хардкода `extract-v1` | `agent/llm/client.py:53-102`, `eval/harness.py:386`, `data/fixtures/llm/extract-v2/S1`, `tests/test_extract.py` | `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_extract.py tests/test_llm_client.py` | `F-34`/`F-35` в живой части: 12 живых ответов v2 не читает ни один тест, офлайн-контур под паспортом `v2` играет ответами `v1` |

**Что в этот раздел сознательно не входит.** «Насколько хорошо модель находит нарушения» — это
ответ на гипотезу H2, а не проверка: он ложится в отчёт эксперимента и кодом не чинится. Качество
ответов модели мы не тестируем; тестируем, что ни один вывод не появляется без ссылки на документ.

## Чего в этом списке нет и почему

Батчи 4, 10, 11 (U-02 `settings`, U-03 `llm/client`, U-06 `extract`, U-13 `explain`,
U-14 `build`, U-15 `runmeta`, U-20 `harness`) — 175 тестов без мутационной проверки: файлы
в чужой незакоммиченной правке. Правки для них появятся только после того, как аудит по ним
состоится; заранее придумывать их — значит гадать.

## Ход выполнения

Здесь правки отмечают сделанными: что вошло и чем доказано. Формулировки задач — секции A–H
выше, порядок — таблица `P-xx`. Доказательство по умолчанию: тест зелёный после правки и
волна мутаций, где каждая правка чистого файла поймана, а откат сверен с `HEAD`.

| Дата | Правка | Спецификации | Что вошло | Доказательство |
|---|---|---|---|---|
| 2026-12-12 | `P-01` | `F-01` | `tests/test_boundaries.py`: AST-скан `agent/assess.py`, `agent/graph.py`, `agent/meta.py`, `rules/compile.py` на модель, текст и сеть (ловит и относительные, и динамические импорты) и на чтение файлов вне разрешённых функций; инвариант «ветка A не строит граф»; `docs/13` § 6 дополнен обеими строками | 31 тест зелёный; 11 мутаций — 11 убито, 0 выжило; откат каждого файла сверен `git hash-object` с `HEAD` |
| 2026-12-12 | `P-02` | `F-02`, `F-03` | `tests/test_determinism.py`: повтор прогона в чистом процессе с другим `PYTHONHASHSEED` и сравнение байтов `graph.ttl`, `assess.json`, `resolve.json` и `extractions.json` (S1 — весь конвейер, S2 и S3 — повтор после извлечения фактов); порядок входа `resolve` и порядок вставки троек не меняют вывод; `test_s*_is_deterministic` сравнивают байты, а не только `canonical_hash`; `docs/13` § 6 переписан под фактическую проверку | 9 тестов зелёный, набор 608 тестов зелёный; 5 мутантов, 9 прогонов: убито 5, выжило 4 прогона (один эквивалентный мутант и один невидимый по построению); откаты сверены с `HEAD`; +62 с к `make test` |
| 2026-12-12 | `P-03` | `F-04`, `F-06`, `F-07` | `tests/test_assess.py`: пара «доказанное + недоказанное» внедрения одного актива — `compliant`, доказательство решает, находки нет; матрица `sec:status` (нет узла, пустая строка, `in-review`, `implimented`, `активна`, `unconfirmed`) — везде `unconfirmed`/0.5 с находкой, и то же на правиле, где доказательство не требуется; правило без `on_partial` (`FSTEC17-UPD.1`) даёт находку из `on_fail` в статусах `planned`, `unconfirmed` и мусорном; зафиксирован приоритет «лучшее внедрение актива побеждает»; `docs/09` дополнен Т15 | 42 теста окна зелёные, набор 620 тестов зелёный; 9 мутантов `agent/assess.py`: убито 8, выжил 1 — эквивалентный (заметка ниже); откаты сверены с `HEAD`; +3 с к `make test` |
| 2026-12-12 | `P-04` | `F-05` | датасет поднят до `gold-v3` (ADR-0018): в S2 появился актив с двумя внедрениями одной меры — `ci:logs-ad-01` с доказательством и `ci:logs-ad-02` без (раздел «Журналы аутентификации» в приказе о допуске, запись извлечения, алиас); в эталон S2 добавлены положительный `X-UNCONFIRMED-logs-ad-02` и запрещающий `FSTEC17-RSB.2-ad-s2`; новый тест в `tests/test_scenario_s2.py` проверяет пару, `tests/test_dataset.py` — состав эталона (42: 14 + 28); перепинены счётчики заморозки, обновлены README, `docs/00`, `docs/05`, `docs/06`, `docs/08`, `docs/09`, `data/gold/*` | падало до: тот же тест на старом корпусе — `assert [] == ['ci:logs-ad-02']`; после: окно `tests/test_scenario_s2.py` — 7 passed, `tests/test_dataset.py` + `tests/test_gold_freeze.py` — 24 passed, набор 622 passed, ruff чист; волна мутаций 7 (4 в `agent/assess.py`, 3 в `agent/meta.py`) — убито 7, откаты сверены с `HEAD`; офлайн-метрики пересчитаны: S2 `finding_recall` = `finding_precision` = 1.00 по 9 ассертам |
| 2026-12-12 | `P-12` | `F-19` | деньги перестали быть числами «на веру»: `agent/pricing.py` отвергает `.nan`/`.inf`/ноль/минус в тарифе, курсе и счётчиках токенов (YAML читает `.nan` и `.inf` как числа, прежняя проверка «положительная цена» их пропускала); `tests/test_pricing.py` +32 теста — 20 на реестр, 9 на учёт токенов и 3 на согласие доки с реестром: таблица тарифов, оценка одного прогона и итог серии обязаны вытекать из `eval/configs/models.yaml`, порог H2 читается из таблицы порогов `docs/12-protocol.md`, вывод «по цене модель не выбрать» держится запасом в 5 раз; удалён `test_cost_of_a_scenario_is_far_below_the_protocol_threshold` — он хардкодил 24/34 тыс. токенов и $0.50, не связанные ни с реестром, ни с протоколом | падало до: те же тесты против `agent/pricing.py` из `HEAD` — 29 failed, 20 passed; после: `tests/test_pricing.py` — 49 passed, набор 654 passed, ruff чист; волна мутаций 14 (8 в `agent/pricing.py`, 5 в `docs/models.md`, 1 в `docs/12-protocol.md`) — убито 14, выживших нет, откаты сверены по `git hash-object` |
| 2026-12-12 | `P-17` | `F-29`, `F-35`, `F-43` | записанный ответ начал называть промпт, который его породил: в формат фикстуры вошло `prompt_version`, `RecordedClient` сверяет его рядом с `request_id`, `RecordingClient` пишет рядом с ним же; версию промпта передают все места сборки клиентов — `agent/build.py` (запись и офлайн-чтение), `agent/explain.py` (новый `_offline_client`), `eval/harness.py` (офлайн обеих веток и запись фикстур ветки A); 62 записанных ответа `extract-v1`/`extract-v2`/`explain-v1` получили это поле по имени каталога. У `RunMeta` сняты дефолты `8192`/`None` (поля вызова перенесены выше `repeat`) и добавлена валидация: бюджет ответа ≥ 1, пустая строка режима рассуждения — отказ. `fixture_path` проверяет имя после подстановки: проскочит разделитель — вызов упадёт, а не запишет файл вне корня. Тесты: 8 враждебных `request_id` + тест на намеренно расширенный белый список; матрица «фикстура ↔ промпт» и кейс батча 4 (файл `extract-v1` в каталоге `extract-v2`); 12 живых ответов `extract-v2` прогоняются через валидатор и `check_quotes` — раньше их не читал ни один тест; kwargs запроса (`max_tokens`, `temperature`, `timeout`, `reasoning_effort`) сверяются с нестандартными настройками; состав полей паспорта закрыт, `run.json` содержит бюджет и режим, включая `reasoning_effort = "low"`; офлайн-прогон `build`, `explain` и обе ветки харнеста отказываются брать ответы другой подсказки. `docs/13` (U-03, CLI `--record`) описывает новый формат | падало до: те же тесты против `HEAD` (код и данные откачены `git stash`) — 32 failed, 149 passed; после: окно 6 файлов — 182 passed, набор 699 passed, ruff чист; волна мутаций 20 (6 `agent/llm/client.py`, 2 `agent/build.py`, 2 `agent/explain.py`, 4 `eval/harness.py`, 4 `agent/runmeta.py`, 2 в записанных ответах) — убито 20, выживших нет; откат каждого файла сверен `git hash-object` |
| 2026-12-12 | `P-18` | `F-30`, `F-44`, `F-45`, `F-46` | объяснение находки перестало сниматься весь прогон: любая ошибка клиента (`LlmError` — недоступность, обрезанный на лимите ответ, битая или чужая фикстура) конвертируется в `ExplainError` по находке, CLI продолжает остальные и пишет `status: "failed"`; повтор остался только на провале валидации, при недоступной модели ровно один вызов. Тесты `tests/test_explain.py`: 24 → 38 — CLI с одной битой фикстурой даёт код 0, ровно одну строку `failed` с причиной и сводку «объяснений 8, отказов 1»; `MAX_TRIPLES == 40` как контракт ADR-0006, точный состав подграфа при `max_triples=3` и эталонный состав всего подграфа (он же сверяется в чистом процессе с другим `PYTHONHASHSEED`, вместо «дважды вызвать функцию в одном процессе»); `allowed_ids` — точный набор по S9 и отдельный кейс «класс онтологии и литерал ссылкой не становятся», блок «Допустимые ID» в промпте обязан равняться этому перечню; второй промпт ретрая сохраняет задачу и несёт ошибку `summary: 1 is not of type 'string'`; «находки есть, каталога ответов нет» → код 2, файл не пишется; `unsupported_claim_rate` в `explain.json` = 1/3 на объяснителе с заведомо известной долей отбраковки; пустой подграф → отказ без вызова модели; `--live` не трогает фикстуры. Данные не менялись: эталон состава подграфа (11 троек) лежит в тесте. Контракт ошибок и список тестов обновлены в `docs/13` (U-13), вопрос про код выхода при отказе каждой находки — `docs/09` Т16 | падало до: тот же файл тестов против `HEAD` `agent/explain.py` (откат и возврат сверены `git hash-object`) — 4 failed, 34 passed; после: окно — 38 passed, набор 712 passed, ruff чист; волна мутаций 14 (`X1` прежняя конвертация, `X2` снятая конвертация, `E1`, `E2`, `E3`, `E5`, `E6`, `E7`, `E8`, `E15`, `E15b`, `E16`, `E18`, `E22`) — убито 13, выжил один, и он эквивалентный (`E6`, заметка ниже); откат каждого прогона сверен `git hash-object`, после волны `git status` чистый |
| 2026-12-12 | `P-20` | `F-31`, `F-38` | харнест не менялся: `F-31` и `F-38` описывают контракты, которые код выполнял и раньше, — не хватало проверок, и батч 11 показал это семью зелёными мутациями. Круг `tests/test_harness.py` 24 → 30; хелпер `copy_catalog` делает копию каталога записанных ответов с известным учётом (в боевых `explain-v1` `tokens_in` и `seconds` нулевые, поэтому учёт объяснений на них непроверяем в принципе). Новое: повтор матрицы обязан снова спросить модель — у обоих повторов 9 600 токенов на входе и задержка 3 400 мс, иначе второй повтор есть копия первого из кэша при `stability == 1.0`; учёт обеих веток сходится на заданном учёте (13 × 1000 токенов на извлечении и по 200 на объяснение, `latency_p95_ms == 9000`); стоимость — тариф реестра: во всех ответах поле `usd` отравлено значением 999, в сводке по-прежнему 0,009148 $; `schema_validity == 1 − 1/14` на чанке, ответившем невалидно (14 ответов на 13 запросов); `explanations_failed == findings == 9` для S2 без каталога объяснений и ровно 0 для S3; `stability == 1.0` в каждой ячейке «модель × архитектура × сценарий × повтор» на двух сценариях; пустой граф → `coverage` в `metrics_undefined`, обычно оцениваемому контуру — нет. `docs/13`: строка U-20 обещала «OFFLINE на кэше» и возвращаемый `RunResult` — заменена фактическим контрактом | волна мутаций 7 — ровно те коды батча 11, что остались зелёными: `M-H1` (кэш), `M-H4` (группировка стабильности), `M-H5` (`coverage`), `M-H7` (повторы схемы), `M-H8` (обнулённая стоимость), `M-H9` (потеря метра объяснений), `M-H11` (счётчик отказов) — убито 7, выживших нет, каждый убит своим тестом (`M-H8` — тремя). Для правки без изменения кода «падало до» — это сами мутанты: до правки все семь давали зелёный набор. `eval/harness.py` правкой не менялся, поэтому откат каждого прогона — `git checkout --` со сверкой `git hash-object` с `HEAD` (`441e561edf766f53cf83ee2845337f3c3ea3e693`), после волны `git status` чистый; после: окно 30 passed (75 с), набор 718 passed (5:15), ruff `check` и `format --check` чисты |
| 2026-12-14 | `P-28` | `F-49` | «в `make test` нет сети» держало только договорённость (D-10/D-11): маркер `llm` объявлен и не использован, `addopts` = `-q`. Теперь: `pyproject.toml` — `addopts = '-q -m "not llm"'`; `Makefile` — цель `eval-live` (`uv run pytest -m llm --live`) и она же в `.PHONY`; `tests/conftest.py` — флаг `--live` и замок без него (живые тесты пропускаются); `tests/test_network_guard.py` — 7 поведенческих проверок, каждая поднимает pytest подпроцессом с фактическим конфигом, поэтому кривое выражение маркеров, переименованная опция и цель без флага краснеют здесь, а не в живом прогоне: маркер объявлен и применён, обычный сбор живое не собирает (код выхода 5), `-m llm` собирает ровно то, что нашёл AST-скан по `tests/test_*.py`, `-m llm` без `--live` не выполняет ни одного живого теста, `--live` принят конфигом, `eval-live` отбирает по маркеру, передаёт флаг и перечислен в `.PHONY`, а `make test` живое не отбирает, и обычные тесты под общим конфигом выполняются, а не пропускаются; `tests/test_llm_live.py` — якорь живого слоя (одна помеченная заглушка, наполняет `P-31`); `AGENTS.md` — блок команд | «падало до»: 4 failed, 1 passed (23 с) — обычный сбор собирал живой тест, `-m llm` не собрал ничего, цели в `Makefile` нет, причина пропуска не называет флаг. После: 7 passed (26 с); фактический `make test` собирает 725 тестов из 726 и один deselect-ит (якорь); набор 725 passed, 1 deselected, 3 warnings за 5:51; ruff `check` и `format --check` чисты. Волна: 11 мутантов по четырём файлам правки, убито 10 тестами (каждый своим: `M1`/`M2` — сбором, `M3` — объявлением маркера, `M4`/`M5`/`M6` — целью `Makefile`, `M7` — четырьмя проверками сразу, `M8`/`M9` — расходом замка, `M11` — прогон разрывается на старте ошибкой конфига и ни один тест не выполняется), `M10` не убит ни одним тестом и пойман сверкой итога прогона (см. заметку ниже), выживших мутантов нет. Откат каждого прогона — по снимку рабочего файла (все четыре файла изменены самой правкой и ещё не закоммичены), побайтово плюс `git hash-object`; после волны `git status` показывает только файлы правки. Отклонение по составу файлов (согласовано): `Makefile` назван в тексте `F-49`, а `tests/test_llm_live.py` и `tests/conftest.py` добавлены, потому что без помеченного теста и флага защитник не отличает «живых тестов нет» от «фильтр сломан» |
| 2026-12-14 | `P-29` | `F-50` | потолок трат живого прогона перестал быть обещанием: `agent/pricing.py` — `SpendLedger` (лимит, потраченное, число вызовов, родительский контур; `chain` / `check` / `charge`) и `BudgetedClient`, который проверяет предел **до** обращения к сети и списывает фактическую стоимость по тарифу реестра после (поле `usd` ответа игнорируется); оценка верхняя: вход — по длине промпта с запасом (`CHARS_PER_TOKEN = 2`), выход — по потолку `max_output_tokens`; `live_budget_usd()` разбирает `LIVE_BUDGET_USD` строго (мусор, минус, `nan`, `inf` → `PricingError` с именем переменной, пустая строка — «не задано», 0 легален), константы `USD_PER_SCENARIO_LIMIT = 2.0` и `EXPERIMENT_BUDGET_USD = 50.0` — из `docs/12`; `DEFAULT_REGISTRY` переехал из `eval/harness.py` в `pricing` абсолютным путём. `agent/build.py` — `_paid_client()` оборачивает клиента только для `cloud` и только если счётчик не передан, обёртка стоит **под** кэшем (повтор из кэша не платит второй раз), отказ — `BuildBudget(BuildError)` → код CLI 2 и сумма в stderr. `eval/harness.py` — `_budget_limit` / `_cell_ledger` / `_guarded`: у прогона один счётчик на обе стадии (объяснения платят из бюджета извлечения), каждый прогон платит в счётчик эксперимента, офлайн не оборачивается, `BuildBudget` / `PricingError` → `HarnessError`. 17 новых тестов (22 кейса): 11 в `tests/test_build.py` — ноль вызовов при `LIVE_BUDGET_USD=0`, `recorded` предела не знает, $2 по умолчанию, отказ на середине прогона, трата по тарифу при отравленном `usd=999`, модель вне реестра, потолок ответа в оценке, консервативность оценки входа, платёж только за живой вызов (кэш не платит), 6 мусорных значений предела и пустое значение; 6 в `tests/test_harness.py` — нулевой бюджет матрицы, мусорный бюджет, предел эксперимента $50, объяснения и граф-ветка платят из одного счёта, офлайн-матрица предела не знает (S3 с объяснениями граф-ветки + ветка A со стабом). `docs/13` — U-14 (сигнатура целиком, `BuildBudget`, инвариант бюджета, коды CLI) и U-20 (контракт живой матрицы); `docs/09` Т18 | падало до: `tests/test_build.py` против `HEAD` `agent/pricing.py` и `agent/build.py` (откат по снимку рабочего файла, возврат сверен `git hash-object`) — ошибка сборки: `BuildBudget` в `HEAD` нет (0 вхождений), `SpendLedger` — 0; живое окно `tests/test_harness.py` — 5 failed, 3 passed (`DID NOT RAISE HarnessError`, «объяснение ушло в сеть за пределом бюджета»). После: `tests/test_build.py` — 34 passed (29 с), живое окно `tests/test_harness.py` — 8 passed (23 с), набор — 747 passed, 1 deselected за 5:51 (сбор 747/748, прирост ровно 22 кейса к базовым 725), ruff `check` и `format --check` чисты (70 файлов). Волна: 24 мутанта (11 `agent/pricing.py`, 6 `agent/build.py`, 7 `eval/harness.py`) — убито тестами 23, каждый своим; выжил `H6` (офлайн ставится под предел прогона): прежняя офлайн-проверка была на S1, одной архитектуре и без дошедших до модели объяснений — до обёртки не доходила; после того как она переписана на S3 (объяснения граф-ветки) и к ней добавлена ветка A со стабом, перепрогон `H6` и `B6` — оба убиты (`BudgetError` на объяснениях при пределе $0, `BuildBudget` на повторе из кэша), выживших нет. Откат каждого прогона — по снимку рабочего файла, побайтово плюс `git hash-object` (`agent/pricing.py` `827c9db1…`, `agent/build.py` `ee8214d9…`, `eval/harness.py` `30798b88…`); после волны `git status` показывает только файлы правки. Отклонения по составу файлов: `docs/13` и `docs/09` (контракт U-14/U-20 изменился, `.env` для предела не работает); тесты бюджета сознательно не трогали `tests/test_pricing.py` (файл в реестре за `P-12`) — потолок проверяется через публичные пути сборки и матрицы; тест объяснений патчит приватную фабрику `h._clients`: публичный шов `run_matrix(client=…)` один клиент, а паре «извлекатель + объяснитель» нужно два, отдельного параметра у матрицы нет |

**Отклонение от формулировки `F-01`.** Она запрещала чтение файлов всем четырём модулям; у `rules/compile.py` каталог правил и `_schema.yaml` — входные данные модуля, без них он не работает. Исключение названо именами загрузчиков (`_schema`, `load_rules`), и отдельный тест не даёт ему расшириться. `docs/13` § 6 описывает ровно это.

**Заметка к `F-03`.** Межпроцессная проверка байтов живёт в `tests/test_determinism.py`, а не в
трёх файлах сценариев: каждый лишний процесс стоит 11 секунд импорта `litellm`, а проверка одна.
В `test_s*_is_deterministic` осталось сравнение байтов двух сборок в одном процессе — оно ловит
протечку состояния между сборками. Чтобы дешёвый контур драйвера не разъехался со сборкой,
в тесте есть AST-проверка порядка шагов: `resolve` → `materialize` → `validate` →
`apply_quarantine` → `serialize`.

**Формулировка `F-03` была неточна.** Там сказано, что правка обязана валить мутант `M-05`
(хэш графа без сортировки). Байты графа от `canonical_hash` не зависят, поэтому сравнение байтов
`M-05` не видит и не может видеть. Мутант убит другой проверкой этого же среза — сравнением
канонического хэша графа, собранного прямым и обратным порядком вставки троек
(`test_serialization_ignores_the_order_of_insertion`). Тот же мутант и по-прежнему убивается
вне круга — `tests/test_graph.py::test_s9_graph_matches_golden_fixture`.

**Эквивалентный мутант, оставленный как есть.** Убрать `sorted()` в обходе сущностей внутри
`materialize` (`agent/graph.py`) набор не замечает: порядок добавления троек не наблюдаем —
сериализатор и канонический хэш сортируют сам. Отсюда отдельная проверка того, что вывод не
зависит от порядка вставки: если `rdflib` перестанет сортировать сам, тест об этом скажет.

**Заметка к `F-06`.** Мутант `M2` из батча 9 (`else "compliant"`) эквивалентен: убить его
нельзя, и правка это проверяет, а не обходит. `compliant` не может попасть в `require.status`
(`rules/compile.py` — `Literal["planned", "implemented", "failed", "unconfirmed"]`), а
`_status` первым делом сравнивает значение со `"implemented"`, поэтому незнакомый статус
в обоих случаях остаётся `unconfirmed`. Тот же дефект проверяется мутантами, которые
результат меняют: `else "implemented"` и снятие нормализации (`status or "implemented"`) —
оба убиты матрицей статусов.

**Почему в матрице приложено доказательство.** Без `sec:evidencedBy` внедрение попадает в
`unconfirmed` и по правильной ветке («нет доказательства»), и по мутанту, который превращает
мусорный статус в `implemented`, — сравнение стало бы вакуумным. С доказательством разница
видна: `compliant/1.0/без находки` против `unconfirmed/0.5/unconfirmed_control`.

**Найдено по ходу `F-04`.** Приоритет статусов означает «лучшее внедрение актива побеждает»:
в паре `planned` + `failed` одного актива чек-лист отдаёт `planned`, а `failed` виден только
в `alternatives` и своей находки не даёт. Так работает сейчас; тест это фиксирует, а вопрос
«показывать ли просроченное внедрение рядом с планом» записан в `docs/09` как Т15.

**Тесты `P-03` не трогали живой слой и данные.** `rules/fstec17-core.yaml` и каталог правил
не менялись: тест сам проверяет, что у `FSTEC17-UPD.1` нет `on_partial`, и падает с внятным
сообщением, если правило его получит.

**Почему `P-04` стал правкой датасета.** В плане правки кластер `P-04` выглядел
невинно: `data/scenarios/S2/**` и `expected/findings.yaml`. Но `findings.yaml` всех
трёх сценариев лежит в манифесте заморозки под `sha256`, и правка ожиданий роняет
шесть проверок: хэш S2 и счётчики в `tests/test_gold_freeze.py` (13/27/40), четыре
счётчика в `tests/test_dataset.py` (всего ассертов, 8 + 6 в S2, 8 и 7 совпадений).
То есть датасет не давал выразить инвариант, который требует `F-05`, — и это не
поломка тестов, а штатная процедура: `data/gold/README.md` прямо пишет, что правка
любого файла из манифеста — новая версия. Решение владельца: объявляем `gold-v3`,
основание — ADR-0018. Цена: метрики на `gold-v3` несравнимы с `gold-v2`
(знаменатель `finding_recall` на S2 вырос с 8 до 9), а живые прогоны матрицы
пересчитать сейчас нельзя — ключей моделей нет, поэтому в отчёте они остаются
цифрами `gold-v2`.

**Отклонение от кластера `P-04`.** Кроме `data/scenarios/S2/**` затронуты
`data/fixtures/llm/extract-v1/S2/doc_access-order_c00.json` (записанный ответ
извлечения — без него пара не попадает в граф), `data/aliases.yaml` (иначе второе
внедрение получает канонический ID вида `ci:auto-…` и эталон нельзя зафиксировать)
и `data/gold/manifest.yaml` с `data/gold/README.md`. Записанный ответ теперь
дополнен вручную и дословной записью модели больше не является: цитаты — подстроки
нового чанка, карантин пуст, офлайн воспроизводим; для живых прогонов это не
эталон. Отмечено в ADR-0018.

**Как датасет держит инвариант.** Пара внедрений в корпусе без ассертов в эталоне
бесполезна: находка `X-UNCONFIRMED-logs-ad-02` появилась бы как неожиданная, и
`finding_precision` упала бы ниже 1.00. Именно связка «корпус + ассерт» делает
проверку непустой: мутант «доказанное внедрение перекрывает недоказанное» (скрывает
`X-UNCONFIRMED`) убит именно эталоном, а не только тестом пары.

**Волна мутаций `P-04` — 7/7.** Убиты: выбор худшего внедрения (`min` → `max`),
перестановка `compliant`/`unconfirmed` (тот самый кейс батча 14, где круг был
зелёный на `566 passed`), выбор первого внедрения из запроса, дубль победителя в
`alternatives`, «доказанное перекрывает недоказанное», снятие `FILTER NOT EXISTS` по
доказательствам и распространение `X-UNCONFIRMED` на `planned`. Выживших нет,
эквивалентных нет.

**Почему `P-12` мутировал документы.** Правка делится пополам: «правильно считать
стоимость» и «не врёт ли дока про стоимость». Первые восемь мутантов — обычный
откат проверок в `agent/pricing.py` (`isfinite` убран, тариф и курс проверяются
только на знак, кэш по тарифу свежего входа, доллары без курса). Но проверки
согласия доки код не убиваются: они читают `docs/models.md` и
`docs/12-protocol.md`, поэтому для них мутировались сами документы — тариф на
рубль выше реестра, оценка прогона вне диапазона реестра, итог серии ×10, снятый
вывод о нерезультативности критерия, заниженный втрое диапазон токенов и порог H2
до `$0,05`. Все пять убиты. Это и есть ответ на `F-19`: дока больше не может
разъехаться с реестром незаметно.

**Откат `agent/pricing.py` — по снимку, а не по `HEAD`.** Файл изменён в рамках
самой правки и на момент волны ещё не был закоммичен, поэтому базой возврата служил
снимок рабочего файла (хэш `418ced9f1a8202a6b8ac6bf1631f3a5374b64450`), а не
`HEAD:agent/pricing.py` (`d80c45e90faa876630d4085801e91af8835432eb`). Проверка та же
что и в прежних волнах: побайтовое сравнение со снимком плюс `git hash-object`.
`docs/models.md` и `docs/12-protocol.md` были чисты по git, для них откат ещё и
сверялся с `git status` — после волны дерево чистое, кроме трёх файлов правки.

**Отклонение от формулировки `F-19`.** Она просила «зафиксировать ожидаемый порядок
величины — порог H2». Порядок зафиксирован только там, где он и есть вывод:
запас до порога не меньше пяти раз, иначе критерий стоимости снова начинает
различать модели и вывод в доке надо переписывать. Во всём остальном сравниваются
точные значения с допуском в копейку таблицы, а не порядки: сверка «порядками» не
ловит ни сдвиг тарифа, ни перепутанный курс. Итог серии сверяется с допуском 50 % —
ровно та точность, которую сама дока объявляет для оценки токенов.

**Что теперь нельзя сделать молча.** Поднять тариф в реестре и оставить цифры в
`docs/models.md`; ужесточить порог H2 в протоколе и не пересмотреть вывод о выборе
модели; пропустить в отчёт `nan` в колонке стоимости — среднее по прогонам тоже
становится `nan`, и сравнение моделей перестаёт существовать. Цена: таблицы доки
стали частью контракта, косметическая правка числа в них — это падение теста, и
это намеренно.

**Формулировка `F-43` была неточна.** В ней сказано, что `_UNSAFE` вырезает только `/` и
потому бэкслэш уходит в путь. `_UNSAFE` — белый список (`[^A-Za-z0-9._-]+`), бэкслэш в нём
гасится тем же механизмом, что и слэш: `fixture_path(root, "..\\..\\evil")` возвращал путь
внутри корня и до правки. Неверным было другое — «проверки нет»: мутант «добавь `\` в белый
список» (батч 10, `C4`) давал `568 passed`, то есть расширение списка разделителем набором не
замечалось. Теперь имя проверяется после подстановки (`path.name != f"{stem}.json"` →
`LLMUnavailable`), а тест намеренно расширяет белый список `/` и требует отказа; рядом —
8 враждебных `request_id` с проверкой, что имя собрано только из белого списка.

**Формат записанного ответа — не ADR.** Новое поле описано в `docs/13` (U-03 и `--record`):
`schemas/`, `ontology/` и `rules/_schema.yaml` не меняются, и ни одна из 62 существующих записей
не стала невалидной — значение проставлено по имени каталога. Сверка включается только там, где
вызывающая сторона объявила версию: тесты, которые читают каталог «как есть», оставлены как
есть, а один источник версии промпта (настройки ↔ каталог ↔ паспорт) — правка `P-24` (`F-34`,
`F-47`).

**Отказ доходит «сырым» `LLMResponseError` (снимено в `P-18`).** Офлайн-объяснение
(`agent/explain.py`) и офлайн ветка A харнеста при несовпадении версии падали с
`LLMResponseError`, а не с `ExplainError` и `HarnessError`: подмена больше не проходила
молча, но то, как прогон её оформляет, было не разобрано. `P-18` довела объяснение до
контракта U-13 — любая ошибка клиента становится `ExplainError` по находке; у ветки A
харнеста поведение оставлено как есть (своей спецификации в реестре нет, смежная — `F-38`).

**Волна мутаций `P-17` — 20/20, один мутант пришлось доубивать.** Первые 19 убиты сразу;
`H3` (офлайн-ветка A читает каталог без сверки версии) выжил по причине, которой в реестре не
было: записанных ответов ветки A (`llm-only-v1/**`) в репозитории нет вообще, поэтому проверить
эту ветку можно только синтетическим каталогом. Добавлен тест, который живым прогоном с
заглушкой сети записывает ответ ветки A, портит ему `prompt_version` и требует отказа; после
этого `H3` убит. Остальные мутанты: снятая сверка версии, сверка только при непустом значении в
фикстуре, незаписанная версия, расширенный белый список, снятая страховка имени, снятая сверка
`request_id`, четыре места сборки клиентов без версии, вернувшиеся дефолты `RunMeta`, снятые две
проверки паспорта, паспорт с дефолтами вместо значений настроек и две перемаркированные фикстуры.

**Что теперь нельзя сделать молча.** Переложить записанный ответ между каталогами версий
промпта или переименовать каталог: поле внутри обязано совпадать с каталогом, это проверяется по
всем 62 записям. Собрать прогон с другим бюджетом ответа или другим режимом рассуждения и не
записать это в паспорт: полей без дефолтов не избежать, забытый параметр — ошибка сборки
паспорта, а не совпадение с дефолтом. Ответ настоящей модели перестал быть непроверенным: 12
живых записей `extract-v2` проходят схему, сверку `chunk_id` и `check_quotes`, раньше их не
читал ни один тест. Цена: любая новая запись обязана нести `prompt_version`, а живой ответ
модели — пройти валидатор, иначе круг падает на данных, а не на оценке.

**Эквивалентный мутант `E6` (снятый `items.sort()` в обходе подграфа).** Единственный
выживший в волне `P-18`, и он ничего не меняет: `build_subgraph` строит список смежности из
`store.triples()`, а тот отдаёт тройки уже отсортированными (`agent/store.py:135`,
`sorted(..., key=_sort_key)`), поэтому порядок обхода не зависит от снятой сортировки.
Проверено не чтением: обход без `items.sort()` давал тот же состав на лимитах 3, 5, 8, 12 и
40 (зонд `%TEMP%\opencode\probe-p18.py`). Вместо «убийства» эквивалента заказаны проверки,
которые ловят настоящую порчу порядка: точный состав при `max_triples=3` (`E5` убит) и
записанный эталон состава (`E15` и `E15b` убиты). Если `RdflibStore` когда-нибудь перестанет
сортировать сам, это станет видно по эталону, а не молча.

**Отказ каждой находки — это код 0, а не падение.** Пока `LLMResponseError` проходил мимо
`main`, каталог ответов целиком от другой подсказки ронял CLI без `explain.json`. После
конвертации (`F-30`) та же ситуация даёт код 0 и девять строк `status: "failed"` с причиной в
каждой: подмена по-прежнему не объясняет находки чужим текстом, но перестала быть аварийным
остановом. Отдельного кода выхода для «отказало всё» в контракте U-13 нет, придумывать его
молча не стали — вопрос записан в `docs/09` как Т16 с вариантом по умолчанию «как сейчас»,
поведение зафиксировано тестом
`tests/test_explain.py::test_cli_offline_refuses_explanations_recorded_for_another_prompt`.

**Эталон подграфа лежит в тесте, а не в файле-фикстуре.** `F-44` просит «сравнение с
записанным эталоном»: записаны 11 троек списком в `tests/test_explain.py` и они же сверяются
во втором процессе с другим `PYTHONHASHSEED`. Отдельный файл под это не заводился: он ничего
не добавляет к проверяемому (состав тот же) и при этом попал бы в каталог данных, за который
отвечает заморозка.

**Метрика агрегата проверяется CLI, а не юнит-тестом.** Реестр к `F-45` советовал «плюс
юнит-тест `_aggregate_rate`»: он не написан — это приватный хелпер, а цифра, за которую
отвечает правка, живёт в `explain.json`. Кейс `--live` с объяснителем, у которого заведомо
одно утверждение из трёх сослано вне подграфа, даёт `1/3` ровно и проходит через ту же
сборку отчёта, которую читают `eval` и экран.

**Что у мутантов объяснения нет владельца.** `E11` (снять `extra="forbid"` с модели ответа)
проверена отдельно и выживает — `38 passed`: ни одна спецификация реестра её не закрывает
(`F-36` — про enum статуса в `extract`, `F-37` — про байты промпта). `E12` (`RecordingClient`
навешивается и на `--live`) тоже была без владельца и убита попутно: тест доли отброшенных
утверждений требует, чтобы `--live` не создавал каталог ответов.

**Что теперь нельзя сделать молча.** Потерять объяснения всего сценария из-за одной плохой
записи; объяснить находку по подграфу, которого модель не видела (состав троек и перечень
допустимых ссылок записаны и сверяются в двух процессах); отправить ретрай без текста ошибок
валидации — «попробуй ещё раз» вслепую больше не проходит; заплатить за повторный вызов
мёртвого шлюза; показать в отчёте нулевую долю галлюцинаций, когда утверждения отбраковывались
(агрегат обязан сойтись с известной долей); выдать код 0 и пустой отчёт, когда каталога
ответов нет вовсе. Цена: изменения в обходе подграфа или в лимите 40 троек — это падение
теста, а не «улучшили качество объяснений».

**`P-20` не тронула кода, и это зафиксировано, а не «повезло».** Реестр отводил
`eval/harness.py` роль файла правки, но менять оказалось нечего: `use_cache=False`, сложение
метров двух веток, стоимость по реестру и группировка стабильности по ячейке в коде уже были.
Зелёный набор держали ассерты — «стоимость ≥ 0», «отказов ≥ 0», «стабильность есть». Волна из
семи кодов батча 11 краснеет целиком: проверки отличают работающий харнест от сломанного, а не
констатируют, что «что-то посчитано».

**Мутировать надо все вхождения, а не первое.** Строка `scores["usd"] = meter.usd` встречается
в харнесте дважды — в `_score` (ветка `graph`) и в `_one_llm_only` (ветка A), байт в байт.
Мутант с шаблоном «первое вхождение» был бы убит одним тестом и оставил бы вторую ветку
непроверенной, поэтому `M-H8` применялся к обоим вхождениям; скрипт волны сверяет ожидаемое
число вхождений шаблона (в этой волне — 0 пропусков).

**Учёт объяснений нельзя было проверить на боевых фикстурах — и это дыра в самих фикстурах.**
В `data/fixtures/llm/explain-v1/**` `tokens_in`, `tokens_out` и `seconds` записаны нулями,
поэтому офлайн-прогон ветки `graph` недооценивает себя: в сводку попадают только токены
извлечения, а «потеря метра объяснений» на боевых данных неотличима от нормы. Тест делает
проверяемость (копия каталога с известным учётом), но не данные: нулевой учёт в записях
объяснений — кандидат на владельца в реестре, ближе всех `P-33` (`F-55`, фикстуры v2); в
волне 4 его надо либо заполнить, либо объявить ограничением офлайна открыто.

**`coverage` — не колонка сводки.** Её нет в 18 колонках `SUMMARY_COLUMNS`, и в метрики матрицы
она не попадает никогда: `_score` добавляет её только в отказном случае. Поэтому проверка
двусторонняя: пустой граф → `coverage` в `metrics_undefined`, обычно оцениваемому контуру → её
там нет. Иначе «undefined» стал бы свалкой, куда сбрасывают всё подряд.

**Что теперь нельзя сделать молча.** Включить кэш внутри матрицы и выдать копию первого повтора
за независимое измерение; потерять токены, время и стоимость объяснений в учёте прогона; взять
цену из поля ответа вместо тарифа реестра; показать `schema_validity == 1.0`, когда повтор схемы
был; оставить `explanations_failed` числом, которое ничего не значит; смешать сценарии в одной
группе стабильности; показать 0 % покрытия там, где оценивать было нечего. Цена: правка учёта в
записанных ответах (токены и время объяснений) краснит тесты прогона — намеренно, учёт
сверяется с известными числами, а не с «не меньше нуля».

**Защитник внутри набора не видит «пропустить всё» — это дыра класса, а не этой правки.**
`M10` (замок `--live` применяется ко всем тестам, а не только к живым) оставил круг зелёным:
7 тестов → `7 skipped`, код выхода 0, ни одного падения. Ни один тест внутри набора такое
поймать не может в принципе — проверяющий тест сам оказывается пропущенным. Поймано на уровне
волны сверкой итога прогона («ни одного выполненного теста — это не проверка»). Единственный
механизм, который ловит это штатно, — правило запуска: «ноль выполненных тестов = красный
билд». В реестре такой задачи нет; ближе всех `P-31`, где живой слой станет реальным и цена
ложного пропуска вырастет.

**Почему замка два, а не один.** `addopts -m "not llm"` отсекает живое от `make test`, но
снимается любым `-o addopts=""` (мой штатный способ гонять круги) и любым `-m ...` в командной
строке. Поэтому второй замок — флаг `--live` в `tests/conftest.py`: без него живые тесты
пропускаются, и `-m llm` само по себе деньги не тратит. Цена: моя привычная команда
`-o addopts=""` теперь собирает якорь живого слоя, и полный набор под ней — `passed + 1 skipped`
вместо чистого `passed`. Это намеренно: пропуск с текстом причины честнее, чем молча съеденные
деньги.

**Замер после этой правки имеет свою ловушку.** `addopts` теперь содержит `-q`, поэтому
привычное `-q` в командной строке делает verbosity −2, и pytest перестаёт печатать строку
свода: три прогона набора подряд давали «тихий ноль» — код 0, ни одной `F`, и ни одного
`N passed`. Полный набор надо снимать либо совсем без `-q` (тогда он читает `addopts`, как
`make test`), либо с `-o addopts="" -q`, как раньше. Штатная команда реестра
(`-o addopts="" -q`) продолжает работать: `addopts` в ней снят целиком, вместе с `-q`.

**Якорь живого слоя — заглушка, и она обязана быть названа.** `tests/test_llm_live.py` нужен
уже в `P-28`, иначе проверке «в `tests/` есть хотя бы один `@pytest.mark.llm`» нечего находить
и нельзя отличить «живых тестов нет» от «фильтр маркеров сломан». Файл по реестру закреплён за
`P-31` (`F-52`), поэтому здесь он только помечен и пропускается с текстом «живой smoke-набор
пишется в P-31». Риск принят осознанно: строка «живой слой есть» в отчёте означает ровно один
пропущенный тест.

**Что теперь нельзя сделать молча.** Включить живые тесты в `make test` (сбор поймает и
обязан показать, что именно он поймал — проверка сверяется с AST-сканом, а не с числом из
головы); переименовать `--live` и оставить `make eval-live` битым (отдельная проверка гоняет
флаг через конфиг; сам `make` на этой машине отсутствует, поэтому цель разбирается как
текст, а её единственная команда проверяется по-настоящему — две половины не разъедутся
молча); выразить фильтр маркеров с опечаткой; убрать флаг или отбор из цели
`Makefile`; выдать «пропускаем всё под починку» за зелёный прогон — последнее держит пока только
сверка итога, см. выше.

