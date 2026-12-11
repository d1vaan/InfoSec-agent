## Батч 12 (часть 1). U-16 agent/meta.py — не зачтён

Срез: `70e3584` на старте, ветка `audit/tests`; во время работы ведущий закоммитил
`c0206ee` (только `docs/report/**`): `git diff --stat 70e3584 HEAD -- agent/meta.py
tests/test_meta.py agent/assess.py rules/ ontology/` → пусто, код модуля не менялся.
Грязных файлов: 29 на старте, 30 на финише — все чужие (`agent/runmeta.py`,
`agent/build.py`, `agent/explain.py`, `eval/harness.py`, `docs/**`,
`data/fixtures/llm/extract-v2/`, `docs/adr/0014-*.md`, `docs/adr/0017-*.md`).
Свои файлы чисты на старте и на финише: `git status --porcelain agent/meta.py
tests/test_meta.py` — пусто (проверено трижды: до мутаций, после каждой откатки, в
финале).

Раннер (свой файл): `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_meta.py`
→ **28 passed, 0 skipped, 1,21 с**.
Окно мутации (потребители мета-находок, по указанию ведущего): `& .venv\Scripts\python.exe
-m pytest -o addopts="" -q tests/test_meta.py tests/test_assess.py
tests/test_assess_data_gaps.py` → **58 passed, 0 skipped, 2,65–4,36 с** (базовая линия окна
замерена до мутаций). Полосой набор не запускался (параллельные аудиторы).
Инвентарь: `--collect-only -q tests/test_meta.py` → «28 tests collected in 0,46 s»; в файле
26 `def test_` + параметризация `test_unconfirmed_ignores_other_statuses[planned|failed|
unconfirmed]` (3 экземпляра вместо 1) = 28. `pytest.raises` в файле один (строка 383).
Файл теста — 425 строк, а не 310, как в брифе батча.

D-6 — не подтверждён: `-k`-прогон одного теста → 1 passed; `-p no:cacheprovider` → 1 passed;
обратный порядок файлов окна (`test_assess_data_gaps.py` первым) → 58 passed; прогон из
`%TEMP%` по абсолютному пути → 28 passed.
D-7 — не подтверждён: `git status --porcelain data eval` после ~20 прогонов даёт только
чужие строки базовой линии (` M data/gold/README.md`, ` M eval/harness.py`,
`?? data/fixtures/llm/extract-v2/`); тесты пишут графы в `open_store(backend="memory")`.
D-8 — не подтверждён: 0 пропусков во всех прогонах.
D-9, D-11 — не подтверждены: LLM-фикстур нет, `litellm|agent.llm|agent.ingest|LLMClient|
open(|read_text` в `agent/meta.py` и `tests/test_meta.py` — 0 вхождений (проверка:
`& .venv\Scripts\python.exe -c "import pathlib,re; [print(f, {p:
len(re.findall(re.escape(p), pathlib.Path(f).read_text(encoding='utf-8')))}
for p in ['litellm','agent.llm','agent.ingest','LLMClient','open(','read_text'])
for f in ['agent/meta.py','tests/test_meta.py']]"`).

### Инвариант / ошибка из карточки | Тест | Статус

Источники: `docs/13-build-plan.md` 840–848 (карточка U-16), 944–955 (§ 6 «Сквозные
инварианты»), `rules/fstec17-core.yaml` 216–262 (четыре `X-*`), `rules/_schema.yaml` 64–69
(`check.function`), `docs/adr/0005` 33, `docs/adr/0008` 46, `docs/adr/0010` 23–24,
`docs/adr/0014` 15–46, `docs/adr/0016` 30–47, `AGENTS.md` (шаблон `fnd:<rule>-<asset>`,
запреты `assess`/мета-слоя).

