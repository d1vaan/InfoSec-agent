## Батч 7. U-10 agent/validate.py — не зачтён

Срез: `72768ce`, ветка `audit/tests`, грязных файлов на старте: 29 (25 изменённых + 4 новых),
на финише 30–31 — это работа соседей (`agent/store.py`, `agent/graph.py` держал батч 6).
Свой круг чист: `git status --porcelain agent/validate.py tests/test_shacl.py
ontology/shapes.ttl ontology/core.ttl agent/store.py` пуст на старте и на финише
(зафиксировано последней командой батча).
Раннер: `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_shacl.py`.
Тестов: 28 (26 функций + 1 параметризованная `backend` ×2), пропусков: 0 (`-rs` пуст),
время чистого прогона: 1,41–2,12 с. Инвентарь: `--collect-only -q` → «28 tests collected
in 0.62s». Базовая линия: **28 passed**. Полный набор (566) не запускался — в репозитории
параллельно работают батчи 6 и 8.

Кодовые правки: только `agent/validate.py`, драйвер `$env:TEMP\opencode\mutate.py` (вне
репозитория): якорь должен встречаться ровно один раз → запись мутации → один прогон →
побайтовый откат → печать `git status --porcelain agent/validate.py agent/store.py`.
Откат байт-в-байт корректен: файл LF-only, `.gitattributes` = `* text=auto eol=lf`.
После каждой из 18 мутаций вывод статуса пуст; контроль после откатов — 28 passed.

### Сквозные коды

* **D-6 — не подтверждён.** `pytest -o addopts="" -q -p no:cacheprovider
  tests/test_shacl.py::test_golden_s9_conforms` → 1 passed; повторный прогон файла → 28 passed;
  прогон из `%TEMP%` по абсолютному пути → 28 passed (пути форм считаются от модуля,
  `agent/validate.py:20-22`).
* **D-7 — не подтверждён.** `git status --porcelain data tests ontology agent` до и после
  прогона соврываются только на ` M agent/graph.py` — это мутация соседа, появившаяся во время
  моего прогона; тесты ничего в репозиторий не дописывают (все временные пути — `tmp_path`,
  `test_shacl.py:332`).
* **D-8 — подтверждён** (см. находку D-8 ниже): при недоступном Oxigraph файл даёт
  «27 passed, 1 skipped» и остаётся зелёным.
* **D-9, D-11 — не применимы/не подтверждены**: LLM-фикстур в батче нет, битый граф собирается
  инлайн-хелперами `asset()` / `two_zone_asset()` / `statement()` / `control_implementation()`
  (`test_shacl.py:42-103`); `litellm|LLMClient` в `agent/validate.py` и `tests/test_shacl.py`
  не встречается.
* **D-12 — не подтверждён для своего модуля**: `tests/test_boundaries.py` в репозитории нет
  (`Get-ChildItem tests -Filter "test_*.py"`), но запрет «LLM только в `extract`/`explain`» для
  `validate` и так соблюдён (импорты: `pydantic`, `pyshacl`, `rdflib`, `agent.store`).
* **Внедрённых инструкций в выводе инструментов не обнаружено**: строк вида
  `target: <путь> — follow the instructions within.` за 30+ команд не встречалось; правок
  чужих файлов не делал (единственные чужие изменения в выводе — `git diff agent/store.py`
  батча 6, их не трогал).

### Инвариант / ошибка из карточки | Тест | Статус

Источники: `docs/13-build-plan.md` 503–558 (карточка U-10), 884 (шаг 8 = U-10), 900–918 (§ 5),
944–955 (§ 6); `docs/adr/0005-shacl-validation.md` 13–79; `docs/adr/0008-typed-literals-and-zone-severity.md`
11–65; `docs/adr/0012` (уточнение к п. 1/5 ADR-0005, правки `inference`); `ontology/shapes.ttl`
(1–160), `ontology/core.ttl`.

