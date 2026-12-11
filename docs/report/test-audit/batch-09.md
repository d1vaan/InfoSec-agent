## Батч 9. U-12 agent/assess.py — не зачтён

Срез: `38c6004`, ветка `audit/tests`, грязных файлов на старте: 28 (на финише 32 — работа
соседей по `agent/ingest.py`, `agent/resolve.py`, `agent/explain.py`, `tests/test_explain.py`;
свой батч чист: `git status --porcelain agent/assess.py tests/test_assess.py
tests/test_assess_data_gaps.py` пуст на старте и на финише).
Раннер: `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_assess.py tests/test_assess_data_gaps.py`.
Тестов: 30 (параметризовано 0; `test_assess.py` — 24, `test_assess_data_gaps.py` — 6),
пропусков: 0 (`-rs` пуст), время чистого прогона: 2,06–3,39 с. Инвентарь:
`--collect-only -q` → «30 tests collected in 0.52s». Весь набор (563) не запускался —
в репозитории параллельно работают два других аудитора.

D-6 — не подтверждён: `-k "test_two_runs_give_identical_json or test_coverage_known_numbers"`
→ 2 passed; `-p no:cacheprovider` и обратный порядок файлов (`test_assess_data_gaps.py`
первым) → 30 passed; прогон из `%TEMP%` по абсолютному пути → 6 passed. Тесты не зависят от
порядка, cwd, времени и сети.
D-7 — не подтверждён: после ~25 прогонов и четырёх ручных CLI-прогонов `git status --porcelain
eval data/graph` даёт только ` M eval/harness.py` (чужая правка из базовой линии); артефактов
`eval/results/**` и `data/graph/**` тесты не создают — CLI-тест делает `monkeypatch.chdir(tmp_path)`.
D-8 — не подтверждён: 0 пропусков во всех прогонах.
D-9 — не подтверждён: фикстур LLM в батче нет, все графы строятся инлайн-хелперами
`asset()` / `control()` / `statement()`.
D-11 — в батче не подтверждён: `litellm|LLMClient|http` в двух файлах не встречается;
в `agent/assess.py` — 0 вхождений (проверка: `& .venv\Scripts\python.exe -c "import
pathlib,re; t=pathlib.Path('agent/assess.py').read_text(encoding='utf-8');
[print(p, len(re.findall(re.escape(p), t))) for p in ['litellm','agent.llm','agent.ingest','LLMClient','open(']]"`).

### Инвариант / ошибка из карточки | Тест | Статус

Источники: `docs/13-build-plan.md` 595–637 (карточка U-12), 944–955 (§ 6),
`docs/04-rules.md` 50–59 (статусная матрица — источник правды), `docs/adr/0003-scoring.md`
12–29, `docs/adr/0014-no-data-vs-missing.md` 15–49, `docs/01-architecture.md` 112–118,
`AGENTS.md` (границы `assess`).