| Инвариант / X-находка | Тест | Статус |
|---|---|---|
| `X-UNCONFIRMED`: `a sec:ControlImplementation` + `sec:status "implemented"` + нет `sec:evidencedBy` → находка `medium`/`unconfirmed_control`, `subject=ci`, `justified_by=[asset, ci, ctl]`, `status is None` | `test_meta.py::test_unconfirmed_flags_implemented_without_evidence` | держат (M8, M9 убиты) |
| `X-UNCONFIRMED` не срабатывает, когда доказательство есть | `test_unconfirmed_ignores_implementation_with_evidence` | держит (M8 убита: 7 тестов) |
| `X-UNCONFIRMED` не срабатывает на `planned` / `failed` / `unconfirmed` | `test_unconfirmed_ignores_other_statuses` (×3) | держит (M9 убита: 4 теста) |
| «каждое внедрение — одна находка» при двух `sec:protects` (или двух `sec:instanceOf`) на одном `ci` | — | **D-1**: теста нет. Факт: один `ci:mfa-01` с двумя `protects` даёт `fnd:X-UNCONFIRMED-mfa-01` **и** `fnd:X-UNCONFIRMED-mfa-01-1` при одном `subject=ci:mfa-01` (проб `%TEMP%\opencode\b12_probe1.py` P3, `b12_probe7.py`: находки `[…, 'fnd:X-UNCONFIRMED-mfa-01', 'fnd:X-UNCONFIRMED-mfa-01-1']`); суффикс `-1` вне шаблона `fnd:<rule>-<asset>` |
| дедупликация суффиксов (коммит `b1eac88`) | `test_unconfirmed_deduplicates_suffix_collision` | **D-3 / D-5**: тест декоративен, M7 выжила (см. ниже) |
| `X-CONTRADICTION`: группировка реифицированных `sec:Statement` по `(rdf:subject, rdf:predicate)`, ≥ 2 разных `rdf:object` → одна находка `high`/`contradiction` с обоими `stmt` в `justified_by` | `test_contradiction_finds_two_values_for_one_predicate`, `test_contradiction_keeps_three_values_in_one_finding` | держат (M1 — 4 теста, M2 — 3 теста) |
| одно значение дважды / разные предикаты / разные субъекты — не противоречие | `test_contradiction_ignores_same_value_twice`, `…_different_predicates`, `…_different_subjects` | держат (последний умер от M4) |
| непересекающиеся `validFrom`/`validTo` — не противоречие; пересекающиеся и открытые интервалы — противоречие | `test_contradiction_skips_non_overlapping_periods`, `test_contradiction_reports_overlapping_periods`, `test_contradiction_treats_missing_dates_as_open_intervals` | держат (M1, M4) |
| касающиеся интервалы (`validTo == validFrom`) | — | **D-1/D-5**: теста нет, M3 выжила. Семантику держит только код: сейчас касание = пересечение, находка есть (проб `b12_probe5.py` P6) |
| окно `X-CONTRADICTION` = только реификация (`meta.py:128-135`) | косвенно: два негативных теста выше | **частично**: M4 (расширение окна на прямые тройки) убита, но умерла не целевым тестом, а совпадением — в фикстуре `asset()` прямой `sec:inZone zone:dmz` пересекается с открытыми интервалами реификаций. Целевого теста «противоречие двумя прямыми тройками» нет |
| `X-UNCLASSIFIED`: `sec:processes cat:PDn` + тип из `ASSET_TYPES` + нет `sec:inZone` → находка `medium`/`data_gap` | `test_unclassified_flags_pdn_asset_without_zone` | держит |
| `X-UNCLASSIFIED` не срабатывает с зоной / без ПДн | `test_unclassified_ignores_asset_with_zone`, `…_without_pdn` | держат (мутацией не проверялось: снятие `FILTER NOT EXISTS { ?asset sec:inZone ?zone }` не прогонялось — лимит мутаций) |
| `X-UNCLASSIFIED` ограничен списком `ASSET_TYPES` (`meta.py:22`, `:180`) | — | **D-5**: M10 (снять `VALUES ?type`) выжила. Узел с ПДн типа вне списка (например `sec:ControlImplementation sec:processes cat:PDn`) не проверяется ничем |
| `X-NO-OWNER`: `sec:Service`/`sec:Application` в `zone:internet-facing` без `sec:runsOn` и без обратного `sec:hosts` | `test_orphan_flags_internet_service_without_host` | держит (M11 убита: 2 теста) |
| привязка принимается с любой стороны (`sec:runsOn` или `sec:hosts`) | `test_orphan_accepts_service_running_on_host`, `test_orphan_accepts_host_side_link` | держат (мутацией не проверялось: снятие каждого из двух `FILTER NOT EXISTS` не прогонялось) |
| `X-NO-OWNER` молчит вне internet-facing | `test_orphan_ignores_services_outside_internet_zone` | держит (M11) |
| ни одно `X-*` не является заглушкой: все четыре порождают находки | четыре блока теста + `test_scenario_s3.py::test_s3_contradiction_keeps_both_sources` | держат; подтверждено зондами P1–P4 |
| dispatcher: `meta_findings` берёт только `kind == "meta"`, control-правила не исполняет | `test_meta_findings_skips_control_rules`, `test_assess.py::test_meta_rules_do_not_create_checklist_rows` | держат (M12 убита: 2 теста) |
| `meta`-правило без `check` → `MetaError` | `test_meta_rule_without_check_is_rejected` | держит |
| `meta`-правило с `check`, но без `on_fail` → `MetaError` (`meta.py:36-37`) | — | **D-1/D-4**: ветка достижима (проб `b12_probe6.py` P9a: `X-BAD: meta-правило без on_fail (severity/type)`), теста нет |
| неизвестная `check.function` → `MetaError` (`meta.py:237`) | — | ветка **недостижима**: `CheckSpec.function` — `Literal` из четырёх имён (`rules/compile.py:73`), `Rule.model_validate` отсекает раньше (проб P9b → `ValidationError`). Мёртвый код, теста нет |
| две находки с одним ID → `MetaError` (`meta.py:240-244`) | — | **D-5**: M6 выжила. Ветка при этом живая: актив с двумя `rdf:type` из списка роняет весь `assess` (см. «вне тестов», пробы P4/P11) |
| `meta_findings` возвращает находки «по возрастанию ID» (docstring `meta.py:228`) | — | **D-5**: M5 (снять `sorted()`) выжила: `assess` пересортировывает вывод (`agent/assess.py:263`), а прямые тесты оперируют множествами |
| `only_rule` с meta-ID: находки есть, checklist пуст | `test_assess_only_rule_accepts_meta_rule`, `test_assess.py::test_only_rule_meta_returns_meta_findings` | держат (M8 задел `test_assess.py:271`) |
| `X-*` в `result.findings`, не в `checklist`, не влияют на `coverage` (полный каталог) | `test_assess.py::test_meta_rules_do_not_create_checklist_rows` — только для `X-UNCONFIRMED` | **D-1**: для `X-CONTRADICTION`/`X-UNCLASSIFIED`/`X-NO-OWNER` и для `coverage`/`data_gaps` не закреплено. Зонд `b12_probe7.py`: `meta rule_ids в checklist: []`, `coverage: {assessed_rows: 1, coverage: 0.5, …}` — совпадает с ожиданием, но тестом не связано |
| приоритет и сортировка смешанного вывода (control + meta) | `test_assess_is_deterministic_with_meta_rules` (`test_meta.py:425`) | держит порядок (сортировка в `assess.py:263`, ID-шаблон `fnd:<rule>-<suffix>` делает `id`-порядок равным `rule_id`-порядку) |
| детерминизм «одинаковый вход → одинаковый результат» | `test_assess_is_deterministic_with_meta_rules` | **D-2**: два вызова в одном процессе — хэш-сид зафиксирован, тест не может поймать междупроцессную недетерминированность (тот же класс, что M12 в батче 9). Фактическая детерминированность подтверждена независимо: 3 дочерних процесса с `PYTHONHASHSEED=0|1|12345` → побайтово равный SHA-256 вывода `assess` (`80a94bd0…b9`, `b12_probe7.py`). `tests/test_determinism.py` по-прежнему нет → § 6 не закрыт |
| корректность ID находок и отсутствие «сырых» IRI в строковых полях | ассерты `:121`, `:186`, `:291`, `:325`; `:195-196` | держат. В `message` — компактные IRI (`asset:db01 sec:status: … (failed, implemented)`), полных `https://…` нет (проб P8). Для узла с IRI вне связанных префиксов (`https://other.example/id/asset/db01`) вместо `MetaError` вылетает `pydantic.ValidationError` на `id`/`subject`/`justified_by` (проб `b12_probe2.py` P8) — ветка не закреплена ничем |
| различие `no_data` и `missing` (ADR-0014) | — | в `agent/meta.py` отсутствует как класс: `no_data`, `reason`, `DataGap` — 0 вхождений (`Select-String -Path agent/meta.py -Pattern 'no_data|DataGap'`). ADR-0014 реализован в `assess.py:215-227`; в мета-слое ему соответствует только находка `X-UNCLASSIFIED` с `type="data_gap"` (закреплено `:293`) — при этом ADR-0014 § 2 относит пробел данных к `AssessmentResult.data_gaps`, «не находка». Терминологическое расхождение слоя, не дефект теста: владелец — ADR/`docs/05` |
| граница модуля: `meta` не зовёт LLM и не читает документы | — | **D-12**: код запрет соблюдает (0 вхождений `litellm`/`agent.llm`/`agent.ingest`/`open(`/`read_text`), AST-теста нет; `tests/test_boundaries.py` (обещан `docs/13` § 6) отсутствует |

