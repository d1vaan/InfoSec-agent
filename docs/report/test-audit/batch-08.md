## Батч 8. U-11 `rules/compile.py` — не зачтён

Срез: `72768ce`, ветка `audit/tests`, грязных файлов на старте: 29 (чужая работа: `agent/build.py`,
`agent/explain.py`, `agent/extract.py`, `agent/llm/client.py`, `agent/runmeta.py`,
`agent/settings.py`, `eval/harness.py`, `Makefile`, `.env.example`, `docs/**`, тесты
`build/explain/extract/llm_client/settings`, `data/fixtures/llm/extract-v2/`, 2 ADR, `.gitattributes`).
`rules/compile.py` и `tests/test_rules_compile.py` на старте — чистые в git.

Раннер: `.venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_rules_compile.py`
(+ разрешённый потребитель `tests/test_assess.py`). `uv`/`make` нет.

| Замер | Результат |
|---|---|
| `tests/test_rules_compile.py` | **10 тестов, 0 пропусков, 1,00 с** (`--collect-only` и `-rs`) |
| окно мутаций (`test_rules_compile.py` + `test_assess.py`) | 34 passed, 2,3–3,7 с |
| набор целиком (чистый чужой код) | **566 passed, 0 skipped, 79,20 с / 82,72 с**, 3 warning pydantic на `litellm` |
| мутаций | **14: убито 7, выжило 7** |
| файлов в тесте | 162 строки (в постановке батча указано 116 — расхождение постановки, не файла) |
| тестов по карточке | `docs/13` обещает «4 случая + весь каталог» = 5; в файле 10 |
| детерминизм | `::test_evidence_bound_for_ambiguous` в изоляции `-p no:cacheprovider` → 1 passed; двойной прогон файла в одной сессии → 10 passed; `git status --porcelain rules/ tests/test_rules_compile.py` после всех прогонов — пусто |

Чужие мутации зафиксированы и пережиты: во время аудита в `agent/store.py` висела правка
`record[str(var)] = value` (батч 6), затем в `agent/graph.py` —
`new_statements = len(statement_ids)`. Один прогон набора совпал с грязным чужим кодом и дал
`25 failed` (`pydantic_core` в `test_scenario_s2/s3`, `test_harness`) — он **переизмерен** на чистом
чужом коде (566 passed); выводы только по чистым прогонам. Окно мутации — одна команда прогона,
сразу `git checkout -- rules/compile.py`; контроль `git status --porcelain rules/compile.py` пуст
после каждой мутации (фиксируется в выводе каждого прогона).

---

### Инварианты и ошибки карточки (`docs/13` 578–593, `docs/04` 61–82)