| Инвариант / ошибка из карточки | Тест | Статус |
|---|---|---|
| `implemented` + доказательство → `compliant`, `score=1.0`, `ci_id`, `evidence`, без находки | `test_assess.py::test_implemented_with_evidence_is_compliant`, `test_assess_data_gaps.py::test_implementation_with_evidence_is_compliant` | держат |
| `implemented` без доказательства → `unconfirmed`, `score=0.5`, находка `on_partial` | `test_assess.py::test_implemented_without_evidence_is_unconfirmed` | держит |
| `planned` → `planned`, `score=0.5`, находка `on_partial` | `test_assess.py::test_planned_is_partial` | держит |
| `failed` → `failed`, `score=0.0`, находка `on_fail` | `test_assess.py::test_failed_uses_on_fail` | держит |
| меры нет (внедрение такого типа есть на другом активе) → `missing`, `score=0.0`, `ci_id=None`, находка `on_fail` | `test_assess.py::test_missing_control_is_zero_and_finding`, `test_assess_data_gaps.py::test_implementation_on_other_asset_is_missing_with_finding` | держат |
| отсутствующий `sec:status` → `unconfirmed` | — | **D-1**: хелпер `control()` всегда пишет `sec:status`, теста нет; код даёт `unconfirmed` (проверено зондом), и мутация M2 (`→ compliant`) выжила |
| незнакомый `sec:status` → `unconfirmed` | — | **D-1 + D-5 (M2 выжила)**: `status if status in STATUSES else "compliant"` — 30 passed |
| `require.evidence: optional` → без доказательства всё равно `compliant` | `test_assess.py::test_evidence_optional_rule_is_compliant_without_evidence` (`FSTEC17-IAF.2`) | держит |
| `require.evidence: forbidden` → доказательства не попадают в строку | — | **D-1 + D-5 (M9 выжила)**: ни одного такого правила в каталоге, синтетических `Rule` в тестах нет; `forbidden = False` — 30 passed |
| `require.status` (допустимые статусы внедрения) | — | **D-1 + D-5 (M10 выжила)**: снятие `or impl.status not in acceptable` — 30 passed; в каталоге у всех 10 правил `status: [implemented]`, ветка недостижима |
| несколько внедрений: `compliant > unconfirmed` | — | **D-5 (M1b выжила)**: `compliant: 1, unconfirmed: 0` — 30 passed, а на реальном графе статус падает с `compliant/1.0` до `unconfirmed/0.5` и появляется лишняя находка (доказательство ниже) |
| несколько внедрений: `unconfirmed > planned` | `test_assess.py::test_unconfirmed_beats_planned` | держит (убита M1) |
| остальные внедрения → `alternatives` | `test_assess.py::test_compliant_wins_and_others_are_alternatives`, `test_unconfirmed_beats_planned` | держат (убита M4); случай с тремя внедрениями не покрыт |
| `AMBIGUOUS`-актив → `unknown`, вне знаменателя, `data_coverage` ниже | `test_assess.py::test_ambiguous_asset_is_unknown_and_excluded_from_denominator` | держит (убита M3) |
| `AMBIGUOUS` важнее `no_data` (`reason="ambiguous"`) | `test_assess_data_gaps.py::test_ambiguous_beats_no_data` | держит (убита M15) |
| ADR-0014: ни одного внедрения типа меры → `unknown` + `reason="no_data"`, без находки, есть `DataGap` | `test_assess_data_gaps.py::test_no_implementations_anywhere_is_unknown_no_data` | держит (убита M14) |
| ADR-0014 §4: `data_coverage` по строкам, а не по активам | `test_assess_data_gaps.py::test_data_coverage_counts_rows_not_assets` | держит (убита M3) |
| ADR-0003: `coverage = Σ(w·s)/Σ(w)`, `coverage_by_severity`, `data_coverage`, `assessed_rows`, `top_gaps` — на известном ответе | `test_assess.py::test_coverage_known_numbers` (ожидания — константы 0.5 / {"high":0.5,"medium":0.5} / 0.75 / 3 / ["R2","R3"], не тавтология) | держит |
| пустой чек-лист → `coverage=0.0`, `data_coverage=0.0`, `top_gaps=[]` | `test_assess.py::test_coverage_without_rows_is_zero` | держит |
| нет потерь → `top_gaps=[]` | `test_assess.py::test_coverage_without_gaps_has_empty_top_gaps` | держит (литерал `[]` на двух `compliant`-строках; мутацию «снять фильтр `loss > 0`» не запускал) |
| `top_gaps` — ровно 5 наибольших вкладов | — | **D-1 + D-5 (M11 выжила)**: снятие `[:5]` — 30 passed (в тестах максимум 2 gaps) |
| вес строки = severity правила (ADR-0003: high 3 / medium 2 / low 1) | косвенно `test_coverage_known_numbers` (но на вручную собранных `ChecklistRow`) | **D-5 (M13 выжила)**: `_severity → return 3` — 30 passed; связь «severity правила → вес» не проверена |
| `unconfirmed`/`planned` → `on_partial`, при отсутствии `on_partial` → `on_fail` | `test_assess.py::test_implemented_without_evidence_is_unconfirmed` (первая ветка) | **D-5 (M6 выжила)**: фолбэк `or rule.on_fail` снят — 30 passed, а у 7 из 10 правил каталога `on_partial` нет (проверка ниже) |
| `compliant`/`unknown` — без находки | `test_implemented_with_evidence_is_compliant`, `test_ambiguous_asset_...`, `test_no_implementations_anywhere_...` | держат |
| ID находки `fnd:<rule>-<asset-slug>` | `test_finding_justifies_with_asset_statement_and_requirement:129` | держит |
| `justifiedBy` = актив + `Statement` (`rdf:subject` = актив) + `req:<rule>` | `test_finding_justifies_with_asset_statement_and_requirement:135-140` | держит (убита M5) |
| каждое `Finding` непустое `justifiedBy` (`min_length=1`) | тот же тест + 7 других | держит (убита M5b: `justified=[]` → 8 failed) |
| вне scope правило не даёт строк и находок | `test_assess.py::test_rule_does_not_apply_outside_scope` | держит |
| `only_rule` фильтрует каталог | `test_assess.py::test_only_rule_filters_catalog` | держит |
| `only_rule` с неизвестным ID → `AssessError` | `test_assess.py::test_only_rule_unknown_raises` | держит |
| `only_rule` с meta-ID → `AssessError` (карточка, 625–626) | `test_assess.py::test_only_rule_meta_returns_meta_findings:267` + `test_meta.py::test_assess_only_rule_accepts_meta_rule:404` | **расхождение карточки с кодом и тестами**: код возвращает `X-*`-находки, не бросая (проверено зондом); два теста закрепляют обратное карточке |
| meta-правила не исполняются как control (`kind: meta` отсекается) | `test_assess.py::test_meta_rules_do_not_create_checklist_rows` | держит (убита M8 — 6 failed) |
| X-находки сливаются в результат | `test_assess.py::test_only_rule_meta_returns_meta_findings` | держит (убита M8) |
| сортировка чек-листа `(rule_id, asset_id)` | `test_assess.py::test_checklist_is_sorted_by_rule_and_asset:342` | держит (убита M7) |
| два прогона → идентичный JSON | `test_assess.py::test_two_runs_give_identical_json` | **D-2 + D-5 (M12 выжила)**: два прогона в одном процессе на одном `store`; `tuple(sorted(items))` → `tuple(items)` даёт 4 разных порядка доказательств в 4 процессах — 30 passed |
| золотой S9: все строки `unknown`/`no_data`, находок нет | `test_assess.py::test_golden_s9_is_assessed_without_controls` | держит (убита M14) |
| золотой S9 сверяется с `data/fixtures/expected/S9.findings.yaml` | `test_golden_s9_matches_expected_findings:368` | **D-2**: константа `EXPECTED` (строка 18) в файле не используется нигде; тест ассертит хардкод `report.findings == []`, внешний эталон не читается |
| CLI: `--scenario`, путь по умолчанию `eval/results/<S>-assess/assess.json`, таблица | `test_cli_writes_json_and_prints_table:389` | держит частично: путь и `checklist[0].status` проверены; строка coverage (`покрытие … data_coverage …`) не ассертится (**D-2**) |
| CLI: нет графа → код 2 + stderr | `test_cli_missing_graph_exits_2:404` | держит |
| CLI: `--graph`, `--out`, `--rules`; `AssessError` → код 2 | — | **D-1**: тестов нет. Работоспособность подтверждена только вручную: `--out` → rc 0 + JSON с ключами `checklist/coverage/data_gaps/findings/scenario_id`; `--only-rule NOPE-1` → rc 2 |
| `AssessError`: `?asset` не `asset:` / `?ci` не `ci:` / `?evidence` не `ev:` (`assess.py:99,101-102,110-112`) | — | **D-4 + D-5 (M16 выжила)**: один `pytest.raises` на 30 тестов, проверена только ветка неизвестного `only_rule`; отключение `asset`-guard'а — 30 passed |
| AGENTS.md: `assess` не зовёт LLM и не читает документы | — | **D-12**: защищающего теста нет (детали ниже); сам код запреты соблюдает |