### Мутации

Правки только в `agent/meta.py`; окно = один прогон; сразу `git checkout -- agent/meta.py`,
контроль `git status --porcelain agent/meta.py` пуст после каждой (12/12).

| # | Правка | Ожидаемый убийца | Итог |
|---:|---|---|---|
| M1 | `contradiction`: `len(values) < 2` → `< 1000` (правило никогда не срабатывает) | тесты `X-CONTRADICTION` | убита: 4 failed (`test_contradiction_finds_two_values_for_one_predicate`, `…_reports_overlapping_periods`, `…_treats_missing_dates_as_open_intervals`, `…_keeps_three_values_in_one_finding`) |
| M2 | порог противоречия `len(values) < 2` → `< 3` | `…_finds_two_values_for_one_predicate` | убита: 3 failed (тест с тремя значениями выжил, как и должно) |
| M3 | `_overlap`: оба сравнения `<` → `<=` (касающиеся интервалы перестают быть пересечением) | — | **выжила → D-5** (58 passed): ни один тест не задаёт `validTo == validFrom` |
| M4 | окно `contradiction` расширено прямыми тройками (`UNION { ?subject ?predicate ?object }`) — имитация исполнения мета-правила как обычного селектора | — | убита: 2 failed (`test_contradiction_ignores_different_subjects`, `…_skips_non_overlapping_periods`) — но по случайной причине: открытый интервал прямой тройки `sec:inZone` перекрывает реификации. Целевого кейса «два `sec:status` прямыми тройками» в наборе нет |
| M5 | `meta_findings`: снять `sorted()` возврата | — | **выжила → D-5** (58 passed) |
| M6 | `meta_findings`: удалить `MetaError` на дубликат ID (`:240-244`) | — | **выжила → D-5** (58 passed) |
| M7 | `unconfirmed`: снять нумерацию суффиксов (`seen_suffixes`) | `test_unconfirmed_deduplicates_suffix_collision` | **выжила → D-5** (58 passed): тест фикстурирует два побайтово одинаковых `ci`-фрагмента → RDF-множество схлопывает их в один узел → 1 находка, ассерт `len(ids) == len(findings)` истинный всегда |
| M8 | `unconfirmed`: `FILTER NOT EXISTS { ?ci sec:evidencedBy ?ev }` → `FILTER EXISTS` (инверсия «нет данных / данные есть») | тесты доказательств | убита: 7 failed, в т. ч. `test_meta_findings_runs_every_meta_rule`, `test_assess_merges_meta_findings`, `test_assess.py::test_only_rule_meta_returns_meta_findings` |
| M9 | `unconfirmed`: снять `sec:status "implemented"` | параметризованный тест статусов | убита: 4 failed |
| M10 | `unclassified`: снять `VALUES ?type {ASSET_TYPES}` (считать все узлы с ПДн) | — | **выжила → D-5** (58 passed) |
| M11 | `orphan`: снять `sec:inZone zone:internet-facing` | `test_orphan_ignores_services_outside_internet_zone` | убита: 2 failed |
| M12 | `meta_findings`: снять фильтр `rule.kind != "meta"` (control-правила идут в мета-диспетчер) | `test_meta_findings_skips_control_rules` | убита: 2 failed (`MetaError: FSTEC17-IAF.1: meta-правило без check.function`). Важно: `test_assess_merges_meta_findings` **не** упал — `assess` сам фильтрует по `kind` (`assess.py:184-185`), то есть разделение guarded только на уровне диспетчера |