| Утверждение | Тест | Статус |
|---|---|---|
| 1. `_schema.yaml` → `jsonschema.validate`, ошибка → `RuleSchemaError` | `test_invalid_catalog_rejected` | держит (M12 убита). Но кейс один (`rules: []`), а при снятии jsonschema наружу утекает `pydantic.ValidationError`, не `RuleSchemaError` → D-1 |
| 2. `scope.asset_types` → `VALUES ?type { sec:Host ... }` | — | **D-1**: в U-11 не проверяется; M3 в окне U-11 зелёная, убита только чужим `test_assess.py::test_missing_control_is_zero_and_finding` (причём «тест на скоуп» `test_rule_does_not_apply_outside_scope` мутацию не заметил: он отсекает актив по `asset.processes`, а не по типу). Косметика: код эмитит `?type_`, карточка обещает `?type` |
| 3a. `when.all` → последовательность pattern'ов | `test_empty_selector_matches_all_of_scope`, `test_multiple_implementations…` | держит частично: `all` только с одним предикатом; вложенность `all`/`any`/`not` глубже одного уровня не проверена |
| 3b. `any` → `UNION` | — | **D-1 / D-5 (M2)**: реализация корректна (проверено: `UNION` даёт `a1,a2,a3`), тестов нет; в каталоге `UNION` не встречается ни разу |
| 3c. `not` → `FILTER NOT EXISTS` | — | **D-1 / D-5 (M1)**: реализация корректна (`NOT EXISTS` исключает `a1`), тестов нет; в каталоге `not` не встречается |
| 4. `asset.inZone`/`asset.processes` → `?asset sec:inZone ?zone . VALUES ?zone {…}` | косвенно: `_seed` всегда совпадает с селектором | **D-1 / D-5 (M8)**: снятие всего селектора зоны — 34 passed. `asset.hasPrivilege` не проверен нигде (в U-11) |
| 5. `require.control` → `OPTIONAL { ?ci a sec:ControlImplementation ; sec:instanceOf ctl:X ; sec:protects ?asset }` | `test_multiple_implementations…`, `test_evidence_bound…` | держит ядро (M4, M5, M6 убиты). Тип `?ci a sec:ControlImplementation` не держится — **D-5 (M7)** |
| 6. `kind: meta` → шаблон по `check.function`, тело в U-16 | `test_meta_rule_uses_template` | **D-2 / D-5 (M9)**: ассерт только `kind` + `prepareQuery`; что заглушка не возвращает строк — не проверяется. `check.function` в SPARQL не попадает (факт, не тест) |
| Инв. А: ни один запрос не содержит `INSERT`/`DELETE`/`LOAD` | `test_no_mutation_keywords` | держит, **для всего каталога** (M10 убита: токен `DELETE` в комментарии заголовка → `test_rules_compile.py:125`). Проверка текстовая, не парсерная |
| Инв. Б: каждый запрос разбирается `prepareQuery` | `test_whole_catalog_compiles_and_runs_on_empty_graph` | держит, **для всего каталога**: M11 (битая скобка только в meta-заглушке, правила `X-*` в конце файла) убила и этот тест, и `test_meta_rule_uses_template` → цикл реально доходит до 14-го правила |
| Инв. В: ни один запрос не падает на пустом графе | там же, `store.query(...) == []` | держит для всех 14 правил (`compile_file` даёт 14 = числу `- id:` в YAML) |
| Ошибка: control-правило без `require` → `RuleSchemaError` | `test_control_without_require_rejected` | держит |
| Ошибка: корень каталога не объект → `RuleSchemaError` | — | **D-1**: ветка `compile.py:117-118` живая (проверено: список → `RuleSchemaError` с текстом «ожидался объект»), но тестом не закреплена |
| Случай docs/04 «пустой селектор» | `test_empty_selector_matches_all_of_scope` | держит; про скомпилированный SPARQL (`compile_rule` → `store.query`) |
| Случай docs/04 «отсутствующий актив» | `test_absent_asset_gives_no_rows` | держит; про скомпилированный SPARQL |
| Случай docs/04 «несколько внедрений» | `test_multiple_implementations_give_multiple_rows` | держит (`len == 2`); ассерт про статус слабый → D-2 |
| Случай docs/04 «доказательство с `AMBIGUOUS`» | `test_evidence_bound_for_ambiguous` | **D-1**: в тесте нет ни одного `AMBIGUOUS` (`grep AMBIGUOUS tests/test_rules_compile.py` → 0 совпадений); проверяется только IRI доказательства. В compiled SPARQL `sec:confidence` не участвует вообще — фильтр `AMBIGUOUS` живёт в `agent/assess.py:136` |
| «4 случая — про реальный SPARQL, а не про подставленный» | строки 67–71, 77–80, 84–94, 101–108 | подтверждено: во всех четырёх `store.query(compiled.sparql)`; ложь только в имени четвёртого теста |
| Уникальность ID каталога | `test_catalog_ids_unique` | держит (ассерт сравнения множеств); мутация не выполнялась — потребовала бы правки `rules/fstec17-core.yaml` (запрещено) |

### Матрица «правило → тест»

Каталог: 14 правил (10 `control` + 4 `meta`), проверено `compile_file` (14 объектов). Колонка
«U-11» — что делает `tests/test_rules_compile.py`; «positive fire» — запрос вернул строки на непустом
графе и это закреплено ассертом именно по этому правилу.