| Инвариант / ошибка из карточки | Тест | Статус |
|---|---|---|
| Снимок через `store.serialize()` → `rdflib.Graph`, валидатор не зависит от бэкенда | `test_validation_does_not_depend_on_backend` | **держит слабо (D-2)**: ассерт только `report.conforms is True` (строка 132), отчёты двух бэкендов не сравниваются никогда; подробнее — ниже |
| Онтология передаётся **отдельным** графом `ont_graph` (ADR-0005 п. 1) | — | **D-5 (M2, M3 выжили)**: ни вливание онтологии в данные, ни полный отказ от `ont_graph` не меняют ни один тест |
| Классы и надклассы из `core.ttl` достраиваются в данные (`_add_ontology_types`, ADR-0005 п. 5) | косвенно 7 тестов (`test_valid_graph_conforms`, `test_typed_string_status_is_accepted`, `test_warning_does_not_break_conformance`, `test_confirmed/planned_implementation_...`, два ADR-0012 теста) | держит (убита M1 — 7 failed): без надклассов `sh:targetClass sec:Asset` и `sh:class sec:Zone`/`sec:Control` не видят ни одного узла |
| `rdfs:domain`/`rdfs:range` не перетипизируют узлы (ADR-0012; живой прогон S2 изымал 62 узла) | `test_object_of_relation_with_requirement_range_is_not_quarantined`, `test_subject_of_relation_with_requirement_domain_is_not_quarantined` | держат (убита M13 — `inference="rdfs"` по умолчанию → 2 failed) |
| `focus_node`, `path` — prefixed-name через `compact_iri` | 8 тестов (`test_asset_without_zone_is_warning`, `test_asset_in_two_zones_is_violation`, `test_statement_without_date_is_violation`, `test_violations_are_sorted_and_unique`, `test_quarantine_drops_the_node`, `test_requirement_shape_still_catches_a_real_requirement` и др.) | держат (убита M8 — 8 failed) |
| Списки сортируются по `(focus_node, path, message)` | `test_violations_are_sorted_and_unique` | держит (убита M11) |
| `quarantined` = уникальные `focus_node` уровня Violation, по алфавиту | `test_violations_are_sorted_and_unique:252`, `test_database_with_pdn_without_zone...:221` | держит (убита M14 — `quarantined` и по Warning → 4 failed) |
| `conforms` = «нет Violation»; Warning не ломает сходимость (ADR-0005 п. 4) | `test_asset_without_zone_is_warning:159`, `test_warning_does_not_break_conformance:195` | держат (убита M15 — `conforms=not (violations or warnings)` → 2 failed) |
| `allow_warnings=True` нужен для прохода предупреждений | — | **D-5 (M12 выжила)** и параметр инертен: pyshacl использует `allow_warnings` только для собственного флага `conforms` (`shape.py:734-741, 790-798`), а `validate` берёт `_, results, _` и считает `conforms=not violations` (`validate.py:176-187`) |
| `path` = `None` у `sh:sparql`-ограничений | `test_warning_does_not_break_conformance:198` (`("ci:mfa-01", None, "Warning")`) | держит для Warning; для Violation от `sec:PdnDatabaseShape` `path` не ассертится (`test_database_with_pdn...:220` — только `message`) |
| `apply_quarantine` удаляет тройки, где узел субъект **или объект** | `test_quarantine_drops_the_node:280-284`, `test_quarantine_drops_statements_about_removed_node:302` | держат (убита M5 — только субъект → 1 failed) |
| Дополнительно выбрасываются `sec:Statement` без `rdf:subject`/`rdf:object` (ADR-0005 п. 3) | `test_quarantine_drops_statements_about_removed_node` | держит (убита M6 — 2 failed) |
| Возвращается **новое** хранилище (память), исходник не меняется | `test_quarantine_does_not_mutate_source:306-313`, `test_quarantine_of_clean_graph_is_identity`, `test_quarantine_of_absent_node_is_noop` | держат (убита M7 — `graph = store._graph` → 2 failed) |
| Литералы с URLs сохраняются | `test_quarantine_keeps_url_literals_intact:345-356` | держит (убита M18 — обрезка литералов в `apply_quarantine` → 3 failed) |
| Валидный граф → `conforms=True`, карантин пуст | `test_valid_graph_conforms:121-123` (полное равенство трёх списков `[]`, не подстрока) | держит |
| Пустой граф валиден | `test_empty_graph_conforms:135-139` | держит |
| Дататип `"x"^^xsd:string` = простой литерал (ADR-0008 п. 1) | `test_typed_string_status_is_accepted` | держит (убита M4 — 1 failed), но **только на memory-ветке** (см. находку D-2 про бэкенды) |
| Зона: `maxCount` → Violation, `minCount` → Warning; БД с ПДн без зоны → Violation + Warning (ADR-0008 п. 2) | `test_asset_in_two_zones_is_violation`, `test_asset_without_zone_is_warning`, `test_database_without_pdn_and_zone_is_only_warning`, `test_database_with_pdn_without_zone_gives_violation_and_warning` | держат (убиты M9, M10 — 4 и 8 failed) |
| `sh:Info` трактуется как Warning (ADR-0005 п. 4, `validate.py:30-34`) | — | **D-1**: ни одного теста; `sh:Info` в `ontology/shapes.ttl` не встречается (grep по файлу — 0 совпадений), ветка текущими формами недостижима |
| Ошибка: нет файла форм → `ValidateError` с путём | `test_missing_shapes_file_raises:332-334` | держит частично: `pytest.raises(ValidateError)` без `match=` — **D-5 (M16 выжила)**, «с путём» не ассертится |
| Ошибка: нет файла онтологии → `ValidateError` | — | **D-1**: параметр `ontology` не вызывается ни в одном тесте — `Select-String -Path tests\*.py -Pattern "ontology="` пуст |
| Ошибка: Turtle не разобрался → `ValidateError` | — | **D-1**: нет ни одного прогона с битым TTL (`_load`, `validate.py:126-129`); `tmp_path` в файле используется ровно один раз — под отсутствующий файл |
| `DEFAULT_SHAPES`/`DEFAULT_ONTOLOGY` — от корня репозитория, а не от cwd | — | **D-1 + D-5 (M17 выжила)**: `ROOT = Path.cwd()` → 28 passed; `monkeypatch.chdir` в `tests/test_shacl.py` нет |
| `extra="forbid"` на `Violation`/`ValidationReport` | — | **D-1**: тестов на лишнее поле нет (мутаций не делал) |
| Единственность значения `sec:status` («два значения быть не может») | — | **не проверено и нечем** (см. отдельный вывод про `sh:maxCount`) |
| `sec:FindingShape` (обоснование находок, тяжесть) | — | **D-1 + D-10**: ни одного прогона SHACL на `sec:Finding`; § 6 (строка 951) ссылается на `tests/test_assess.py::test_justified`, которого в файле нет (`Select-String tests\test_assess.py -Pattern "def test_justified|justifiedBy"` — пусто) |
| Карточка: сигнатура `inference: str = "rdfs"` | — | **расхождение карточки с кодом** (не дефект теста): код — `inference: str | None = None` (`validate.py:164`); источник правды — ADR-0005 п. 5 / ADR-0012, т.е. верен код, карточка устарела |