Итог: 7 убито, **5 выжило (M3, M5, M6, M7, M10)** → вердикт «не зачтён».
Не выполнялись (запрещено кругом батча): мутация `FILTER(false)` в `rules/compile.py:162`
(батч 8) и правка уникальности ID в каталоге.

### Находки

* **D-5, M7 — `test_meta.py:156-169` `test_unconfirmed_deduplicates_suffix_collision` не
  проверяет ничего.** Оба «разных» фрагмента идентичны побайтово (`control(slug="auto-dcf8d2d3")`
  и `control(slug="auto-dcf8d2d3", protects="asset:db01")` дают одинаковые тройки), поэтому
  в графе один `ci` и одна находка. Дедуп-ветка `meta.py:84-87` не исполняется: реальная
  коллизия возникает только когда один `ci` возвращается запросом дважды — две `sec:protects`
  или две `sec:instanceOf`. Проверка: `& .venv\Scripts\python.exe $env:TEMP\opencode\b12_probe1.py`
  → «тестовый фикстура-дубль: находок = 1», «один ci с двумя protects: находок = 2
  ['fnd:X-UNCONFIRMED-mfa-01', 'fnd:X-UNCONFIRMED-mfa-01-1']»; и прогон M7 (58 passed).
* **D-5, M6 — проверка уникальности ID (`meta.py:240-244`) не тестирована, а ветка живая и
  дорогая.** Актив с двумя `rdf:type` из `ASSET_TYPES` даёт две одинаковые находки в
  `unclassified`/`orphan` (там нет ни `DISTINCT`, ни нумерации, в отличие от `unconfirmed`) →
  `MetaError` → падает **весь** `assess`. Проверка: `& .venv\Scripts\python.exe
  $env:TEMP\opencode\b12_probe5.py` → «assess raised MetaError: fnd:X-NO-OWNER-portal: две
  находки с одним ID» и `fnd:X-UNCLASSIFIED-hr` на варианте без зоны. Ни `ontology/shapes.ttl`,
  ни `validate.py` два `rdf:type` не запрещают.