### Мутации

Все 18 — правки только `agent/assess.py`, окно = одна команда прогона, откат
`git checkout -- agent/assess.py`, после каждой `git status --porcelain agent/assess.py` пуст
(пустой вывод зафиксирован в каждой из 18 команд). Контроль после откатов: 30 passed.

| # | Правка | Ожидаемый убийца | Итог |
|---:|---|---|---|
| M1 | `PRIORITY`: `unconfirmed: 2`, `planned: 1` | `test_unconfirmed_beats_planned` | убита (1 failed) |
| M1b | `PRIORITY`: `compliant: 1`, `unconfirmed: 0` | должен `test_compliant_wins_and_others_are_alternatives` | **выжила → D-5** |
| M2 | `else "unconfirmed"` → `else "compliant"` (незнакомый/отсутствующий `sec:status`) | матрица статусов | **выжила → D-5** |
| M3 | `scored = list(rows)` — `unknown` возвращён в знаменатель | `test_ambiguous_asset_...`, `test_coverage_known_numbers`, `test_zero_assessed_rows_...`, `test_data_coverage_counts_rows_not_assets` | убита (4 failed) |
| M4 | `alternatives = []` | `test_compliant_wins_and_others_are_alternatives`, `test_unconfirmed_beats_planned` | убита (2 failed) |
| M5 | `justified = [asset, "req:<rule>"]` — `Statement` потеряны | `test_finding_justifies_with_asset_statement_and_requirement` | убита (1 failed) |
| M5b | `justified = []` | тот же тест + `min_length=1` в `Finding` | убита (8 failed, `ValidationError`) |
| M6 | `spec = rule.on_partial` (без `or rule.on_fail`) | должен тест на `planned`/`unconfirmed` у правила без `on_partial` | **выжила → D-5** |
| M7 | удалён `rows.sort(key=(rule_id, asset_id))` | `test_checklist_is_sorted_by_rule_and_asset` | убита (1 failed) |
| M8 | `control_rules = list(rules)`, `meta_rules = []` — meta исполняются как control | `test_meta_rules_do_not_create_checklist_rows`, `test_only_rule_meta_returns_meta_findings` | убита (6 failed, `AssessError` на не-активах) |
| M9 | `forbidden = False` — `require.evidence: forbidden` игнорируется | должен тест с `forbidden` | **выжила → D-5** |
| M10 | снят `or impl.status not in acceptable` (`require.status`) | должен тест с `require.status: [planned]` | **выжила → D-5** |
| M11 | `top_gaps` без `[:5]` | должен тест с >5 потерявшими правилами | **выжила → D-5** |
| M12 | `evidence=tuple(items)` вместо `tuple(sorted(items))` | `test_two_runs_give_identical_json` | **выжила → D-5** + реально недетерминированный вывод (ниже) |
| M13 | `_severity(...) → return 3` | должен тест «severity правила → вес строки» | **выжила → D-5** |
| M14 | `_any_control_exists → return True` (ADR-0014 `no_data` сломан) | `test_no_implementations_anywhere_is_unknown_no_data`, золотой S9, CLI-тест | убита (4 failed) |
| M15 | ветка `if asset in ambiguous:` → `if False:` | `test_ambiguous_asset_...`, `test_ambiguous_beats_no_data` | убита (2 failed) |
| M16 | guard `if not asset.startswith("asset:")` → `if False:` | должен тест с не-активом в `?asset` | **выжила → D-5** |