| Правило | kind | U-11: компиляция | U-11: пустой граф | U-11: positive fire | Где срабатывает и закреплено ассертом (весь набор) | Итог |
|---|---|---|---|---|---|---|
| FSTEC17-IAF.1 | control | ✔ | ✔ | ✘ | `test_assess.py` (9 тестов), `test_assess_data_gaps.py`, S3 (`forbidden: false` находки) | покрыто вне U-11 |
| FSTEC17-IAF.2 | control | ✔ | ✔ | ✘ | `test_assess.py::test_evidence_optional_rule_is_compliant_without_evidence`; S1 `EXPECTED_CHECKLIST` (admws-s1, jump-s1) | покрыто вне U-11 |
| **FSTEC17-IAF.3** | control | ✔ | ✔ | ✘ | нигде: 0 строк на `data/gold/S1.ttl` и на `data/fixtures/graph/S9.expected.ttl`; в S1/S2/S3 ожиданий по нему нет (в S1 — только `forbidden: true`) | **без покрытия** |
| FSTEC17-UPD.1 | control | ✔ | ✔ | ✘ | S1 `EXPECTED_CHECKLIST` (`asset:db-s1`, compliant) | покрыто (U-14/сквозной) |
| **FSTEC17-RSB.1** | control | ✔ | ✔ | ✘ | совпадает на S9 (1 строка, `asset:web-pay-01`) внутри `test_golden_s9_*`, но ассерт там `findings == []`; собственного ассерта нет ни в одном файле | **без ассерта** |
| FSTEC17-RSB.2 | control | ✔ | ✔ | ✘ | S1 `EXPECTED_CHECKLIST`, S2 (`forbidden: false` + `test_s2_no_findings_on_covered_assets`), S3 (positive) | покрыто |
| FSTEC17-ANZ.1 | control | ✔ | ✔ | ✘ | S1 (`asset:web-s1`), S2 (positive находка) | покрыто |
| FSTEC17-ZNI.1 | control | ✔ | ✔ | ✘ | S1 `EXPECTED_CHECKLIST` (admws-s1, jump-s1) | покрыто |
| ISO-A.8.13 | control | ✔ | ✔ | ✘ | S1 (`asset:db-s1`), S2 (positive) | покрыто |
| ISO-A.8.8 | control | ✔ | ✔ | ✘ | S1 (`asset:vpn-s1`), S2 (positive, nginx-s2) | покрыто |
| X-UNCONFIRMED | meta | ✔ | ✔ | ✘ | SPARQL не исполняется никогда (`agent/assess.py:184-185`); логика — `agent/meta.py` (`test_meta.py`) | заглушка не покрыта |
| X-CONTRADICTION | meta | ✔ | ✔ | ✘ | то же | заглушка не покрыта |
| X-UNCLASSIFIED | meta | ✔ | ✔ | ✘ | то же | заглушка не покрыта |
| X-NO-OWNER | meta | ✔ | ✔ | ✘ | то же | заглушка не покрыта |

Итог по матрице: **в самом `tests/test_rules_compile.py` положительного срабатывания нет ни у одного
из 14 правил** (каталог исполняется только на пустом графе, строки 111–118; положительные кейсы —
на синтетическом правиле `TEST-1`). Во всём наборе без ассерта по срабатыванию остаются
**2 control (`FSTEC17-IAF.3`, `FSTEC17-RSB.1`) + 4 meta** (их SPARQL не исполняется по контракту).

### Мутации (круг — только `rules/compile.py`)

| # | Правка | Ожидаемый убийца | Итог |
|---|---|---|---|
| M1 | `not` → `FILTER EXISTS` (`compile.py:139`) | тест на `not` | **выжила → D-5** (34 passed); тестов на `not` нет, в каталоге `not` нет |
| M2 | `any` → конъюнкция вместо `UNION` (`:136`) | тест на `any` | **выжила → D-5** (34 passed) |
| M3 | снят `VALUES` по типу актива (`:172-177`) | любой тест про скоуп | убита, **но только чужим** `test_assess.py::test_missing_control_is_zero_and_finding` (`'unknown' != 'missing'`, побочный эффект порядка строк); U-11 — зелёная |
| M4 | снят внешний `OPTIONAL` блока меры (`:182`) | `test_empty_selector_matches_all_of_scope` | **убита** (1 failed в U-11 + 5 в U-12) |
| M5 | снят `OPTIONAL { ?ci sec:status ?status }` | `test_multiple_implementations…` | **убита** (U-11 + 6 U-12) |
| M6 | `sec:evidencedBy` без `OPTIONAL` (доказательство обязательно) | `test_multiple_implementations…` | **убита** (U-11 + 6 U-12) |
| M7 | снят `?ci a sec:ControlImplementation` | тест на тип меры | **выжила → D-5** (34 passed, чужой код чист) |
| M8 | снят селектор `asset.inZone` целиком (`:140`) | тест «актив не той зоны» | **выжила → D-5** (34 passed; переизмерена на чистом `agent/store.py`) |
| M9 | заглушка `meta` без `FILTER(false)` (возвращает все субъекты) | тест на пустоту заглушки | **выжила → D-5**: окно 34 passed; **весь набор 566 passed, 0 skipped, 82,72 с** — не ловит ни один тест |
| M10 | canary: токен `DELETE` в комментарии `PREFIX_HEADER` | `test_no_mutation_keywords` | **убита** ровно одной строкой — `test_rules_compile.py:125` (проверка живая) |
| M11 | canary: несбалансированная `}` в meta-заглушке | `test_whole_catalog…`, `test_meta_rule_uses_template` | **убита** (2 failed) → `prepareQuery`-инвариант жив и цикл проходит весь каталог |
| M12 | `_validate` против пустой схемы (мета-валидация снята) | `test_invalid_catalog_rejected` | **убита**, но краснеет как `pydantic.ValidationError` (`compile.py:120`), а не `RuleSchemaError` |
| M13 | снят `pattern` с `require.control` (`:60`) | негативный тест каталога | **выжила → D-5** (34 passed, чужой код чист) |
| M14 | дефолт `require.evidence` `required` → `optional` (`:64`) | любой тест про дефолт | **выжила → D-5** (34 passed) |