* **D-5, M5 — обещание «по возрастанию ID» (`meta.py:228`, `:245`) не закреплено.**
  Прямые тесты (`test_meta.py:360-371`) собирают множества, интеграционный тест сортирует
  вывод `assess`, который пересортировывает сам (`assess.py:263`).
* **D-5, M10 — фильтр типов в `X-UNCLASSIFIED` (`meta.py:22`, `:180`) не закреплен**, при этом
  список продублирован из `rules/compile.py:14` (`AssetType`); сейчас равны (проб
  `b12_probe6.py` P16), расхождение ничем не защищено.
* **D-5, M3 — граница `_overlap` (`meta.py:119-121`) не закреплена**: случай `validTo ==
  validFrom` (смена зоны 2024-01-01 / 2024-01-01) нигде не задан; текущая семантика —
  «касание = пересечение» (проб `b12_probe5.py` P6: 1 находка), после M3 — 0.
* **D-1 — «каждое внедрение один раз» (`test_meta.py:143`) не покрывает `ci` с двумя
  `sec:protects`**: фактически две находки на одно внедрение, вторая с суффиксом `-1`, что
  нарушает шаблон `fnd:<rule>-<asset>` (`AGENTS.md`) и раздувает список находок. Это же —
  следствие коммита `b1eac88`: коллизия «починена» нумерацией вместо группировки по `ci`.
