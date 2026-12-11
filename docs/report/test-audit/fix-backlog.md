# Реестр правок тестов по итогам аудита

> Источник: `docs/report/test-audit.md`, раздел «Чинить» и детали в
> `test-audit/batch-NN.md`. Формат — под `docs/08-tasks.md`: одна правка — одна задача, у
> каждой команда проверки одной строкой. Всего **55 задач**: `F-01…F-28` (батчи 1–14),
> `F-29…F-48` (батчи 4, 10, 11 — раздел G), `F-49…F-55` (живой контур и сеть — раздел H).
>
> **Нумерация:** в `batch-11.md` находки названы `F-1…F-18` — это **внутренняя** нумерация
> батча, она не совпадает с ID этого реестра. Соответствие — в скобках колонки «Держит»
> (`б11-F-3` и т. п.).
>
> **В `docs/08-tasks.md` сознательно не записано**: файл сейчас в чужой незакоммиченной
> правке (+`docs/08-tasks.md` в `git status`), и пользователь просил не заводить `T-xx`
> до конца аудита. ID здесь — временные (`F-xx`), при переносе получат next `T-xx`.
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