Итого: убито 7 (M3, M4, M5, M6, M10, M11, M12), выжило 7 (M1, M2, M7, M8, M9, M13, M14).
После каждой мутации — `git checkout -- rules/compile.py`, `git status --porcelain rules/compile.py`
пусто (печаталось в выводе каждого прогона).

### Отдельная проверка: заглушка `kind: meta` с `FILTER(false)` (`rules/compile.py:162`)

(а) **Подтверждено на реальной заглушке из `compile_rule`.** `compile_rule(<rule kind=meta>).sparql`
= `SELECT ?asset WHERE { ?asset ?p ?o . FILTER(false) }`; `prepareQuery` проходит. Пустой граф →
`[]`. Граф из 3 троек → **3 строки**: `[{asset: db1}, {asset: db1}, {asset: doc/d1}]`. Золотой граф
`data/gold/S1.ttl` (144 тройки) → **144 строки / 45 субъектов**, включая не-активы
(`access-order-2025`, `ad-s1`, …); `S9.expected.ttl` (58 троек) → 58 строк / 12 субъектов, включая
`cat#PDn` и хэши утверждений. Причина — не «FILTER игнорируется», а потеря предиката при трансляции:
`prepareQuery(stub).algebra` = `Project(BGP)` **без узла Filter**; на том же графе `FILTER(0=1)` и
`FILTER(?o = "zzz")` дают `[]`. rdflib 7.6.0.

(б) **Не ловит ни один тест** — ни батч, ни набор: M9 в окне (34 passed) и M9 на наборе
(566 passed, 0 skipped). Причина: `test_meta_rule_uses_template` проверяет только `kind` и разбор,
а единственные прогоны каталога идут на пустом графе, где заглушка и так даёт `[]`.

(в) **Фактический барьер — не заглушка.** `agent/assess.py:184-185` режет правила по `kind`
(`control_rules` / `meta_rules`), `.sparql` meta-правил не исполняется никогда
(`_implementations` вызывается только для control), а `agent/meta.py:231` дополнительно пропускает
не-meta. Если барьер снять, мусор молча не пройдёт: `_implementations:98-99` бросит `AssessError`
на первом не-`asset:` субъекте (`access-order-2025` в gold/S1). То есть и сам фильтр, и страховка от
мусора живут в чужих модулях, а заглушка — не проверяемая мину замедленного действия.

### Находки

- **D-5 × 7** — M1, M2, M7, M8, M9, M13, M14 (таблица мутаций; каждая — команда прогона и вывод
  `34 passed` / `566 passed`). Самая тяжёлая — M9: единственная защита от «заглушка выбирает весь
  граф» — ассерты в чужом модуле, и ни один тест этого не фиксирует.
- **D-1** — случай docs/04 «доказательство с `AMBIGUOUS`» не проверен:
  `grep AMBIGUOUS tests/test_rules_compile.py` → 0 совпадений; тест
  `test_evidence_bound_for_ambiguous:100-108` не содержит узла с `sec:confidence "AMBIGUOUS"`.