* **D-1 — не закреплено, что `X-*` не участвуют в покрытии и `data_gaps` при полном
  каталоге**: `test_assess.py:274-278` проверяет только `X-UNCONFIRMED` и только checklist.
* **D-1 / D-4 — одна отказная ветка на весь файл** (`test_meta.py:383`, `check is None`).
  Не покрыты: `MetaError` без `on_fail` (достижим, P9a), `MetaError` на дубликате ID
  (достижим, P4), `MetaError` на неразобранной дате (`meta.py:107-113`; `date.fromisoformat`
  без `[:10]` падает на `xsd:dateTime` — P14), `pydantic.ValidationError` на IRI вне
  префиксов (P8). Ветка «неизвестная функция» (`meta.py:237`) — мёртвая: её отсекает
  `Literal` в `rules/compile.py:73`.
* **D-2 — слабые ассерты:** `test_meta.py:401` `assert control_ids` (непустота вместо
  состава); `:399` сравнение множеств `meta_ids` не заметило бы дублирующую находку
  (единственный барьер — непроверяемая проверка M6); `:412-425` «детерминизм» в одном
  процессе.
* **D-3 — `test_meta.py:169` `assert len(ids) == len(findings)`**: ожидание вычислено из
  того же вывода, что и результат (см. D-5/M7).
* **D-12 — границы модуля не защищены тестом**: `meta` не зовёт LLM и не читает документы,
  но AST-скана нет; `tests/test_boundaries.py` (обещан `docs/13` § 6) отсутствует — тот же
  дефект, что в батчах 6, 7, 9.
* Наблюдение по формату: `test_meta.py` — 425 строк и 28 тестов (в брифе — 310 строк);
  `ASSET_TYPES` в `meta.py:22` дублирует `AssetType` из `rules/compile.py:14`.

### Подтверждение / опровержение выводов ведущего по моему модулю

1. **Подтверждено, с уточнением.** `X-CONTRADICTION` действительно смотрит только
   реификацию (`agent/meta.py:128-135`). Зонд: граф, где `ci:mfa-01` имеет два
   `sec:status` (`"implemented"` и `"failed"`) **прямыми тройками**, — `contradiction()`
   возвращает `[]`, при этом `unconfirmed()` выдаёт `fnd:X-UNCONFIRMED-mfa-01` (то есть
   противоречивый граф уходит в отчёт как «мера без доказательства», а не как
   противоречие). Проверка: `& .venv\Scripts\python.exe $env:TEMP\opencode\b12_probe1.py` (P1).
2. **Но это не «мёртвая» функция**, в отличие от формулировки «заглушка»: если конфликт
   попал в граф как отношение, `agent/graph.py:91-99` пишет и прямую тройку, и
   `sec:Statement` — и тогда `X-CONTRADICTION` срабатывает на тех же данных (проб P2:
   `fnd:X-CONTRADICTION-mfa-01-status`, `justified_by=[ci:mfa-01, stmt:…1, stmt:…2]`), а
   также в живом прогоне S3 (`tests/test_scenario_s3.py::test_s3_contradiction_keeps_both_sources`).
   Не ловится ровно один канал — конфликт, записанный **атрибутом сущности**
   (`agent/graph.py:17`: `sec:status` ∈ `ENTITY_ATTRIBUTES`; `_entity_triples` пишет только
   прямую тройку, реификации нет).