Итог: 9 убиты, 9 выжили. По критерию `docs/prompts/test-audit.md` («выжила хотя бы одна
мутация») — **не зачтён**.

Доказательства, что выжившие мутации меняют поведение (а не эквивалентны):

* M1b (`compliant=1, unconfirmed=0`) на графе «одно доказанное + одно недоказанное внедрение
  одного актива»: базово `status=compliant score=1.0 ci_id=ci:mfa-02 findings=[]`, при мутации
  `status=unconfirmed score=0.5 ci_id=ci:mfa-01 findings=[('fnd:FSTEC17-IAF.1-db01',
  'unconfirmed_control', 'medium')]`. Проверка (правку `PRIORITY` делает сам зонд, файл не
  трогаем): `& .venv\Scripts\python.exe $env:TEMP\opencode\probe_priority.py` при
  `$env:PYTHONPATH = (Get-Location).Path`.
* M6: правило каталога `FSTEC17-UPD.1` (без `on_partial`, `on_fail: high/missing_control`),
  внедрение `ctl:LeastPrivilege` со `sec:status "planned"`: базово
  `status=planned score=0.5 findings=[('fnd:FSTEC17-UPD.1-db01','missing_control','high')]`,
  при мутации `findings: []` — находка исчезает полностью, 30 тестов зелёные. Проверка:
  `& .venv\Scripts\python.exe $env:TEMP\opencode\probe_partial.py`.
  Состав правил без `on_partial` (7 из 10 control): `FSTEC17-IAF.2, IAF.3, UPD.1, RSB.2,
  ANZ.1, ZNI.1, ISO-A.8.8` — команда: `& .venv\Scripts\python.exe $env:TEMP\opencode\probe_catalog.py`.