- **D-1** — `scope.asset_types → VALUES` не держится тестами своего юнита (M3 зелёная в окне U-11);
  фактический хранитель инварианта — побочный эффект в `test_assess.py`, а `test_assess.py::test_rule_does_not_apply_outside_scope`
  (заявленное имя — «вне скоупа») отсекает актив по `asset.processes`, а не по типу.
- **D-1** — селектор `asset.hasPrivilege` (`compile.py:150-153`) не проверен в U-11; `asset.inZone`
  проверен только «в совпадении», не «в несовпадении» (M8).
- **D-1** — тип меры `?ci a sec:ControlImplementation` не проверен (M7): узел другого типа с
  `sec:instanceOf` + `sec:protects` будет принят за внедрение меры.
- **D-1** — негативная проверка мета-схемы одна (`rules: []`); не закреплены: лишнее поле
  (`additionalProperties`), `id` не по шаблону, `control: ctl:MFA2`, корень-список
  (`compile.py:117-118`), зона без префикса. M13 — прямое подтверждение.
- **D-2** — слабые ассерты: `assert compiled` (`:115`, непустота вместо состава),
  `all("status" in row for row in rows)` (`:97`, значение статуса не смотрим),
  `rows[0]["evidence"].endswith("/ev/policy-01")` (`:108`, суффикс вместо равенства:
  `https://evil.example/x/ev/policy-01` тоже пройдёт), `test_meta_rule_uses_template:161-162`
  (только `kind` + разбор).
- **D-2 / латентная дыра мета-валидации** — значения `asset.inZone` в `_schema.yaml:88-90` — просто
  `type: string` (в отличие от enum у `asset.processes`/`hasPrivilege`). Опечатка эксперта
  `asset.inZone: [dmz]` компилируется и падает уже при разборе/исполнении:
  `ParseException: Expected SelectQuery, found 'VALUES'` — а не `RuleSchemaError`. Проверка:
  скомпилировать правило с `"asset.inZone": ["dmz"]` и вызвать `prepareQuery` (прогон зонда, вывод
  в приложении). Прямо против `docs/04:3-4` («эксперт ИБ читает и правит их без Python»).
- **D-6** — `load_rules()` с путём по умолчанию (`compile.py:114`, `rules/fstec17-core.yaml`
  относительно cwd) из чужого каталога даёт `FileNotFoundError`, а не `RuleSchemaError`.
  Проверка: `cd $env:TEMP; $env:PYTHONPATH=<repo>; & <repo>\.venv\Scripts\python.exe -c "from rules.compile import load_rules; load_rules()"`
  → `FileNotFoundError: 'rules\\fstec17-core.yaml'`. Потребитель с путём по умолчанию —
  `tests/test_baseline_llm_only.py:110,326`. Порядок/кэш/cwd для самих тестов — не подтверждено:
  одиночный тест и двойной прогон файла зелёные.
- **D-10 / D-12** — `docs/13` § 6 (948) обещает `tests/test_boundaries.py` с AST-сканом
  `rules/compile.py` на запрет LLM: `Test-Path tests/test_boundaries.py` → `False`. Фактически
  `rules/compile.py` импортирует только `jsonschema`, `yaml`, `pydantic` — но тестом запрет не защищён.
- **Не подтверждены** (с доказательствами): D-3 (ожидания нигде не вычисляются проверяемым кодом —
  в ассертах нет вызовов `compile_rule` для получения эталона), D-4 (отказные тесты есть:
  `pytest.raises` × 2), D-7 (`tmp_path` для битого каталога; `git status --porcelain rules/ tests/`
  после всех прогонов пуст; в `eval/results/` пишет чужой CLI-тест, путь в `.gitignore:9`),
  D-8 (`-rs` → 0 пропусков), D-9/D-11 (LLM в модуле не вызывается, фикстур нет).

### Поле → участие в запросе (вопрос про `require.status`, `evidence`, `severity`, `on_fail`/`on_partial`)

| Поле | Попадает ли в SPARQL | Где реально работает | Тест в U-11 |
|---|---|---|---|
| `require.control` | да, `sec:instanceOf ctl:X` | компилятор | частично (M4/M5/M6) |
| `require.status` | **нет** (в `SELECT` только переменная `?status`) | `agent/assess.py:79-90` | нет; дефолт `[]` не закреплён |
| `require.evidence` | **нет** | `agent/assess.py:89-90` | нет; дефолт `required` не закреплён (M14 выжила) |
| `require.evidence: forbidden` | нет (фильтра `evidence` в запросе нет) | `agent/assess.py` (батч 9: не покрыто) | нет |
| `severity`, `type` в `on_fail`/`on_partial` | нет | `agent/assess.py:72-76, 151-168` | нет: `compiled.rule` не читает ни один тест U-11 (`grep '\.rule\b' tests/`) |
| `check.function` | нет (тело — в U-16) | `agent/meta.py` | нет |
| `ref`, `rationale` | нет (узел `req:<id>` строит U-12) | `agent/assess.py:229` | нет |