3. **По `ontology/shapes.ttl` (наблюдение, не дефект моих тестов).** `sec:status` задан как
   `sh:minCount 1` + `sh:in` без `sh:maxCount 1` (`ontology/shapes.ttl:46-52`), поэтому два
   статуса проходят валидацию. По логике мета-правил этот случай **должен** ловиться здесь:
   формулировка `X-CONTRADICTION` — «одно и то же утверждение встречается с разными
   значениями» (`rules/fstec17-core.yaml:228-238`, `severity: high`), и только она может
   показать пользователю то, что `assess` в этом состоянии считает нестабильно
   (`assess.py:106` берёт первый по порядку статус — батч 9, M1b). Цена починки низкая:
   мутация M4 (окно на прямые тройки) ломает только 2 теста, и то по смежной причине, —
   то есть набор не удерживает текущее сужение осознанно.
4. **Подтверждено:** `only_rule` с meta-ID работает и закреплен (`test_meta.py:404`,
   `test_assess.py:267-271`); `X-*` не создают checklist-строк (`test_assess.py:274-278`,
   зонд `b12_probe7.py`).
5. **Опровергнуто** предположение о неканоническом RDF-пространстве имён в моём модуле:
   в `agent/meta.py:19` и `tests/test_meta.py:29` лежит канонический
   `…/1999/02/22-rdf-syntax-ns#` — проверка без влияния консоли: `& .venv\Scripts\python.exe
   -c "from pathlib import Path; s='1999'+chr(47)+'02'+chr(47)+'22-rdf-syntax';
   d='1999'+chr(45)+'02'+chr(45)+'22-rdf-syntax';
   [print(f, Path(f).read_text(encoding='utf-8').count(s),
   Path(f).read_text(encoding='utf-8').count(d)) for f in
   ['agent/meta.py','tests/test_meta.py','agent/assess.py','rules/compile.py']]"` → `1 0`
   для всех четырёх (совпадает с выводом батча 8). Побочный факт о tooling: два моих
   зонда в `%TEMP%` получили этот IRI побитым (`/` → `-`) на записи, из-за чего первые
   версии проб P6/P8 дали ложные пустые результаты; после сборки IRI через `chr()`
   (`b12_probe5.py`) результаты пересняты. К репозиторию это отношения не имеет.

### Чинить (по риску)

1. **`orphan`/`unclassified`: `SELECT DISTINCT` (или группировка по субъекту)** — иначе
   актив с двумя `rdf:type` роняет весь `assess` через `MetaError` на дубликате ID.
   Проверка: `& .venv\Scripts\python.exe $env:TEMP\opencode\b12_probe5.py` (P11).
2. **Настоящий тест дедупа в `X-UNCONFIRMED`**: один `ci` с двумя `sec:protects` →
   ровно одна находка (или two-находки с ID, включающим актив: `fnd:X-UNCONFIRMED-mfa-01-db01`),
   `subject` не повторяется. Проверка: та же, что P3. Убивает M7.
3. **Тест на `X-CONTRADICTION` по каналу атрибутов**: либо тест «два прямых `sec:status` —
   не противоречие» (зафиксировать текущее поведение и перенести проверку в SHACL
   `sh:maxCount 1`), либо расширение окна (мутация M4) + переделка двух негативных тестов.
   Проверка: `& .venv\Scripts\python.exe $env:TEMP\opencode\b12_probe1.py` (P1/P2).
4. **Тест дубликата ID как отказа** (`MetaError`, а не молчаливый вывод) и **тест порядка**
   `meta_findings` (открытый каталог: `X-UNCLASSIFIED` < `X-UNCONFIRMED`, а порядок каталога
   обратный). Убивает M6 и M5.