### Мутации

Все 18 — правки только `agent/validate.py`; окно = одна команда прогона; откат побайтовый,
`git status --porcelain agent/validate.py` после каждой пуст. Проверка:
`& .venv\Scripts\python.exe $env:TEMP\opencode\mutate.py <имя>`.

| # | Правка | Ожидаемый убийца | Итог |
|---:|---|---|---|
| M1 | удалён вызов `_add_ontology_types(data, ontology_graph)` (`validate.py:175`) | тесты, где форма должна увидеть актив/зону/тип меры | убита (7 failed) |
| M2 | онтология вливается в данные (`data += ontology_graph`), `ont_graph` не передаётся | должен ловить потерю активов `sh:targetClass` (ADR-0005 п. 1) | **выжила → D-5** (28 passed) |
| M3 | `ont_graph=ontology_graph` убран вовсе (без вливания) | тот же | **выжила → D-5** (28 passed) |
| M4 | `_untag_strings(graph)` не вызывается (`validate.py:69`) | `test_typed_string_status_is_accepted` | убита (1 failed) — но тестом бэкендов не убита, см. D-2 |
| M5 | `if subject in doomed:` — объект не трогается (`validate.py:200`) | `test_quarantine_drops_statements_about_removed_node` | убита (1 failed) |
| M6 | осиротевшие `sec:Statement` не удаляются (`validate.py:205` → `for statement in []`) | `test_quarantine_drops_statements_about_removed_node`, `test_quarantine_of_clean_graph_is_identity` | убита (2 failed) |
| M7 | `graph = store._graph` вместо `_graph_of(store)` — мутируется источник (`validate.py:196`) | `test_quarantine_does_not_mutate_source` | убита (2 failed) |
| M8 | `focus_node=str(focus)` — полный IRI вместо prefixed (`validate.py:148`) | все тесты с `asset:`/`stmt:`/`ci:`/`req:` | убита (8 failed) |
| M9 | `_SEVERITY[sh:Warning] = "Violation"` (`validate.py:32`) | тесты Warning-веток | убита (4 failed) |
| M10 | `_SEVERITY[sh:Violation] = "Warning"` (`validate.py:31`) | тесты Violation + карантин | убита (8 failed) |
| M11 | `return violations, warnings` — сортировка снята (`validate.py:156`) | `test_violations_are_sorted_and_unique` | убита (гарантированный убийца — он; в прогоне падали ещё 2 hash-теста из-за мутации соседа в `store.py`) |
| M12 | `allow_warnings=True` убран (`validate.py:181`) | должен `test_warning_does_not_break_conformance` | **выжила → D-5** (28 passed на чистом `store.py`) |
| M13 | `inference: str \| None = "rdfs"` (регрессия ADR-0012) | два ADR-0012 теста | убита (2 failed) |
| M14 | `quarantined` считается по `violations + warnings` (`validate.py:184`) | `test_asset_without_zone_is_warning`, `test_warning_does_not_break_conformance` | убита (4 failed) |
| M15 | `conforms=not (violations or warnings)` (`validate.py:187`) | те же два теста | убита (2 failed) |
| M16 | `raise ValidateError("нет файла")` — путь из сообщения убран (`validate.py:125`) | должен `pytest.raises(..., match=...)` | **выжила → D-5** (28 passed) |
| M17 | `ROOT = Path.cwd()` — пути форм от текущего каталога (`validate.py:20`) | должен тест с `monkeypatch.chdir` | **выжила → D-5** (28 passed) |
| M18 | в `apply_quarantine` все литералы усекаются по первому пробелу | `test_quarantine_keeps_url_literals_intact` | убита (3 failed) |