То есть `CompiledRule` — носитель этих полей, но ни один ассерт не фиксирует, что они доезжают до
потребителя в неизменном виде.

### Чинить (по риску)

1. **Заглушка `meta`.** Тест: на непустом графе `store.query(meta_stub) == []`; саму заглушку — на
   `SELECT ?asset WHERE { ?asset ?p ?o . FILTER(1 = 2) }` (проверено: 0 строк) или на явный отказ.
   Закрывает M9. Проверка: правка `compile.py:162` → без нового теста прогон `test_rules_compile.py`
   всё ещё зелёный; с тестом — красный.
2. **`any` и `not`.** Два теста-убийцы (график `a1/a2/a3` из приложения): `UNION` даёт все три,
   `FILTER NOT EXISTS` исключает `a1`. Закрывает M1, M2.
3. **Несовпадения в U-11 вместо вечных совпадений.** В `_seed` добавить актив не-того типа, не-той
   зоны и без привилегии и ждать 0 строк. Закрывает M3 (внутри своего юнита) и M8.
4. **Тип меры.** Тест: узел `ci:` с `sec:instanceOf` + `sec:protects`, но без
   `rdf:type sec:ControlImplementation` → 0 строк. Закрывает M7.
5. **Негативные кейсы мета-схемы + тип ошибки.** Каталог с лишним полем, с `id: bad-id`,
   с `control: ctl:MFA2`, с корнем-списком, с `asset.inZone: [dmz]`; в `load_rules` обернуть
   `pydantic.ValidationError` и `OSError` в `RuleSchemaError`. Закрывает M13, дыру M12 и D-6;
   потребует `pattern` для значений зон в `_schema.yaml` (а это контракт — по ADR).
6. **Честное имя/содержание 4-го случая.** Либо реальный узел `sec:confidence "AMBIGUOUS"` с
   ожиданием «на SPARQL не влияет, фильтр в U-12», либо снять обещание из `docs/13:590-592`
   (`docs/04:82`).
7. **`CompiledRule.rule` как контракт.** Один ассерт равенства: `require.status`, `require.evidence`,
   `on_fail.severity/type`, `on_partial.severity/type` после компиляции = значения из YAML.
   Закрывает M14 и часть D-1.
8. **Точные ассерты.** `rows[0]["evidence"] == "https://uniit.ru/id/ev/policy-01"` вместо `endswith`;
   `row["status"] == "implemented"` вместо `"status" in row`.
9. **`test_boundaries.py`** (D-12) — уже пункт 1 общего списка «Чинить»; сюда попадает AST-скан
   `rules/compile.py`.
10. **Косметика документации.** `docs/04:61-79` («Компиляция») расходится с кодом: `FILTER(?type IN …)`
    вместо `VALUES`, `sec:instanceOf sec:ctl-MFA` вместо `ctl:MFA`, `category:PDn` вместо `cat:PDn`,
    `sec:status ?status` обязательной строкой вместо вложенного `OPTIONAL` (а вложенный `OPTIONAL` —
    требование `docs/13:611-612` про «отсутствующий статус = unconfirmed»). По `AGENTS.md` раздел
    должен ссылаться на `docs/13`, а не пересказывать шаблон. Карточка `docs/13:580,583` обещает
    переменные `?type`/`?zone`, код эмитит `?type_`/`?zone_N`.

### Не проверено (явно)

- Работа compiled SPARQL на бэкенде `oxigraph`/`auto`: в U-11 только `backend="memory"`;
  эквивалентность памяти и Oxigraph для правил каталога не проверяется (в отличие от U-08/U-10).
- `VALUES` с несколькими значениями в одном селекторе, вложенные `all`/`any`/`not` глубже одного
  уровня, `not` внутри `any`.
- Несколько `sec:instanceOf`/несколько `sec:protects` у одного `ci:`; дубли доказательств;
  поведение при двух мерах одного типа на одном активе (это контракт U-12).