* M12: порядок доказательств в `assess.json` при 4 доказательствах на одном `ci` — базово три
  процесса подряд дают `['ev:alpha','ev:bravo','ev:charlie','ev:delta']`; при мутации четыре
  процесса дали четыре разных порядка (`charlie,delta,bravo,alpha` / `charlie,alpha,bravo,delta`
  / `delta,alpha,bravo,charlie` / `bravo,charlie,delta,alpha`), тесты — 30 passed. Проверка:
  `1..4 | ForEach-Object { & .venv\Scripts\python.exe $env:TEMP\opencode\probe_evidence_order.py }`.

### Находки

* **D-5 + D-1 (критично). Приоритет `compliant > unconfirmed` не проверен ничем** —
  `tests/test_assess.py::test_compliant_wins_and_others_are_alternatives` (строка 223) строит
  пару `planned` + `implemented+evidence`, то есть сравнивает `compliant` только с `planned`.
  Пара «доказанное + недоказанное» — ровно тот случай, который даёт LLM-извлечение, — в
  матрице не покрыта; инверсия приоритета обесценивает доказательство и порождает ложную
  находку. Проверка: мутация `PRIORITY = {"compliant": 1, "unconfirmed": 0, ...}` +
  `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_assess.py
  tests/test_assess_data_gaps.py` → 30 passed.
* **D-5 + D-1 (критично). Незнакомый и отсутствующий `sec:status` → `compliant` незамечаем** —
  `agent/assess.py:104` (`status if status in STATUSES else "unconfirmed"`), тест с таким
  статусом есть только в `test_rules_compile.py`/`test_shacl.py`, но не в `assess`
  (проверка: `Select-String -Path tests\*.py -Pattern 'sec:status'` — в батчевых файлах
  встречается только шаблон `sec:status "{status}"`). Опечатка извлечения
  (`"implimented"`, `"in-review"`, `"активна"`) молча превращается в `compliant/1.0` и
  завышает покрытие.
* **D-5 + D-1 (критично). Фолбэк `on_partial → on_fail` не покрыт, а работает на боевом
  каталоге** — `agent/assess.py:155`; 7 из 10 control-правил не имеют `on_partial`, при снятии
  фолбэка они перестают давать находки вообще (`FSTEC17-UPD.1`/`planned` → `findings: []`).
* **D-5 + D-2 (критично для детерминизма). `test_two_runs_give_identical_json`
  (`test_assess.py:345`) не способен увидеть недетерминизм порядка**: два вызова в одном
  процессе на одном объекте `store` наследуют один `PYTHONHASHSEED`, поэтому порядок `set`
  совпадает по построению; при снятии `sorted()` вывод расходится между процессами, тест зелёный.
* **D-12 (критично по AGENTS.md). Запрет «`assess` не зовёт LLM и не читает документы» не
  защищён ни одним тестом.** `docs/13-build-plan.md` 948–949 обещает `tests/test_boundaries.py`
  (AST-скан импортов и запрет `open(`/`Path.read_text`/`agent.ingest`) — файла нет; AST-проверок
  в `tests/` нет вообще. Проверка: `Get-ChildItem tests -Filter *.py | Select-String -Pattern
  "test_boundaries|import ast|ast\."` → пусто (каталог `tests/` просмотрен целиком, 32 файла,
  `test_boundaries.py` отсутствует). Сейчас код запреты соблюдает: `litellm`, `agent.llm`,
  `agent.ingest`, `LLMClient`, `open(` — 0 вхождений в `agent/assess.py`; единственное
  `read_text` — `graph_path.read_text(...)` (строка 335), чтение самого графа, а не корпуса
  документов.
