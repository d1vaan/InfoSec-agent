# Реестр правок тестов по итогам аудита

> Источник: `docs/report/test-audit.md`, раздел «Чинить» (23 пункта). Формат — под
> `docs/08-tasks.md`: одна правка — одна задача, у каждой команда проверки одной строкой.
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
менялись, — статус прежний. Батчи 4, 10, 11 добавят свои пункты после приёмки.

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

## Чего в этом списке нет и почему

Батчи 4, 10, 11 (U-02 `settings`, U-03 `llm/client`, U-06 `extract`, U-13 `explain`,
U-14 `build`, U-15 `runmeta`, U-20 `harness`) — 175 тестов без мутационной проверки: файлы
в чужой незакоммиченной правке. Правки для них появятся только после того, как аудит по ним
состоится; заранее придумывать их — значит гадать.