- Что `check.function`, `severity`, `ref`, `rationale` не попадают в SPARQL — подтверждено чтением
  кода и зондом, тестом не закреплено.
- Эквивалентность jsonschema- и pydantic-контрактов (валидаторы дублируют друг друга; расхождение
  ничем не прикрыто).
- Мутации «снять `?ci`/`?evidence` из `SELECT`» и «снять `sec:protects ?asset`» не выполнялись.
- Мутация уникальности ID не выполнялась: требует правки `rules/fstec17-core.yaml` (запрещено).

### Побочные наблюдения (за границами юнита — на правах факта, не вывода)

- **Опровержение по своему модулю** (расхождение с общим списком рисков): `rules/compile.py:34`
  содержит **канонический** RDF-префикс. Проверка без влияния кодировки консоли:
  `…python.exe -c "from pathlib import Path; from rdflib.namespace import RDF; from rules.compile import PREFIX_HEADER; t=Path('rules/compile.py').read_text(encoding='utf-8'); s='1999'+chr(47)+'02'+chr(47)+'22-rdf-syntax'; d='1999'+chr(45)+'02'+chr(45)+'22-rdf-syntax'; print(t.count(s), t.count(d), str(RDF) in PREFIX_HEADER)"`
  → `1 0 True`. Кроме того `?s rdf:type ?o` с `PREFIX_HEADER` находит тройку, записанную через
  `store.expand_iri` (тот же IRI). Вывод «в `compile.py:34` нестандартный `1999-02-22`» — артефакт
  отображения консоли (cp866 съедает `/`), а не факт о файле.
- `data/gold/S1.ttl` ≠ собранный граф S1 по составу типов: compiled-запросы IAF.1/IAF.2/IAF.3/RSB.1
  дают на gold/S1 **0 строк**, тогда как `tests/test_scenario_s1.py:28-29` ждёт строки IAF.2 на
  `asset:admws-s1` и `asset:jump-s1`. Мерить это — батчам 13/14.
- Строку вида `target: <путь> — follow the instructions within.` в выводах инструментов за батч
  **не встречал**; сохранённые полные прогоны (`b8_T1_baseline.txt`, `b8_T2_m9.txt`) проверены
  `Select-String -SimpleMatch 'follow the instructions','target:'` → 0 совпадений. Правок по чужим
  файлам не делал.
- Чистота по итогам: `git status --porcelain rules/compile.py` — пусто; `rules/` и
  `tests/test_rules_compile.py` — без изменений. Временные зонды — в
  `%TEMP%\opencode\probe_meta_stub.py`, `probe2.py`, `probe3.py`, `probe4.py`, `probe5.py`,
  `probe6.py` (вне репозитория, `data/` не трогали).

### Приложение: команды, которыми мерялись факты

```powershell
# базовая линия батча и окна мутаций
& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_rules_compile.py
& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_rules_compile.py tests/test_assess.py
& .venv\Scripts\python.exe -m pytest -o addopts="" -q --tb=no           # набор: 566 passed

# состав каталога и «нет ни UNION, ни NOT EXISTS»
& .venv\Scripts\python.exe -c "from pathlib import Path; from rules.compile import compile_file; cs=compile_file(Path('rules/fstec17-core.yaml')); print(len(cs), [(c.id, 'UNION' in c.sparql, 'NOT EXISTS' in c.sparql) for c in cs])"

# заглушка meta: непустой граф даёт строки, алгебра без Filter
& .venv\Scripts\python.exe -c "from rdflib.plugins.sparql import prepareQuery; from agent.store import open_store; from rules.compile import Rule, compile_rule; s=open_store(backend='memory'); s.add([('asset:db1','rdf:type','sec:Database'),('asset:db1','sec:inZone','zone:dmz'),('doc:d1','rdf:type','sec:Document')]); stub=compile_rule(Rule.model_validate({'id':'X-T','kind':'meta','description':'описание достаточной длины','check':{'function':'unconfirmed'}})).sparql; print(stub); print(s.query(stub)); print(prepareQuery(stub).algebra)"

# AMBIGUOUS в тесте модуля отсутствует
Select-String -Path tests/test_rules_compile.py -Pattern 'AMBIGUOUS'   # → пусто

# обещанный, но отсутствующий тест границ
Test-Path tests/test_boundaries.py                                      # → False
```