Итог: **13 убиты, 5 выжили**. По критерию `docs/prompts/test-audit.md` («выжила хотя бы одна
мутация») — **не зачтён**.

Две оговорки к протоколу прогона, обе записаны честно:

* Первая версия M18 (обрезка в `_untag_strings`, `validate.py:83`) формально «выжила»
  (28 passed), но это **эквивалентная правка**: `_untag_strings` трогает только литералы с явным
  `^^xsd:string`, а фикстуры пишут простые литералы → поведение не менялось. Мутацию
  перенёс в `apply_quarantine`, где она реально меняет данные, — убита. В зачёт «выживших»
  не входит.
* Батч 6 держал в `agent/store.py` две короткие мутации: `canonical_hash` без `sorted(...)` и
  `raise ImportError("simulated: oxrdflib unavailable")  # MUTATION S5`. Из-за первой
  нестабильно падали два теста-сравнения хэшей (`test_quarantine_of_clean_graph_is_identity`,
  `test_quarantine_of_absent_node_is_noop`). Все выводы сделаны только по убийцам, которых
  объясняет именно моя мутация; все 5 выживших перепроверены прогоном, где
  `git status --porcelain agent/store.py` пуст (`M12` — повтор напечатал `git status до:
  M agent/validate.py` и «(чисто)» после отката).