* **D-10. `docs/13` § 6 обещает три теста, двух файлов и одного имени в репозитории нет**:
  `tests/test_boundaries.py` (нет), `tests/test_determinism.py` (нет — «одинаковый вход →
  одинаковый результат» сквозняком не проверен), `tests/test_assess.py::test_justified` (нет;
  проверка `Select-String -Path tests\*.py -Pattern "def test_justified"` пуста, фактическое
  имя — `test_finding_justifies_with_asset_statement_and_requirement`).
* **D-3. `test_assess_data_gaps.py::test_zero_assessed_rows_undefined_coverage` (130–142) —
  тавтология**: строки 139–142 сами воспроизводят ветку `eval/harness.py`
  (`scores = {}; if result.assessed_rows == 0: scores["coverage"] = None;
  assert scores["coverage"] is None`); `eval.harness` в тест не импортируется, ассерт
  гарантирован предыдущим `assert result.assessed_rows == 0`. Реальная ветка
  `eval/harness.py:306-307` не проверена нигде: `Select-String -Path tests\test_harness.py
  -Pattern "coverage"` → 0 совпадений. Иными словами удаление `if assessed_rows == 0:
  scores["coverage"] = None` из харнесса набор не покрасит (сам харнесс не мутировал —
  файл запрещён к правке; доказательство — grep).
  Остальные coverage-ассерты не тавтологичны: `test_coverage_known_numbers` (301–315) и
  `test_data_coverage_counts_rows_not_assets` (148–158) оперируют литералами.
* **D-2. Золотой S9 не сверяется с эталоном**: `EXPECTED` (`test_assess.py:18`, путь
  `data/fixtures/expected/S9.findings.yaml`) не используется в файле (проверка:
  `Select-String -Path tests\test_assess.py -Pattern "EXPECTED"` — только объявление), тест
  368 ассертит литерал `[]`. Эталонный файл сейчас и есть `[]`, так что тест не врёт, но
  связь «граф → находки → эталон» не замыкается: правка `S9.findings.yaml` не покрасит набор.
* **D-1. `require.evidence: forbidden` и `require.status` не проверены** (M9, M10) — тесты
  собирают правила только из `rules/fstec17-core.yaml`, где нет ни одного `forbidden` и везде
  `status: [implemented]`; синтетических `Rule`/`CompiledRule` в батче нет ни одного.
* **D-1. `top_gaps` ≤ 5 не проверен** (M11); `test_coverage_known_numbers` содержит 2 gaps,
  золотой S9 — 0 (все строки `unknown`).
* **D-5. Вес строки ≠ severity правила не проверен** (M13): `coverage()` проверяется на
  вручную собранных `ChecklistRow`, а связка «`on_fail.severity` → `severity_weight`» — ничем.
  Прогон золотого S9 даёт `coverage_by_severity={}` (все строки вне знаменателя), так что
  веса в интеграции не видны.
* **D-4. Отказные ветки не покрыты**: один `pytest.raises` на 30 тестов
  (`Select-String -Path tests\test_assess.py,tests\test_assess_data_gaps.py -Pattern
  "pytest.raises"` → одна строка, 263). Не проверены `AssessError` для не-`asset:` (99),
  не-`ci:` (101–102), не-`ev:` (110–112) и ветка `main()` `except AssessError → return 2`
  (342–344); M16 это подтверждает.
* **D-1. CLI покрыт двумя из четырёх сценариев**: `--graph`, `--out`, `--rules`, а также
  печать coverage в stdout (строки 311–314) не ассертятся. Ручная проверка: `--out` → rc 0,
  файл создан, JSON с ключами `checklist/coverage/data_gaps/findings/scenario_id`,
  `data_gaps[0] = {rule_id: FSTEC17-IAF.1, control: ctl:MFA, assets: [asset:db-pdn-s2]}`;
  `--only-rule NOPE-1` → rc 2.
