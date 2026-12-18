## Батч 5. U-07 agent/resolve.py — не зачтён

Срез: `38c6004`, грязных файлов: 28 (в т. ч. 4 модуля вызываемого кода: `agent/build.py`,
`agent/extract.py`, `agent/llm/client.py`, `agent/settings.py`). `agent/resolve.py` и
`tests/test_resolve.py` — чистые (`git status --porcelain agent/resolve.py` пусто).
Раннер: `.venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_resolve.py`.
Тестов: 47 (параметризовано 0), пропусков: 0, время: 6.07 s (чистый прогон:
`47 passed in 6.07s`; диапазон прогонов мутаций 6.0–10.7 s).
Файл теста — 838 строк, а не 645, как указано в задании батча: файл вырос в `6a8cea2`
(«T-36: добавить алиасы пересказов S1 и регрессионный тест resolve»).
Проверки окружения: `pytest 9.2.0`, плагинов случайного порядка нет (`pytest_randomly`,
`xdist`, `pytest_order` — отсутствует); прогон с `-p no:cacheprovider` зелёный; прогон из
чужого cwd (`C:\Users\…\Temp\opencode`, абсолютный путь к файлу) — зелёный; `git
status --porcelain` до и после полного прогона идентичен (тесты ничего не пишут в
репозиторий) → D-6, D-7 не подтверждены. Пропусков нет → D-8 не подтверждён. Живых
вызовов модели нет (`test_t36…` идёт через `RecordedClient` по фикстурам, 6 s) → D-11 не
подтверждён.

Инвентаризация: все 9 пунктов алгоритма из карточки `docs/13-build-plan.md` (строки
383–413), 4 инварианта (строки 410–413), 5 обещанных сценариев «Тесты» (строки 414–417)
и 4 решения ADR-0012 сверены с телами тестов.

### Инвариант / ветка алгоритма → тест