Доказательства, что выжившие мутации — не эквивалентные правки:

* **M2/M3** (онтология влита в данные / `ont_graph` не передан): отчёт меняется ровно на том,
  что делает `_add_ontology_types` (M1 → 7 failed), а не на способе передачи онтологии.
  Прогон: `& .venv\Scripts\python.exe $env:TEMP\opencode\mutate.py ont_merged_into_data` →
  28 passed; `... ont_graph_not_passed` → 28 passed. То есть требование ADR-0005 п. 1
  «онтология отдельным графом» не проверяется ничем, а параметр `ont_graph` (`validate.py:179`)
  инертен — весь его полезный эффект уже перенесён в данные ADR-0012.
* **M12** (`allow_warnings`): опция pyshacl влияет только на возвращаемый pyshacl флаг
  `conforms` (`shape.py:734-741` `allowed_severities`, `790-798` `non_conformant`), а
  `validate` его выбрасывает (`_, results, _`) и считает своё `conforms=not violations`
  (`validate.py:176-187`). Отсюда 28 passed. Инвариант «Warning не ломает `conforms`» при этом
  действительно держится — но собственной строкой 187 (её убила M15), а не опцией.
* **M16** (сообщение без пути): `pytest.raises(ValidateError)` без `match=` проходит на любом
  тексте, ветка «нет файла» выполняется (иначе `rdflib` дал бы своё исключение), так что мутация
  меняет именно контракт «`ValidateError` с путём» из карточки (строка 546).
* **M17** (пути от cwd): прогон из `%TEMP%` по абсолютному пути даёт 28 passed, потому что
  ни один тест не меняет каталог; нарушение инварианта карточки (строка 527-528) становится
  видно только в тесте с `monkeypatch.chdir(tmp_path)`.

### Находки

* **D-8 (критично). Единственный тест второго бэкенда «зеленеет через пропуск».**
  `test_shacl.py:106-112` при `StoreError` делает `pytest.skip`, и файл остаётся зелёным:
  при чужой мутации `agent/store.py` (симуляция недоступного `oxrdflib`, `# MUTATION S5`) прогон
  `& .venv\Scripts\python.exe -m pytest -o addopts="" -q -rs tests/test_shacl.py` дал
  `27 passed, 1 skipped` + `SKIPPED [1] tests\test_shacl.py:126: бэкенд oxigraph недоступен`.
  Skipped-тест — единственный, где `store` не memory; остальные 27 всегда на memory. Сам
  механизм skip легитимен (`open_store(backend="oxigraph")` строгий, `store.py:157-158`), но
  деградация не видна: `make test` остаётся зелёным. Воспроизвести сам не могу — правка
  `store.py` мне запрещена; факт снят в окно чужой мутации, `git diff agent/store.py`
  зафиксирован в выводе.
* **D-2 (критично). Тест независимости от бэкенда не сравнивает отчёты и слеп к регрессии
  ADR-0008.** `test_shacl.py:126-132` ассертит только `report.conforms is True` на фикстуре
  без `sec:status`, то есть без `sh:in`-данных. Зонд с отключённой нормализацией
  (`v._untag_strings = lambda g: None`, репозиторий не правился): на фикстуре теста оба бэкенда
  дают `conforms=True` и равные отчёты, а на данных с `sec:status` —
  `memory: viol=[] conforms=True` против `oxigraph: viol=['Недопустимый статус внедрения меры']
  conforms=False`, `отчёты равны: False`. Подтверждение тестом: M4 (снятая нормализация)
  роняет только `test_typed_string_status_is_accepted`, тест бэкендов зелёный. Проверка:
  `& .venv\Scripts\python.exe $env:TEMP\opencode\probe_shapes.py` (разделы 3-4).
  Чинить: параметризовать сравнение — `assert validate(memory_store) == validate(oxi_store)`,
  на фикстуре с `sec:status` (ровно тот литерал, из-за которого ADR-0008 и писался).