* **Расхождение карточки с кодом (не подгонял ни тест, ни карточку)**: `docs/13-build-plan.md`
  625–626 требует `AssessError` для `only_rule` с meta-ID; код (179–185) возвращает
  `X-*`-находки, и это закреплено двумя тестами — `test_assess.py::test_only_rule_meta_returns_meta_findings`
  и `test_meta.py::test_assess_only_rule_accepts_meta_rule` (404). Проверка: зонд
  `assess(store, compiled, only_rule="X-UNCONFIRMED")` → `NOT RAISED`,
  `findings=[('fnd:X-UNCONFIRMED-mfa-01', 'X-UNCONFIRMED')]`. Требуется ADR/правка карточки,
  не тест.
* **Вне батча, но найдено в ветке `assess` — механизм «meta-правила не исполняются» сломан**:
  заглушка `SELECT ?asset WHERE { ?asset ?p ?o . FILTER(false) }`
  (`rules/compile.py:162`) возвращает **все субъекты графа**, а не пустоту — `FILTER(false)`
  в этом rdflib не фильтрует, `FILTER(1 = 2)` фильтрует. Проверка:
  `& .venv\Scripts\python.exe $env:TEMP\opencode\probe_filter.py` →
  `FILTER(false) rows: [{'asset': ...db01} ×3]`, `FILTER(1 = 2) rows: []`. Отсюда M8 даёт не
  пустой чек-лист, а `AssessError` на `ci:`/`stmt:`-субъектах (6 failed). Безопасность
  обеспечивает единственный рабочий барьер — `kind != "meta"` в `assess.py:184` (он, к счастью,
  под тестом). Владельцу U-11 (`rules/compile.py`) менять заглушку на `FILTER(1 = 2)` или
  `ASK`-форму.
* **Вне батча — противоречивый `sec:status` на одном внедрении трактуется «первый выигрывает»**:
  `agent/assess.py:106` (`setdefault(ci, (status, set()))`) молча берёт первый по порядку
  SPARQL статус: тот же граф с `sec:status "implemented" ; sec:status "failed"` в одном
  узле даёт `compliant/1.0`, в обратном порядке троек — `failed/0.0`; при полном каталоге
  находок ноль (`X-CONTRADICTION` смотрит только `sec:Statement`-реификацию,
  `agent/meta.py:124-134`, а `ontology/shapes.ttl:47` задаёт `sh:minCount 1` + `sh:in` без
  `sh:maxCount 1`). Проверка: `& .venv\Scripts\python.exe $env:TEMP\opencode\probe_conflict.py`
  и `probe_conflict2.py`. Как ведёт себя конвейер целиком (карантин U-10) — не проверял.
* **Вне батча — пространство имён RDF не каноническое**: `agent/assess.py:56` объявляет
  `PREFIX rdf: <http://www.w3.org/1999-02-22-rdf-syntax-ns#>`; та же форма в
  `ontology/core.ttl:7`, `shapes.ttl:4`, `rules/compile.py:34`, `agent/meta.py:19` и в
  фикстурах (`data/fixtures/graph/S9.expected.ttl:4`), и в установленном rdflib 7.6.0
  (`_NS = Namespace("http://www.w3.org/1999-02-22-rdf-syntax-ns#")`). Внутри системы
  согласованно (`store.NAMESPACES["rdf"]` совпадает, `justifiedBy` собирается), поэтому
  **дефектом тестов U-12 не считаю** — но это не тот IRI, что у W3C, и внешний инструмент
  (`rdf:type`/`rdf:subject`) эти графы не прочтёт. Проверка:
  `& .venv\Scripts\python.exe -c "from rdflib.namespace import RDF, XSD; print(RDF, XSD)"`
  (XSD/RDFS/OWL канонические, испорчен только RDF). Владельцам U-02/U-08/U-10.

Сквозные вопросы аудита в части этого батча:
1. Кто проверяет запрет LLM/чтений в `assess` — **никто** (D-12 выше); код запрет соблюдает.
2. Кто проверяет «одинаковый вход → одинаковый результат» сквозняком — **никто**:
   `tests/test_determinism.py` отсутствует, локальный тест однопроцессный (M12).
3. Кто проверяет, что `@pytest.mark.llm` не просачивается в `make test` — маркер объявлен в
   `pyproject.toml` (`markers = ["llm: ..."]`), но в `tests/` не используется ни разу
   (`Select-String -Path tests\*.py -Pattern "pytest.mark"` даёт только `parametrize`) —
   фиксация для батча 14.