| Инвариант / ветка (источник) | Тест | Статус |
|---|---|---|
| п. 1 `alias_index` сеется из манифеста (имя из манифеста, не из ответа) | `test_manifest_asset_resolves_by_name`, `test_manifest_name_wins_over_extracted` | держит (`name` = имя манифеста, `aliases == ["БД портала"]`) |
| п. 1 имена из `data/aliases.yaml` | `test_project_alias_file_loads`, `test_alias_lookup_normalizes`, `test_alias_resolves_to_manifest_id` | держит |
| п. 1 конфликт имени манифеста и алиаса → warning `alias_conflict` (resolve.py:321) | — | **D-1**: warning не ассертится нигде (`grep alias_conflict tests/test_resolve.py` пуст) |
| п. 2 нормализация: casefold, пробелы, кавычки, `ё→е` | `test_normalize_name`, `test_alias_lookup_normalizes` | держит (мутация M7 убита) |
| п. 2 снятие кавычек `„ “ ” ‘ ’` (`_QUOTES`, resolve.py:59) | — | **D-1**: в тестовом файле этих символов 0 вхождений (подсчёт: `„`=0, `“`=0, `”`=0, `‘`=0, `’`=0; есть только `«»`×11 и backtick×14) → удаление их из `_QUOTES` не поймается |
| п. 3 авто-ID существует и stable для одного имени | `test_auto_id_is_deterministic`, `test_different_names_get_different_auto_ids` | **D-2**: только `startswith("asset:auto-")`; ни один ассерт не сверяет digest — правка `hexdigest()[:8]` → `[:6]` или смена входа хэша `f"{name}\|{type_}"` не фиксируется |
| п. 3 / ADR-0004 п. 2 формат `<префикс>:auto-<sha1[:8]>`, у `cat:`/`ctl:` без дефиса | — | **D-1**: нет ни одного теста, создающего авто-ID для `cat:`/`ctl:`/`req:` (типы в тестах: Database 29, Zone 7, ControlImplementation 5, Host 3, System 2, Control 2, DataCategory 2 — `Requirement`/`Threat`/`Risk`/`Evidence` 0) → `NO_HYPHEN_PREFIXES` (resolve.py:49) не проверяется (проверка: `grep -c '"Requirement"\|"Threat"\|"Risk"' tests/test_resolve.py` = 0). Мутацией не проверял (лимит 8) |
| п. 4 авто-ID `zone:` → `AMBIGUOUS` + `unmatched_canonical` | `test_unknown_zone_is_ambiguous`, `test_unknown_name_with_parentheses_stays_auto` | держит (мутация M2 убита) |
| п. 4 то же для `cat:`, `ctl:`, `req:` | — | **D-1**: доказано прогоном M2 — при `CANONICAL_PREFIXES = frozenset()` упали только `test_unknown_zone_is_ambiguous` и `test_t36…`; ни один тест не проходит по `cat:`/`ctl:`/`req:` |
| п. 4 явный ID в имени ≠ догадка → без `unmatched_canonical` (ADR-0012 п. 1) | `test_embedded_id_wins_over_the_alias_table`, `test_embedded_account_id_does_not_become_ambiguous` | держит |
| п. 5 `System` пропущен + `unsupported_type:System:ss` + нет записи в `local_map` | `test_unsupported_type_is_skipped` | держит (точное равенство строки warning'а) |
| п. 5 то же для `Threat`, `Risk` | — | **D-1**: этих типов в тестах нет (grep пуст); путь общий (`TYPE_PREFIX.get → None`), риск низкий, но формально не покрыт |
| п. 6 разные типы при одном имени → узлы НЕ сливаются | `test_same_name_other_type_is_not_merged` | держит (мутация M1 убита) |
| п. 6 те же узлы → оба `AMBIGUOUS` | `test_same_name_other_type_is_not_merged:267` | держит |
| п. 6 warning `name_collision` (resolve.py:417) | — | **D-1**: `grep name_collision tests/test_resolve.py` пуст — предупреждение, которым карточка требует сигнализировать коллизию, не проверяется |
| п. 6 `variant_conflict` при нескольких вариантах имени (resolve.py:357) | — | **D-1**: warning не ассертится (grep пуст) |
| п. 7 узел по имени из нескольких ответов без алиаса → `AMBIGUOUS` | `test_same_name_without_alias_merges_as_ambiguous` | держит (`len==1`, `confidence`, `len(sources)==2`, `ambiguous == [id]`) |
| п. 7 склейка через алиас/манифест НЕ даёт `AMBIGUOUS` | `test_s9_chunks_merge_by_alias` (`"asset:db-pdn-s2" not in result.ambiguous`) | держит |
| п. 8 концы связи ищутся по `(chunk_id, local_id)` (ADR-0004 п. 6) | `test_manifest_asset_resolves_by_name:168`, `test_local_map_covers_every_materialized_entity`, `test_same_local_id_in_two_chunks_with_different_ids_is_ambiguous` | держит (мутация M3 убита тремя тестами) |
| п. 8 / ADR-0012 п. 3 фолбэк на документ + `ambiguous_endpoint` при двух кандидатах | `test_relation_may_reference_local_id_from_another_chunk`, `test_same_local_id_in_two_chunks_with_different_ids_is_ambiguous` | держит |
| п. 8 неизвестный конец → `dangling_relation`, связь отброшена | `test_dangling_relation_is_dropped`, `test_relation_to_skipped_entity_is_dangling`, `test_local_id_from_another_document_still_dangles` | держит (мутация M6 убита всеми тремя) |
| п. 8 узел с самим собой → `self_relation`, связь отброшена | `test_self_relation_is_dropped` | **D-2/D-1**: единственный кейс — `dd → derivedFrom → dd`, т. е. один и тот же `local_id`. Ветка «два разных `local_id` разрешаются в один канонический ID» (собственно причина warning'а) не покрыта: правка `if subject == target` → `if relation.from_ == relation.to` не поймается (мутацией не проверял, лимит 8) |
| п. 9 конфликт атрибута: первое значение + запись в `conflicts` | `test_attribute_conflict_keeps_first_and_reports` | держит (полное равенство dict) |
| п. 9 одинаковое значение — не конфликт | `test_same_attribute_value_is_not_a_conflict` | держит |
| п. 9 «порядок детерминирован: ответы сортируются по (document_id, chunk_id)» | `test_order_of_extractions_does_not_change_result` | **D-5 (M8)**: мутация `ordered = list(extractions)` → 47 passed; зонд показал реальный дрейф результата (см. «Мутации») |
| п. 9 сортировка `conflicts` | — | **D-5 (M5)**: `conflicts.sort()` снят — 47 passed |
| инвариант «все ID проходят regex U-01» | — | **D-1**: явного ассерта нет (`ID_PATTERNS` в тестах не встречается); фактически держится валидатором `EntityId` при построении `Entity`, но формат авто-ID не закреплён (см. две строки выше) |
| инвариант `len(local_map) == Σ материализованных сущностей` | `test_local_map_covers_every_materialized_entity` + `test_unsupported_type_is_skipped:296` | держит (оба конца: счётчик и «пропущенный не входит») |
| инвариант «каждый конец связи есть в `entities`» | — | **D-1**: ни одного ассерта вида `relation.subject in result.entities` (grep `in result\.entities` даёт только `result.entities.values()` в 267) |
| инвариант «результат не зависит от порядка входных ответов» | `test_order_of_extractions_does_not_change_result` | **D-2/D-5**: сравнение только `entities.keys()` и `relations`; `ambiguous`, `conflicts`, `warnings`, `local_map` и содержимое сущностей (имя, `aliases`, атрибуты) не сравниваются |
| инвариант «`ambiguous` сортируется» | — | **D-5 (M5)** |
| `ResolveResult.alias_index` = `(имя, тип) → id` | — | **D-1**: поле не ассертится ни в одном тесте (grep `alias_index` пуст) |
| `ResolvedRelation.chunk_id` / `confidence` | `test_relations_are_mapped_to_canonical_ids` | **D-1**: проверяется только `(subject, predicate, object)` и `isinstance(source, SourceRef)` |
| ADR-0012 п. 1 `split_id` (токен по шаблону префикса, остаток чище, пустой остаток = имя) | `test_embedded_id_is_extracted_with_the_type_prefix`, `test_embedded_id_works_for_zone_with_trailing_description`, `test_bare_id_is_a_name_and_an_id`, `test_id_of_another_type_is_not_taken`, `test_id_prefix_must_match_the_declared_type`, `test_name_without_id_is_untouched` | держит |
| ADR-0012 п. 2 `name_variants` + префиксный алиас по границе слова | `test_alias_in_parentheses_is_matched`, `test_entity_named_with_alias_in_parentheses_gets_canonical_id`, `test_unknown_name_with_parentheses_stays_auto`, `test_name_starting_with_alias_gets_canonical_id`, `test_longest_alias_prefix_wins`, `test_prefix_match_does_not_cut_a_word`, `test_the_longer_prefix_beats_the_shorter_one` | держит |
| ADR-0012 п. 4 `implements` `ControlImplementation→Control` = `instanceOf`, остальные не трогать | `test_implementation_of_a_control_type_is_instance_of` | держит по существу; второй ассерт строки 838 пуст (см. D-2) |
| Отказы таблицы алиасов: дубль алиаса, дубль canonical, битый ID, нет файла | `test_alias_file_with_duplicate_alias_is_rejected`, `…_duplicate_canonical_…`, `…_bad_canonical_…`, `test_missing_alias_file_raises` | держит (`pytest.raises(ResolveError)`) → D-4 не подтверждён: отказные ветки в файле есть |
| `AliasRecord._type_matches_prefix`: `asset:` без явного `type` → ошибка (resolve.py:140) | — | **D-1**: ветка не покрыта (все asset-записи в тестах с явным `type`) |
| Пустой вход | `test_empty_input_gives_empty_result` | держит |
| Граница модуля «resolve не решает спорное без `AMBIGUOUS`» (AGENTS.md) — AST-проверка | — | **D-12**: `import ast` в `tests/` не встречается, `tests/test_boundaries.py` нет (совпадает со сводной таблицей отчёта) |

### Мутации

Все правки — только в `agent/resolve.py`, окно = один прогон, откат `git checkout --
agent/resolve.py`, после каждого отката контроль `git status --porcelain
agent/resolve.py` (пусто) и зелёный прогон.

| # | Правка | Ожидаемый убийца | Итог |
|---|---|---|---|
| M1 | слить узлы с одинаковым именем при разных типах (`entity_id = name_merge.setdefault(key[0], entity_id)`) | `test_same_name_other_type_is_not_merged` | убита (`1 failed, 46 passed`, `assert 1 == 2`, tests\test_resolve.py:266) |
| M2 | `CANONICAL_PREFIXES = frozenset()` — снять `AMBIGUOUS`/`unmatched_canonical` для `zone:`/`cat:`/`ctl:`/`req:` | `test_unknown_zone_is_ambiguous` | убита (`test_unknown_zone_is_ambiguous`, `test_t36_resolve_survives_paraphrase_names_s1`). Побочный вывод: убит только zone → `cat:`/`ctl:`/`req:` не покрыты (D-1) |
| M3 | `local_map` ключуется документом, а не чанком (и поиск конца связи по `document_id`) | `test_same_local_id_in_two_chunks_with_different_ids_is_ambiguous` | убита (`test_manifest_asset_resolves_by_name` KeyError, `test_local_map_covers_every_materialized_entity`, `test_same_local_id_in_two_chunks_with_different_ids_is_ambiguous`) |
| M4 | снять `relations.sort(...)` | — | убита `test_implementation_of_a_control_type_is_instance_of` (порядок двух связей в одном чанке). Замечание: `test_order_of_extractions_does_not_change_result` тут не при чём — она не замечает перестановку, потому что `resolve` заранее сортирует вход |
| M5 | снять `ambiguous.sort()`, `conflicts.sort()`, `warnings.sort()` | — | **выжила → D-5** (`47 passed in 6.61s`). Зонд `probe_m5.py` на мутанте: `ambiguous==sorted: False`, `conflicts==sorted: False`, `warnings==sorted: False` — вывод реально рассортирован иначе, тесты зелёные. (Снятие сразу трёх сортировок переживает прогон ⇒ каждое из трёх снятий переживает по отдельности.) Проверка: закомментировать строки 489–491 и прогнать файл |
| M6 | снять warning `dangling_relation` (связь по-прежнему отбрасывается) | `test_dangling_relation_is_dropped` | убита (`test_dangling_relation_is_dropped`, `test_relation_to_skipped_entity_is_dangling`, `test_local_id_from_another_document_still_dangles`) |
| M7 | `normalize_name` без `replace("ё", "е")` | `test_normalize_name` | убита (`1 failed`: `test_normalize_name`). Убийца ровно один: влияние `ё` на матчинг алиасов («удалённого»/«удаленного») через `resolve` не проверено |
| M8 | `ordered = list(extractions)` вместо `sorted(extractions, key=(document_id, chunk_id))` | — | **выжила → D-5** (`47 passed in 8.38s`). Не эквивалентный мутант — зонд `probe_m8.py`: на мутанте `owner='служба сопровождения'` при прямом порядке и `owner='ИБ'` при обратном (то же с `conflicts[0]['doc']` и с именем авто-сущности `Сервер отчётов` vs `Сервер отчётов Бухгалтерии`); на чистом коде оба порядка дают одинаковый результат. То есть инвариант «первое значение при детерминированном порядке» и «результат не зависит от порядка ответов» не держит никто |

Итог по мутациям: 6 убито, 2 выжило (M5, M8) → вердикт «не зачтён» по критерию
«выжила хотя бы одна мутация».

### Находки

- **D-5, детерминизм — самое опасное.** Порядок входа ответов не защищён:
  `tests/test_resolve.py::test_attribute_conflict_keeps_first_and_reports` подаёт ответы
  уже в отсортированном порядке (`doc:a`, затем `doc:b`), поэтому «первое значение»
  получается первым и без сортировки. Уникальный тест на порядок,
  `tests/test_resolve.py::test_order_of_extractions_does_not_change_result`, сравнивает
  только `entities.keys()` и `relations` (строки 458–461), а атрибуты, имя, `aliases`,
  `conflicts`, `ambiguous`, `warnings` и `local_map` — нет. Проверка:
  `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_resolve.py` после
  правки строки 338 (`ordered = list(extractions)`) → 47 passed.
- **D-5, порядок вывода.** Сортировки `ambiguous`, `conflicts`, `warnings` (строки 489–491)
  не проверяются: единственный тест с несколькими `ambiguous`
  (`test_same_name_other_type_is_not_merged:268`) сравнивает `sorted(…) == sorted(…)`, то
  есть сам уничтожает порядок; `conflicts` нигде не встречается больше одного элемента;
  `warnings` проверяются только через `any(...)`/фильтр. Проверка: снять строки 489–491 →
  47 passed; зонд фиксирует `ambiguous==sorted: False`.
- **D-2, бутафорский «детерминизм ID».** `test_auto_id_is_deterministic` (строки 207–217)
  вызывает `resolve` дважды на одном и том же входе — для чистой функции это тривиально
  истинно, перестановки входа нет; ожидание — второй вызов той же функции. Плюс
  `assert EntityId.__metadata__` (строка 216) — константа, всегда истина
  (проверка: `& .venv\Scripts\python.exe -c "from agent.models import EntityId; print(bool(EntityId.__metadata__))"` → `True`).
  Формат ADR-0004 (`sha1(имя|тип)[:8]`) не закреплён ни одним литералом.
- **D-3, ожидание из результата.** `test_same_name_other_type_is_not_merged:268` —
  `sorted(result.ambiguous) == sorted(result.entities)`: ожидаемое берётся из того же
  результата. Аналогично (мягче, как проверка свойства) —
  `test_auto_id_is_deterministic:213` и `test_order_of_extractions_does_not_change_result:458`.
  Чистой «ассерт = тот же код» формы (`assert resolve(...) == _auto_id(...)`) в файле нет:
  `normalize_name`, `split_id`, `name_variants` проверяются литералами.
- **D-2, три заведомо истинных ассерта на предупреждения.** Строка 722 ждёт warning с
  префиксом `ambiguous_name`, строка 838 — с префиксом `predicate_`; ни тот ни другой
  код не порождает предупреждений (полный набор: `alias_conflict`, `variant_conflict`,
  `unsupported_type`, `unmatched_canonical`, `name_collision`, `dangling_relation`,
  `ambiguous_endpoint`, `self_relation`). Строка 216 — см. выше. Проверка:
  `Select-String -Path agent\resolve.py -Pattern 'warnings.append'` → 8 вызовов,
  ни одного `ambiguous_name`/`predicate_`.
- **D-1, предупреждения карточки не ассертятся.** `name_collision` (требование карточки
  п. 6), `variant_conflict`, `alias_conflict` — ни одного упоминания в
  `tests/test_resolve.py`. Проверка: `grep -n "name_collision\|variant_conflict\|alias_conflict" tests/test_resolve.py` пуст.
- **D-1, префиксы, участвующие в правилах.** `unmatched_canonical`/`AMBIGUOUS`
  проверяется только для `zone:`; для `cat:`, `ctl:`, `req:` — ни одного теста
  (доказано списком упавших в M2). Это именно тот случай, который ADR-0004/карточка
  запрещают молча принимать за канонический узел.
- **D-1, `Threat` и `Risk`.** Карточка и ADR-0004 п. 5 называют три типа; тест есть
  только для `System` (строка 295). Типы `Threat`/`Risk`/`Requirement`/`Evidence` в файле
  не встречаются ни разу.
- **D-1, инварианты «каждый конец связи есть в `entities`» и «все ID проходят regex» не
  ассертятся.** Формально первое следует из `local_map`, но регрессия «связь указала на
  узел, который не материализовался» не поймается. Поле `alias_index` и
  `ResolvedRelation.chunk_id`/`confidence` не проверяются вовсе.
- **D-2, `test_t36_resolve_survives_paraphrase_names_s1` — не тест resolve.** Зонд по
  файлу: 23 из 23 «пересказов» из словаря `RENAME` (строки 744–768) лежат в
  `data/aliases.yaml` готовыми алиасами (примеры: `SIEM-сервер`:368, `сервер бэкапов`:378,
  `домен-контроллер`:387, `jump host`:405, `зона бэкапа`:417, `веб-модуль системы
  обращений`:324) — то есть проверка «устойчивость к пересказам» сводится к наличию
  строк в таблице данных. Фактические метрики прогона: `entity_f1=1.0, relation_f1=1.0`
  при порогах 0.70/0.60 — запас 0.30/0.40, тест краснеет только при катастрофе. Плюс
  это не юнит-тест: он тянет `agent/build.py`, `agent/extract.py`, `agent/llm/client.py`,
  `agent/settings.py` (все четыре — грязные в этом срезе), `agent/store.py` и
  `eval/metrics.py`; его красный цвет нельзя приписать resolve. Проверка:
  `pytest tests/test_resolve.py -k t36` → 6 s, один тест; зонд с подменой
  `eval.metrics.extraction_scores` печатает 1.0/1.0.
- **D-1, частичная проверка нормализации.** `_QUOTES` содержит `«»„“”"'’\``, в тестах
  есть только `«»` и backtick; `„ “ ” ‘ ’` — 0 вхождений в файл.
- **D-1, `self_relation` покрыт вырожденно** (`dd → derivedFrom → dd`): реальная причина
  warning'а — два разных `local_id`, разрешившихся в один ID, — не проверена.
- **D-12, граница модуля не защищена.** Запрет AGENTS.md «resolve не решает спорные
  случаи без флага `AMBIGUOUS`» не проверяется ни AST-тестом, ни иным механизмом.
- **Расхождение документации с кодом (фиксирую, не правлю).** Карточка `docs/13` п. 8 и
  ADR-0004 п. 6 говорят «концы ищутся в `local_map` по `(chunk_id, local_id)`», а
  `resolve.py:426–437` реализует фолбэк на уровень документа (ADR-0012 п. 3). Источник
  правды — ADR-0012 и код; карточка и ADR-0004 устарели (ADR-0004 до сих пор в статусе
  «предложено» и содержит прямо противоречащий п. 6). Тесты расхождения не выявляют: обе
  ветки покрыты.
- **Не проверено.** Тестовые данные `data/fixtures/llm/extract-v1/S9` — 2 из 6 чанков
  (`charter`, `order-2019`, `safety-instruction`, `support-regulation` в resolve-тестах не
  участвуют). Не проверял мутациями (сверх лимита 8): `NO_HYPHEN_PREFIXES` для `cat:`/`ctl:`,
  длину digest авто-ID, снятие `„“”` из `_QUOTES`, инверсию `subject == target` — по каждой
  выше приведён статический аргумент и команда проверки.

### Дубли и тавтологии (ответ на отдельный вопрос батча)

Дубли, где один и тот же контракт проверяется разными ассертами:

- `test_manifest_name_wins_over_extracted` (171) и `test_alias_resolves_to_manifest_id`
  (181) — буквально один и тот же вход (`extraction("doc:a#c00", [("db", "Database",
  "БД портала")])`), разные ассерты: имя/алиасы против ID/`ambiguous`. Сценарий один,
  теста два.
- `test_longest_alias_prefix_wins` (667) и `test_the_longer_prefix_beats_the_shorter_one`
  (702) — одно и то же правило сортировки алиасов по длине (`resolve.py:188`), один кейс
  на живом `data/aliases.yaml`, второй на синтетическом словаре; у второго второй ассерт
  ещё и пустой (722).
- `test_dangling_relation_is_dropped` (335), `test_relation_to_skipped_entity_is_dangling`
  (369), `test_local_id_from_another_document_still_dangles` (563) — идентичная пара
  ассертов (`relations == []` + `any(startswith("dangling_relation"))`); ветки поиска
  конца связи действительно разные, но под M6 умерли все три одновременно — для проверки
  warning'а это тройное дублирование.
- `test_embedded_id_is_extracted_with_the_type_prefix` (469) и
  `test_id_prefix_must_match_the_declared_type` (496, второй ассерт) — один и тот же
  успешный путь `split_id`.
- `test_alias_lookup_normalizes` (91) частично повторяет `test_normalize_name` (145) через
  другой API.

D-3 (ожидание вычислено тем же кодом, что и результат) подтверждён построчно только в
одном месте: `test_same_name_other_type_is_not_merged:268`. Ещё два — само-сравнение двух
вызовов `resolve` (`test_auto_id_is_deterministic:213`,
`test_order_of_extractions_does_not_change_result:458`): форма законная для проверки
свойства, но именно из-за неё тесты не проверяют значений (см. M8 и D-2 выше).

### Чинить (по риску)

1. Детерминизм, критично: в `test_order_of_extractions_does_not_change_result` сравнивать
   `result.model_dump()` целиком (`entities`, `relations`, `local_map`, `ambiguous`,
   `conflicts`, `warnings`) между `resolve(items)` и `resolve(reversed(items))`, и добавить
   пару ответов в ОБРАТном алфавитном порядке `(document_id, chunk_id)` с конфликтующим
   атрибутом — иначе M8 остаётся невидимой. Команда:
   `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_resolve.py -k order`.
2. Порядок вывода: заменить `sorted(result.ambiguous) == sorted(result.entities)` на точное
   `result.ambiguous == ["asset:auto-…", "asset:auto-…"]`, добавить тест с двумя
   конфликтами и двумя+ предупреждениями, где ожидаются точные отсортированные списки
   (`result.conflicts == [...]`, `result.warnings == [...]`). Убивает M5.
3. Формат авто-ID: в `test_auto_id_is_deterministic` заменить `startswith` и
   self-comparison на литерал, вычисленный независимо от модуля, например
   `"asset:auto-" + hashlib.sha1("неизвестная база|Database".encode()).hexdigest()[:8]`
   (именно нормализованное имя), и убрать `assert EntityId.__metadata__`. Убивает правки
   digest'а и `NO_HYHEN_PREFIXES`.
4. Префиксы правил: параметризовать `test_unknown_zone_is_ambiguous` по типам
   `Zone/DataCategory/Control/Requirement` с ассертами `AMBIGUOUS` +
   `unmatched_canonical:<id>`; добавить авто-ID `cat:`/`ctl:` и ассерт, что дефиса нет
   (`not entity_id.startswith("cat:auto-")`). Закрывает ADR-0004 п. 2 и карточку п. 3–4.
5. Предупреждения карточки: добавить ассерты `name_collision:<имя>:2`
   (`test_same_name_other_type_is_not_merged`), `variant_conflict` и `alias_conflict`;
   удалить или заменить на реальные префиксы ассерты строк 722 и 838 (`ambiguous_name`,
   `predicate_`).
6. `unsupported_type`: расширить `test_unsupported_type_is_skipped` до `System`, `Threat`,
   `Risk` (три экземпляра, точное равенство warning'а, отсутствие в `local_map`).
7. Инварианты как ассерты: добавить сквозной тест на фикстурах S9 —
   `all(r.subject in result.entities and r.object in result.entities for r in
   result.relations)`, `all(ID_PATTERNS[p].match(i) for i in result.entities)`,
   `result.alias_index[("бд портала", "Database")] == "asset:db-pdn-s2"`,
   `relations[0].chunk_id == "doc:registry#c00"`.
8. `self_relation`: добавить кейс `db_portal` и `db_pdn_s2` (разные `local_id`, один
   канонический `asset:db-pdn-s2`) с ассертом `self_relation` и пустых `relations`.
9. `test_t36_resolve_survives_paraphrase_names_s1`: перенести в пакет U-14/сквозных
   (файл `test_build.py` или `test_scenario_s1.py`) либо оставить, но (а) добавить
   2–3 пересказа, которых НЕТ в `data/aliases.yaml`, и считать, что они дают `AMBIGUOUS`,
   (б) поднять порог до фактически измеряемого `>= 0.95`, иначе ассерт не краснеет ни при
   какой разумной деградации. Команда: `pytest tests/test_resolve.py -k t36 -q`.
10. Косметика: `test_different_names_get_different_auto_ids` — ассертить сами ID
    (два разных `asset:auto-…`), а не только `len(entities) == 2`; в
    `test_unknown_name_with_parentheses_stays_auto` заменить `!= ["zone:dmz"]` на точное
    сравнение; в `test_normalize_name` добавить `„ПДн“`, `"ПДн"`, `’ПДн’`;
    `test_relations_are_mapped_to_canonical_ids` — проверять `chunk_id` и `confidence`.
11. Документация (вне тестов): снять противоречие — ADR-0012 п. 3 отменяет ADR-0004 п. 6,
    но ADR-0004 и `docs/13` п. 8 по-прежнему утверждают чистый чанковый ключ; править
    источник правды, а не тесты.