* **D-2. `test_report_is_deterministic` не может упасть на недетерминированном отчёте.**
  `test_shacl.py:255-258` сравнивает два вызова `validate` на одном и том же `store` в одном
  процессе: M11 (полностью снятая сортировка) его не убивает — пахнет только
  `test_violations_are_sorted_and_unique`. Два независимо собранных магазина с теми же данными
  тоже дают равные отчёты (зонд `probe_shapes.py`, раздел 5) — то есть тест не добавляет к
  покрытию ничего. Чинить: фикстуру собирать дважды (`store_of(...)` два раза), вставлять узлы
  в обратном алфавиту порядке и ассертить явную последовательность
  `[(item.focus_node, item.path, item.message) for item in report.violations]`.
* **D-5 (критично). Инвариант ADR-0005 п. 1 «онтология отдельным графом» не проверяется ничем**
  (M2, M3 выжили), а `ont_graph` в текущем коде инертен — ADR-0005 п. 5 («Отдельный `ont_graph`
  … он нужен `sh:class`») коду не подтверждается. Риск: «чистка» аргумента не будет поймана
  тестами, а при следующем изменении форм, где `sh:class`/`sh:targetClass` начнут зависеть от
  онтологии, false negative вернётся молча. Чинить: тест, который ловит потерю типов — уже
  есть (M1), но он про `_add_ontology_types`; добавить негативный кейс на сам контракт
  (`validate(store, shapes=..., ontology=tmp_path/"нет.ttl")` → `ValidateError`, и ассерт,
  что `ont_graph` участвует: например, форма с `sh:class` на класс, объявленный только в
  онтологии и не попадающий в данные).
* **D-5 + D-2. `ValidateError` проверяется без сообщения** (M16 выжила) — карточка требует
  «`ValidateError` с путём» (строка 546), тест (`test_shacl.py:333`) не содержит `match=`.
  Чинить: `pytest.raises(ValidateError, match=re.escape(str(missing)))`.
* **D-5 + D-1. «Пути по умолчанию — от корня репозитория» не проверено** (M17 выжила):
  ни одного `monkeypatch.chdir` в `tests/test_shacl.py`. Чинить: `monkeypatch.chdir(tmp_path)` +
  `validate(store)` → без исключения.
* **D-1. Две ветки отказа из карточки не покрыты**: отсутствие файла онтологии (параметр
  `ontology` в тестах не вызывается: `Select-String tests\*.py -Pattern "ontology="` пуст) и
  неразобранный Turtle (`_load`, `validate.py:126-129`; битого TTL в тестах нет — `tmp_path`
  используется ровно один раз, `test_shacl.py:332-334`). Чинить: два `pytest.raises(ValidateError)`
  на `ontology=tmp_path/"nope.ttl"` и на заведомо битый TTL (пишется в `tmp_path`).
* **D-1. `sh:Info` → Warning и `extra="forbid"` моделей не проверены** (`validate.py:30-34, 44, 55`);
  `sh:Info` в формах нет (grep по `ontology/shapes.ttl` — 0), так что нужна либо синтетическая
  форма в `tmp_path`, либо явная пометка «ветка на будущее».
* **D-1 + D-10. `sec:FindingShape` не прогонялась ни разу** (`ontology/shapes.ttl:61-74`), а
  § 6 (строка 951) назначает ей роль «каждое `Finding` имеет `justifiedBy`» и ссылается на
  несуществующий `tests/test_assess.py::test_justified`. Проверка:
  `Select-String -Path tests\test_assess.py -Pattern "def test_justified|justifiedBy"` — пусто;
  `Select-String -Path tests\*.py -Pattern "FindingShape|sec:Finding"` — пусто.