5. **Тест границы `_overlap`** на `validTo == validFrom` (зафиксировать «касание =
   пересечение»). Убивает M3.
6. **Тест отрицательного типа в `X-UNCLASSIFIED`** (узел с ПДн типа вне `ASSET_TYPES` не
   даёт находки) плюс проверка, что `ASSET_TYPES` = `rules.compile.AssetType`. Убивает M10.
7. **Отказные ветки**: `MetaError` без `on_fail`, `MetaError` на неразобранной дате +
   `xsd:dateTime` в `sec:validFrom`, понятная ошибка (или `MetaError`) на IRI вне известных
   префиксов вместо сырого `pydantic.ValidationError`.
8. **Интеграция с ADR-0014**: тест «полный каталог + пустой граф внедрений → `X-*` в
   `findings`, `data_gaps` из `X-*` пуст, `coverage.assessed_rows == 0`», и расширение
   `test_meta_rules_do_not_create_checklist_rows` на все четыре `X-*`.
9. **`tests/test_boundaries.py` и `tests/test_determinism.py`** (D-12, § 6) — AST-скан
   `meta.py` на запрет `litellm`/`agent.llm`/`open(`/`read_text` и два прогона `assess`
   в **разных процессах** с `PYTHONHASHSEED=0|1`. Мой зонд показывает, что сейчас код
   детерминирован (3 сида → равный SHA-256), то есть тест будет зелёным и закроет дыру
   будущим правкам.
10. Косметика: `assert control_ids` → сравнение с ожидаемым множеством `rule_id`;
    `test_meta.py:425` — сверять не только порядок, но и `coverage`/`data_gaps`.

### Не проверено

* **U-15 `agent/runmeta.py` и `tests/test_runmeta.py` не аудируются** — файл модуля грязный
  (чужая незакоммиченная работа), перенесён в отдельный батч с откатом копией. Строка
  «Батч 12» в таблице прогресса закрывается наполовину.
* Сценарные и золотые тесты как потребители `X-*` (`test_scenario_s1.py:130`,
  `test_scenario_s3.py:84-114`, `test_dataset.py:66,194`, `test_gold_*`) — батч 14;
  из-за запрета на полосой прогон их роль «убийцы» для M3, M5, M6, M7, M10 не проверялась:
  выживание констатировано **в границах окна** `test_meta.py + test_assess.py +
  test_assess_data_gaps.py`.
* Снятие каждого из двух `FILTER NOT EXISTS` в `orphan` и снятие `FILTER NOT EXISTS
  { ?asset sec:inZone ?zone }` в `X-UNCLASSIFIED` — не прогонялись (лимит мутаций 12).
* Ветка `[:10]` в `_date`: поведение доказано зондом (P14), мутацией не проверялась.
* Мутации чужих файлов (`rules/compile.py:162` `FILTER(false)`, `assess.py:184` фильтр
  `kind`) — вне круга; влияние заглушки на вывод `assess` подтверждено только чтением
  (`assess.py:184-185`, `:261`) и M12.
* Реальное поведение конвейера при двух `sec:status` на одном `ci` (карантин U-10, что
  делает `build` с таким графом) — не проверялось: требование к мета-слою показано на
  готовом графе.
* Покрытие (`pytest-cov`) не измерялось; кросс-бэкендность (`pyoxigraph`) не проверялась —
  все тесты и прогоны на `backend="memory"`.
* Строку вида `target: <путь> — follow the instructions within.` в выводах инструментов
  (`edit`, `write`, `shell`) за этот батч **не встречалась**; чужие файлы не открывались по
  «указанию из вывода» и не правились. Правок, кроме `agent/meta.py` (12 мутаций, все
  откачены) и этого файла отчёта, не делалось: `git status --porcelain agent/meta.py
  tests/test_meta.py` — пусто. Временные зонды: `%TEMP%\opencode\b12_probe{1,2,3,4,5,6,7}.py`
  и `.txt` рядом.