### Чинить (по риску)

1. Тест на пару «доказанное + недоказанное» внедрения одного актива: `compliant`, `score=1.0`,
   `ci_id` = доказанное, `alternatives=[недоказанное]`, `findings == []`. Убивает M1b.
   Проверка: `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_assess.py -k compliant`
   (после добавления — и с мутацией `PRIORITY`).
2. Параметризованный тест `sec:status` ∈ {`""` (нет узла), `"in-review"`, `"активна"`,
   `"unconfirmed"`} → `unconfirmed`/0.5/`unconfirmed_control`. Убивает M2.
3. Тест на правиле без `on_partial` (боевой `FSTEC17-UPD.1` или синтетический `Rule`) в
   статусах `planned` и `unconfirmed` → находка из `on_fail`. Убивает M6.
4. Тест `require.evidence: forbidden` (доказательства есть в графе → `row.evidence == []`,
   `status == "compliant"`) и тест `require.status: [planned]` + внедрение `implemented`
   → `unconfirmed`. Убивают M9, M10.
5. `tests/test_boundaries.py`: AST-скан `agent/assess.py` на запрет `import litellm`,
   `agent.llm`, `agent.ingest`, вызовов `open(`/`read_text`/`urlopen` (кроме чтения `--graph`
   в `main`) + AST-скан `agent/graph.py`, `agent/meta.py`, `rules/compile.py`. Закрывает D-12
   и первую строку `docs/13` § 6.
6. `tests/test_determinism.py`: два прогона в **разных процессах** (`subprocess` с разным
   `PYTHONHASHSEED`) → побайтово равный `assess.json` на графе с ≥2 доказательствами на `ci`
   и ≥3 внедрениями. Убивает M12, закрывает вторую строку § 6.
7. Кросс-модульный тест `assess → eval.harness`: при `assessed_rows == 0` метрика `coverage`
   уходит в `metrics_undefined` (реальный вызов `eval/harness.py` вместо самописной ветки в
   `test_assess_data_gaps.py:139-142`). Убивает D-3.
8. Замкнуть золотой S9 на эталон: читать `EXPECTED` (`yaml.safe_load`) и сравнивать
   `report.findings` с ним, а не с литералом `[]`; заодно добавить в `S9.expected.ttl`
   внедрение меры, чтобы тест перестал быть «пустым».
9. Тест `top_gaps`: 7 правил с потерями → ровно 5 и по убыванию вклада; тест веса строки:
   правило `on_fail.severity: medium` → `severity_weight == 2` (убивает M11, M13).
10. Тесты отказных веток: `pytest.raises(AssessError)` на `?asset` не-`asset:`, `?ci`
    не-`ci:`, `?evidence` не-`ev:`; CLI с `--only-rule НЕТ` → `2`; CLI с `--out`/`--graph`
    в `tmp_path`; ассерт `data_coverage` в stdout.
11. Косметика: переименовать/дополнить `test_missing_control_is_zero_and_finding` (в теле
    находка не ассертится) и согласовать `docs/13` 625–626 с кодом по `only_rule` + meta-ID.
12. Вне тестов U-12, но блокирует доверие к ветке: `FILTER(false)` → `FILTER(1 = 2)` в
    `rules/compile.py:162`; решить судьбу двух `sec:status` на одном `ci` (`sh:maxCount 1`
    в `shapes.ttl` или `AMBIGUOUS`-флаг в `assess`).

### Не проверено

- Мутации `PRIORITY` для пар `failed/missing` и `missing/unknown` (не запускались —
  `unknown` исключается из чек-листа находок, эффект невидим).
- Поведение `assess` на графе, собранном реальным `agent/graph.py`/`agent/build.py`
  (только фикстура `S9.expected.ttl` и инлайн-графы); сценарные тесты S1–S3 — батч 14.
- Как конвейер целиком (SHACL-карантин U-10) обрабатывает два `sec:status` на одном `ci`.
- Покрытие (`pytest-cov`) не измерялось; весь набор (563 теста) не запускался из-за
  параллельных аудиторов; `eval/harness.py` и `rules/compile.py` не мутировались (файлы
  запрещены), их находки — только grep/чтение.