* **D-10 / расхождение документов (не дефект тестов).** (а) Карточка обещает 23 теста, их 28
  (`--collect-only -q`); излишек — регрессии ADR-0005/0008/0012 (дататипы, `domain`/`range`,
  детерминизм, `ValidateError`), которых в списке карточки просто нет. (б) Формулировки
  негативных кейсов устарели: карточка говорит «актив без зоны» → negative и «документ без зоны»
  (Violation + Warning), а контракт ADR-0008 п. 2 — «актив без зоны» = Warning,
  «Database с ПДн без зоны» = Violation + Warning; тесты следуют ADR. (в) `data/fixtures/graph/S9.broken.ttl`
  из § 5 (строка 910, шаг 8 = U-10) в репозитории нет: `Get-ChildItem data/fixtures/graph` →
  только `S9.expected.ttl`; ссылок на файл в коде и тестах нет
  (`grep S9.broken` → только `docs/13-build-plan.md` и `docs/prompts/test-audit.md`). Битый
  граф в `test_shacl.py` собирается инлайн (`two_zone_asset()`, `statement(recorded=None)`,
  `asset(zone=None)`), что само по себе нормально, — значит отсутствующий файл это только
  неисполненное обещание документа, а не дыра тестов.
* **Расхождение карточки с кодом (не дефект тестов)**: `inference: str = "rdfs"` в карточке
  (строка 523) против `inference: str | None = None` в коде (`validate.py:164`). Источник
  правды — ADR-0005 п. 5 + ADR-0012, то есть верен код; карточка требует правки.

### Ответ на отдельный вопрос: `sh:maxCount` (наблюдение, не дефект моих тестов)

Наблюдение ведущего и батча 9 подтверждается и формами, и прогоном.

* `ontology/shapes.ttl` содержит ровно **3** вхождения `sh:maxCount 1`: `sec:name` (строка 18),
  `sec:inZone` (31), `sec:instanceOf` (41). Проверка:
  `Select-String -Path ontology/shapes.ttl -Pattern "sh:maxCount|sh:path|sh:severity|sh:minCount"`.
* `sh:maxCount` **нет** у: `sec:status` (47-52, только `sh:minCount 1` + `sh:in`), `sec:protects`,
  `sec:justifiedBy`, `sec:severity` (у находок), `rdf:subject`, `rdf:predicate`, `rdf:object`,
  `sec:recordedAt`, `sec:assertedBy`, `sec:code`, `sec:partOf`.
* Прогон (`& .venv\Scripts\python.exe $env:TEMP\opencode\probe_maxcount.py`), все случаи —
  `conforms=True, violations=[], quarantined=[]`: два `sec:status "planned","failed"`;
  два `sec:protects` на два валидных актива; два `sec:recordedAt`; два `sec:code` у требования;
  два `rdf:predicate` у утверждения. Контроль наличия guard'а там, где `maxCount` есть:
  два `sec:instanceOf` → Violation «Внедрение меры должно ссылаться ровно на один тип меры»,
  два `sec:name` → Violation «Актив без имени или с несколькими именами».
* Теста, который фиксировал бы ожидание «двух значений `sec:status` быть не может», в `tests/`
  нет: единственный multi-value кейс — две зоны (`test_asset_in_two_zones_is_violation`);
  `Select-String -Path tests\*.py -Pattern "ontology=|maxCount"` пуст.
* Вывод: ловить «два `sec:status`» сегодня нечем ни формами, ни тестами. Это правка
  `ontology/shapes.ttl` (контракт между агентами — по `AGENTS.md` только через ADR и bump
  версии) плюс тест в `tests/test_shacl.py` на `sh:maxCount 1` у `sec:status` и, по решению
  ведущего, у `rdf:subject`/`rdf:predicate`/`rdf:object`/`sec:recordedAt`/`sec:assertedBy`/`sec:code`.
  В мой круг правка не входит (формы мне редактировать запрещено).

### Ответ на вопрос про покрытие бэкендов

* Оба бэкенда **реально прогоняются**: `open_store(backend="oxigraph")._store_name == "Oxigraph"`
  (зонд `probe_backend.py`), `open_store` для `oxigraph` строгий и бросает `StoreError`
  (`store.py:157-158, 170-172`), поэтому skip срабатывает только при настоящей недоступности;
  в чистом прогоне `-rs` пуст → 0 пропусков, D-8 в штатном окружении не подтверждён.
* Снимки действительно разные, и нормализация нужна: `serialize()` у oxigraph пишет
  `"implemented"^^xsd:string`, у memory — простой литерал (зонд `probe_backend.py`);
  без `_untag_strings` отчёты расходятся (выше, D-2), с ней — равны.
* Но покрытие неравномерное: 26 из 28 инстансов всегда на memory, не-memory ветка — одна,
  и она ассертит только `conforms is True`; при недоступном `pyoxigraph` файл остаётся зелёным
  через 1 skip (D-8). То есть обещание карточки «одинаковый отчёт на обоих бэкендах»
  фактически не ассертится нигде.

### Чинить (по риску)

1. **D-8** — не давать единственному не-memory тесту «зеленеть» пропуском: либо считать
   оксиграф обязательным зависимостью прогона, либо дублировать сравнение отчётов на memory +
   `pytest.fail`, если strict-бэкенд недоступен. Проверка: временно вывести `oxrdflib` из
   окружения → `& .venv\Scripts\python.exe -m pytest -o addopts="" -q -rs tests/test_shacl.py`
   должен дать красный, а не `27 passed, 1 skipped`.
2. **D-2 (бэкенды)** — `test_validation_does_not_depend_on_backend`: фикстура с `sec:status`
   (ADR-0008) + `assert validate(store_a) == validate(store_b)`. Проверка: M4 обязана убивать
   и этот тест (сейчас падает только `test_typed_string_status_is_accepted`).
3. **D-5 (онтология)** — тест на контракт `ont_graph` + негативный `ontology=<нет файла>` →
   `ValidateError`. Проверка: M2 и M3 должны покраснеть (сейчас 28 passed).
4. **D-2 (детерминизм)** — два независимо собранных магазина + явная ожидаемая последовательность
   `(focus_node, path, message)`. Проверка: M11 обязана убивать и `test_report_is_deterministic`.
5. **D-5/D-2 (`ValidateError`)** — `match=` с путём, тесты на отсутствующую онтологию и битый
   Turtle. Проверка: M16 краснеет; две новые ветки покрыты.
6. **D-5 (cwd)** — `monkeypatch.chdir(tmp_path)` + `validate(store)`. Проверка: M17 краснеет.
7. **Формы (вне моего круга, отдельная задача + ADR)** — `sh:maxCount 1` на `sec:status` и
   другие однозначные свойства + тест «два значения → Violation». Проверка:
   `& .venv\Scripts\python.exe $env:TEMP\opencode\probe_maxcount.py` должен показать Violation.
8. **Документы (косметика)** — карточка U-10: `inference` (→ `None`), 23 → 28 теста,
   переформулировать «актив без зоны»/«документ без зоны» под ADR-0008; § 5: убрать или
   создать `data/fixtures/graph/S9.broken.ttl`; § 6: убрать ссылку на несуществующий
   `tests/test_assess.py::test_justified`. Проверка: `grep` по `docs/13-build-plan.md`
   и `Get-ChildItem data/fixtures/graph`.

### Не проверено

* Полный набор (566) не запускался: в репозитории параллельно работают батчи 6 и 8;
  мои прогоны — только `tests/test_shacl.py` (28 тестов).
* Интеграция с потребителем: `agent/build.py:30` (`from agent.validate import ...`) —
  порог карантина, запись отчёта рядом с графом (ADR-0004 п. 3) — это U-14, батч 11.
* `Violation.model_config.extra="forbid"` / `Severity = Literal[...]` — мутаций не делал.
* Ветка `sh:Info` и явный `inference="rdfs"`/`inference=None` аргументом в `validate` —
  не гонялось (тестов нет, M13 меняла только значение по умолчанию).
* Чувствительность `test_golden_s9_conforms` к содержанию золотого графа: менять
  `data/fixtures/graph/S9.expected.ttl` мне запрещено, мутацию не делал.
* Возвращаемый бэкенд `apply_quarantine` жёстко `memory` (`validate.py:214`) — соответствие
  карточке («новое хранилище (память)») принято по коду, тестом не проверялось.
* Детерминизм отчёта между **разными процессами** отдельно от сортировки: не проверялось
  (в рамках одного процесса сортировка подтверждена M11).
