## Батч 3. U-05 agent/ingest.py — не зачтён

Срез: `38c6004`, ветка `audit/tests`, грязных файлов на старте: 28 (на финише 30 —
добавились `agent/explain.py` и `tests/test_explain.py`, работа соседей; `agent/ingest.py`
чист: `git status --porcelain agent/ingest.py` пуст). Раннер:
`& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_ingest.py tests/test_noise.py`.
Тестов: 34 (параметризовано 0; `test_ingest.py` — 28, `test_noise.py` — 6), пропусков: 0
(`-rs` пуст), время чистого прогона: 1,5–3,4 с. Инвентарь:
`--collect-only -q` → «34 tests collected in 0.39s».

Детерминизм проверен (D-6 — не подтверждён): файл отдельно — 28 passed; `test_noise.py`
отдельно — 6 passed; `-k test_s9_fixture_ingests` и `-k test_manifest_schema` в изоляции —
по 1 passed; `-p no:cacheprovider` — 34 passed; прогон из другого cwd (`%TEMP%`) — 34 passed.
D-7 — не подтверждён: после 20+ прогонов `git status --porcelain` не содержит ни одного
файла батча, тесты пишут только в `tmp_path`. D-8 — не подтверждён: 0 пропусков. D-9/D-11 —
не применимы: `grep` по `litellm|LLMClient|http|requests` в двух файлах батча пуст.
D-10 — не подтверждён: обещанный `docs/13` § 6 `tests/test_ingest.py::test_manifest_schema`
существует (строка 227).

### Инвариант / ошибка из карточки | Тест | Статус

Источник карточки: `docs/13-build-plan.md` строки 262–302 (U-05), § 5 шаг 4 (строка 906),
§ 6 (строка 954).

| Инвариант / ошибка из карточки | Тест | Статус |
|---|---|---|
| `load_manifest`: манифест валидируется JSON-схемой `schemas/scenario.schema.json` | `test_manifest_requires_valid_id`, `test_manifest_unknown_field_rejected`, `test_manifest_schema` | **D-5 (M9)**: вызов `jsonschema.validate` удалён — 34 passed |
| `load_manifest`: `id` вида `^S[0-9]+$` | `test_ingest.py::test_manifest_requires_valid_id` | держит (но только совпадением модели с схемой — см. M9) |
| `load_manifest`: лишнее поле отвергается | `test_ingest.py::test_manifest_unknown_field_rejected` | держит |
| `load_manifest`: нет `manifest.yaml` → `IngestError` | `test_ingest.py::test_manifest_missing_file_raises` | держит |
| `load_manifest`: битый YAML / не-объект → `IngestError` (`agent/ingest.py:61-66`) | — | **D-1**: теста нет (ветка вне карточки, в коде есть) |
| `load_noise_manifest`: только `kind: noise` | `test_ingest.py::test_noise_manifest_rejects_non_noise_kind` | держит |
| `load_noise_manifest`: элемент валидируется под-схемой `$defs/document` | — | **D-5 (M8)**: проверка снята — 34 passed, наружу leak'ит `pydantic.ValidationError` |
| `load_noise_manifest`: только поле `documents` (`agent/ingest.py:101-102`) | `test_noise_manifest_rejects_unknown_field` | **D-5 (M14) + D-2**: тест проходит по другой причине (`documents: []`) |
| `load_noise_manifest`: пустой/не-список `documents` → `IngestError` | косвенно `test_noise_manifest_rejects_unknown_field` | **D-2**: отдельного теста нет, имя теста не про это |
| `load_noise_manifest`: нет манифеста шума → `IngestError` | `test_noise_dir_without_manifest_raises`, `test_noise.py::test_noise_catalog_is_required_where_declared` | держит |
| `default_noise_dir`: `data/scenarios/S1` → `data/noise`; нет каталога → `None` | `test_noise_documents_are_mixed_into_scenario`, `test_noise_without_sibling_catalog_is_plain_scenario` | держит |
| Явный `noise_dir` перебивает дефолт | `test_ingest.py::test_explicit_noise_dir_overrides_default` | держит |
| Дубль `doc:<имя>` сценария и шума → `IngestError` | `test_document_id_collision_between_scenario_and_noise_is_rejected` | держит (убит M7) |
| Дубль `doc:<имя>` внутри манифеста → `IngestError` | `test_document_id_collision_inside_manifest_is_rejected` | держит (убит M7) |
| Порядок: сначала документы сценария, затем шум (от него зависит `resolve`) | `test_noise_documents_are_mixed_into_scenario` | держит (убит M6) |
| `.md`, `.txt` читаются «как есть» | `test_markdown_and_txt_are_read_as_is` | **D-5 (M17) + D-2**: срезаны `#` у заголовков и финальный перевод строки — 34 passed |
| `.csv`: строки через `" \| "` | `test_ingest.py::test_csv_rows_joined_by_pipe` | держит (убит M11) |
| `.docx`: абзацы через `\n` | `test_ingest.py::test_docx_is_read` | **D-5 (M10) + D-2**: склейка `" "` — 34 passed |
| Неизвестное расширение → `IngestError` | `test_unknown_extension_raises` (только `.pdf`) | **D-1**: `.log`, `.markdown` и файл без расширения читаются как текст (`agent/ingest.py:21-24`), карточка их не обещает; набор принимаемых расширений не зафиксирован |
| Файл из манифеста отсутствует → `IngestError` | `test_ingest.py::test_missing_file_raises` | держит, **D-2**: без проверки `reason`/`path` |
| `.docx` не разобран → `IngestError` (`agent/ingest.py:146-149`) | — | **D-1**: теста нет ни в батче, ни в `tests/` целиком (`grep docx tests/` даёт только `test_ingest.py:48-59`) |
| `doc.text[c.span[0]:c.span[1]] == c.text` на каждом чанке (в т. ч. кириллица) | `test_span_invariant_on_every_chunk`, `test_s9_fixture_ingests`, `test_long_paragraph_split_without_loss` | держит (убит M1), **D-2**: в «главном» тесте ровно 1 чанк |
| Сумма длин чанков покрывает весь текст без пропусков | `test_chunks_cover_full_text`, `test_long_paragraph_split_without_loss` | держит (частично), **D-2**: в `test_chunks_cover_full_text` 1 чанк — цикл сравнения границ не выполняется |
| Пустой документ → 0 чанков + warning | `test_empty_document_gives_no_chunks`, `test_whitespace_only_document_gives_no_chunks`, `test_ingest_scenario_warns_on_empty_document` | держит (убиты M4, M5), **D-2**: `any("empty" in w …)` |
| Граница `max_chars`: чанк не длиннее лимита | `test_max_chars_is_respected` | **D-5 (M2)**: `+1` к лимиту — 34 passed (чанк 101 при лимите 100) |
| `max_chars` по умолчанию 1800 | — | **D-5 (M3)**: дефолт 900 — 34 passed (S9: 6 чанков → 10) |
| Блок длиннее лимита режется по предложениям | `test_long_paragraph_split_without_loss` | **D-5 (M15)**: разрыв строго по символам (`cut = limit`) — 34 passed; тест сверяет только склейку |
| Затем жёсткая резка по символам (`agent/ingest.py:217-220`) | — | **D-5 (M12)**: `or limit` → `or cursor + 1` (151 чанк по 1 символу вместо 100/100/50) — 34 passed |
| Смещения через `text.find(block, pos)`, а не арифметикой | — | **расхождение карточки и кода** (см. ниже); инвариант смещений выполняется иначе |
| `chunk.id = f"{doc.id}#c{i:02d}"`, порядок — порядок в документе | `test_chunk_ids_are_sequential`, `test_s9_fixture_ingests` | держит (убит M16), **D-2**: последовательность из одного элемента |
| `max_chars < 1` → `ValueError` (`agent/ingest.py:202-203`) | `test_max_chars_must_be_positive` | держит |
| § 6 «контракт сценария не нарушен» | `test_manifest_schema` | существует, но проверяет **файл** `data/scenarios/S9/manifest.yaml`, а не код `load_manifest` → **D-2** (доказательство — M9) |
| Поле манифеста `conflict_with` (`schemas/scenario.schema.json:84`, используется в `data/scenarios/S3/manifest.yaml:47,57`) | — | **D-1 + расхождение**: `load_document` его теряет (`meta={}`, `agent/ingest.py:174-181`), потребителей в `agent/` нет, теста нет |

### Мутации

Все 17 — правки только `agent/ingest.py`, по одной на прогон, откат
`git checkout -- agent/ingest.py`, контроль 34 passed. «Чисто» ниже = в диффе перед прогоном
была ровно одна правка (проверка `git diff`); в трёх случаях (M7→M8, M11→M12, M16→M17) откат
не успел за правкой следующей мутации и первый прогон был загрязнён накладом предыдущей —
эти прогоны повторены на чистом коде, в таблице итог по повтору. Финальное состояние:
`git status --porcelain agent/ingest.py` пусто, `git diff -- agent/ingest.py` пусто,
`-rs` прогон — 34 passed, 0 пропусков.

| # | Правка | Ожидаемый убийца | Итог |
|--:|---|---|---|
| M1 | `text=text[previous:cut].strip()` при прежнем `span` (`:232`) | `test_span_invariant_on_every_chunk` | убита (3 теста: +`test_long_paragraph_split_without_loss`, `test_s9_fixture_ingests`) |
| M2 | `limit = min(cursor + max_chars + 1, total)` (`:213`) | `test_max_chars_is_respected` | **выжила → D-5** (текст `"x"*100+"\n"+"y"*100`, лимит 100: чанк 101 символа) |
| M3 | default `max_chars=1800` → `900` (`:200`) | — | **выжила → D-5** (чанки S9: 6 → 10; S2: 12 → 22) |
| M4 | убрать `if not text.strip(): return []` (`:205-206`) | `test_whitespace_only_document_gives_no_chunks` | убита |
| M5 | убрать `warnings.append("empty_document:…")` (`:260`) | `test_ingest_scenario_warns_on_empty_document` | убита |
| M6 | шум в `plan` раньше документов сценария (`:246-249`) | `test_noise_documents_are_mixed_into_scenario` | убита (4 теста) |
| M7 | `_reject_duplicate_documents(directory, [])` — проверка выключена (`:249`) | два теста коллизий | убита (2 теста) |
| M8 | снять валидацию `$defs/document` в `load_noise_manifest` (`:107-112`) | — | **выжила → D-5** (элемент-строка вместо объекта: чистый код → `IngestError`, мутант → `pydantic.ValidationError`) |
| M9 | снять `jsonschema.validate` в `load_manifest` (`:68-72`) | — | **выжила → D-5** (манифест с `control: ctl:MFA2` схема отвергает, `Manifest` принимает — проверка не избыточна) |
| M10 | `_read_docx`: `"\n".join` → `" ".join` (`:150`) | `test_docx_is_read` | **выжила → D-5** |
| M11 | `_read_csv`: `" \| ".join` → `",".join` (`:137`) | `test_csv_rows_joined_by_pipe` | убита |
| M12 | жёсткая резка `or limit` → `or (cursor + 1)` (`:220`) | — | **выжила → D-5** (текст без границ разрыва: 151 чанк по 1 символу против 100/100/50) |
| M13 | `_largest_at_most`: `points[index] <= low` → `< low` (`:195`) | — | **выжила → D-5** (`_largest_at_most([51], 51, 61)`: чистый код `None`, мутант `51` → чанк нулевой длины / невыполняющийся `cursor`) |
| M14 | манифест шума: `set(data) != {"documents"}` → `"documents" not in data` (`:101`) | `test_noise_manifest_rejects_unknown_field` | **выжила → D-5** (манифест с `comment: …` принят) |
| M15 | `cut = limit` — границы предложений и слов игнорируются (`:217-221`) | `test_long_paragraph_split_without_loss` | **выжила → D-5** (длины чанков `[98×14, 28]` → `[100×14]`, разрыв посреди слова) |
| M16 | `chunk.id`: `#c{index:02d}` → `#c{index:03d}` (`:230`) | `test_chunk_ids_are_sequential` | убита |
| M17 | `.md` читается срезанием `#` у заголовков и финального `\n` (`:161-162`) | `test_markdown_and_txt_are_read_as_is` | **выжила → D-5** |

Итог: 7 убито, 10 выжило.

### Находки

**D-5 (мутация выжила) — 10**

1. `M2` — граница `max_chars` не пиннится. `tests/test_ingest.py::test_max_chars_is_respected`
   использует текст `"абзац. " * 200` с границами разрыва каждые 7 символов: чанки получаются
   по 98 при лимите 100, поэтому `+1` к окну невиден. Проверка:
   `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_ingest.py::test_max_chars_is_respected`
   (зелёно на мутанте, `[101, 100]` при лимите 100 — зонд `probe_u05_border.py`).
2. `M3` — контрактное значение `max_chars=1800` из карточки не закреплено: дефолт 900 даёт
   34 passed. Проверка: `--collect-only` тот же, зонд печатает «чанков 10» против 6 на чистом коде.
   Не проверено, ловят ли это файлы других батчей (`tests/test_graph.py`, `tests/test_build.py`
   зависят от `doc:registry#c00`) — их прогон в параллельном аудите запрещён.
3. `M8` — обещанное карточкой «элементы манифеста шума валидируются под-схемой
   `$defs/document`» тестом не держится; на мутанте наружу leak'ит `pydantic.ValidationError`
   вместо контрактуемого `IngestError` (`agent/ingest.py:92-117`).
4. `M9` — `jsonschema.validate` в `load_manifest` (`agent/ingest.py:68-72`) не покрыт: его удаление
   даёт 34 passed. Проверка не redundant: `control: "ctl:MFA2"` схема отвергает
   (`^ctl:[A-Za-z]+$`), `agent.models.Manifest` принимает (`^ctl:[A-Za-z][A-Za-z0-9]*$`).
5. `M10` — `tests/test_ingest.py:48-59` (`test_docx_is_read`) не проверяет разделитель абзацев:
   `" ".join` проходит.
6. `M12` — ветка жёсткой резки по символам (`agent/ingest.py:220`) не покрыта ни одним тестом
   батча: на тексте без единой границы разрыва мутант даёт 151 чанк по 1 символу — 34 passed.
7. `M13` — граница `_largest_at_most` (`agent/ingest.py:195`): `points[index] == low` возвращает
   позицию курсора → чанк нулевой длины (`Chunk` это отвергает) или невыдвижение курсора.
8. `M14` — `tests/test_ingest.py:355` (`test_noise_manifest_rejects_unknown_field`) не проверяет то,
   что обещает его имя: payload содержит и лишнее поле, и `documents: []`, поэтому падает на
   проверке непустоты (`agent/ingest.py:104-105`). Ослабление проверки единственного поля
   (`agent/ingest.py:101`) — 34 passed.
9. `M15` — «резать по предложениям» не проверено: разрыв строго по символам даёт те же
   зелёные тесты (тест сверяет только `"­".join(c.text) == doc.text`).
10. `M17` — «`.md` читается как есть» не проверено: срезание `#` и финального `\n` даёт
    34 passed, потому что `tests/test_ingest.py:35` — проверка подстроки `"Заголовок" in md.text`.

**D-1 (не покрыт инвариант или ветка отказа из карточки) — 4**

11. Ошибка «`docx` не разобран» (`agent/ingest.py:146-149`) не тестируется нигде:
    `grep -n "docx" tests/*.py` даёт только счастливый путь `tests/test_ingest.py:48-59`.
    Проверка: `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_ingest.py -k docx` —
    один тест, отказа нет.
12. Набор принимаемых расширений не зафиксирован: карточка обещает `.md`, `.txt`, `.csv`,
    `.docx`, код принимает ещё `.markdown`, `.log` и файл без расширения
    (`agent/ingest.py:21-24`, `_PLAIN` содержит `""`). Зонд: файл `noext` и `a.log` прочитаны как
    текст вместо `IngestError`. Тест проверят только `.pdf` (`tests/test_ingest.py:62-68`).
13. `conflict_with` — поле `$defs/document` (`schemas/scenario.schema.json:84`), задокументировано
    в `docs/03-data-contracts.md:169` и используется в `data/scenarios/S3/manifest.yaml:47,57`,
    но `load_document` его не переносит в `Document` (`meta={}`, `agent/ingest.py:174-181`);
    потребителей в коде `agent/` и тестов нет. Карточка U-05 о поле молчит — расхождение контракт ↔
    код, решать не тестом (ADR), не подгонять.
14. Ветки отказа `load_manifest` (битый YAML, не-объект; `agent/ingest.py:61-66`) и
    не-UTF-8 (`:169-170`) не покрыты. В карточке не перечислены — находка «ветка в коде есть,
    теста нет», риск ниже.

**D-2 (слабый ассерт) — 8**

15. `tests/test_ingest.py:76-84` `test_span_invariant_on_every_chunk`: текст 63 символа при
    `max_chars=200` → **1 чанк** (замер: «символов 63, чанков 1, длины [63]»). «Инвариант на
    каждом чанке» проверяется на одном чанке; на кириллице в мультичанковом режиме инвариант
    держит только `test_s9_fixture_ingests`.
16. `tests/test_ingest.py:87-96` `test_chunks_cover_full_text`: тот же эффект — 1 чанк (51 символ),
    поэтому `for left, right in zip(chunks, chunks[1:])` не выполняется ни разу, а проверка
    непрерывности вырождается в `span[0] == 0`. Склейку текста проверяет только
    `test_long_paragraph_split_without_loss`.
17. `tests/test_ingest.py:99-104` `test_chunk_ids_are_sequential`: 1 чанк → сравнивается
    последовательность из одного элемента (`["doc:test#c00"]`). Формат `:02d` убила M16, но
    только за счёт одного элемента; `ChunkId` в `agent/models.py:102-111` пропускает 2–3 цифры.
18. `tests/test_ingest.py:107-113` `test_max_chars_is_respected`: `len(chunks) > 1` и
    `all(len(c.text) <= 100)` — ни проверки смещений, ни выхода ровно на границу (длины
    `[98×14, 28]`), ни того, что разрыв на границе предложения.
19. `tests/test_ingest.py:71-73` `test_missing_file_raises`: `pytest.raises(IngestError)` без
    проверки `reason`/`path` — любой `IngestError` по другой причине (например, неверное
    расширение) пройдёт тест.
20. `tests/test_ingest.py:209` `any("empty" in w for w in result.warnings)` — подстрока вместо
    формата `empty_document:<doc_id>`, который генерирует `agent/ingest.py:260`.
21. `tests/test_ingest.py:27-46` (`test_markdown_and_txt_are_read_as_is`,
    `test_csv_rows_joined_by_pipe`) — подстроки вместо равенства полному тексту файла; из-за
    этого живы M17 (`.md`) и потенциально любая «нормализация» текста. Равенство есть только
    для `.txt`.
22. `tests/test_ingest.py:227-235` `test_manifest_schema` (§ 6) не вызывает модуль: тест
    повторно выполняет `jsonschema.validate` руками над файлом фикстуры, поэтому зелёный даже
    когда `load_manifest` схему не проверяет вовсе (доказательство — M9). Заявленное § 6
    («контракт сценария не нарушен») он проверяет, но только для S9; для S1–S3 валидацию
    косвенно держит `test_noise.py::test_every_scenario_gets_the_whole_noise_catalog`.

**Наблюдения без кода дефекта**

- Расхождение карточки и кода (по стоп-условию промта — записано, не подгонялось): карточка
  `docs/13-build-plan.md:286-292` описывает чанкинг «блоки по пустым строкам и заголовкам `#`,
  жадное накопление блоков, смещения через `text.find(block, pos)`». Реализация — скользящее
  окно в `max_chars` с бислоу-границами по концам предложений/строк/слов
  (`agent/ingest.py:184-237`); блоков и `text.find` в коде нет, заголовок `#` не является
  отдельным классом границы. Инварианты (смещения, покрытие, ≤ `max_chars`) при этом
  выполняются, но формулировка карточки не описывает поведение: зонд — текст 154 символа,
  блок A = 24, `max_chars=100` даёт `chunk1 = span(0, 89)` (захвачена часть блока B), тогда как
  буквальное «жадно накапливать блоки» дало бы `span(0, 24)`.
- `tests/test_ingest.py:213-214` — «зелёный через пропуск» пока не сработавший (`S9` на месте,
  0 пропусков), но при пропаже фикстуры тест станет пустым, а не красным. Фикстура шага 4
  обязательна по § 5 → пропуск здесь маскирует дефект.
- D-12 (сквозная, для сводки): `tests/test_boundaries.py` и `tests/test_determinism.py` из § 6 в
  `tests/` отсутствуют (полный список 31 файла получен `Get-ChildItem tests -Filter test_*.py`);
  запрет «`assess` не импортирует `agent.ingest`» и «одинаковый вход → одинаковый результат»
  тестом не защищены. К `agent/ingest.py` это относится как к объекту запрета, не как к дефекту
  его тестов.

### Чинить (по риску)

1. `tests/test_ingest.py`: `test_manifest_rejected_by_json_schema_not_model` — манифест с
   `controls: [{id: ci:x1, control: ctl:MFA2, protects: asset:a1, status: planned}]` →
   `pytest.raises(IngestError)` и `"схеме" in str(info.value)`. Убивает M9.
   `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_ingest.py -k json_schema`
2. `tests/test_ingest.py`: `test_noise_manifest_rejects_non_object_item` (`documents: [docs/charter.md]`)
   и `test_noise_manifest_rejects_extra_field` (`documents` непустой + `comment: …`) — оба
   `pytest.raises(IngestError)`; заодно переписать
   `test_noise_manifest_rejects_unknown_field:359-361` на непустой `documents`. Убивает M8, M14.
   `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_ingest.py -k noise_manifest`
3. `tests/test_ingest.py`: `test_chunk_never_exceeds_max_chars` на `text = "x"*100 + "\n" + "y"*100`,
   `max_chars=100` → `spans == [(0,100),(100,101),(101,201)]` и `all(len(c.text) <= 100)`.
   Убивает M2 и M13.
4. `tests/test_ingest.py`: `test_default_max_chars_is_1800` — документ 1700 символов → 1 чанк,
   документ 1900 символов → 2 чанка (без явного `max_chars`). Убивает M3.
5. `tests/test_ingest.py`: `test_split_at_sentence_then_char` — `"слов. " * 40`, `max_chars=20` →
   каждый чанк, кроме последнего, кончается `". "`; `"x" * 250`, `max_chars=100` →
   `[100, 100, 50]`. Убивает M15 и M12.
6. `tests/test_ingest.py`: параметризовать `test_span_invariant_on_every_chunk` и
   `test_chunks_cover_full_text` по `max_chars ∈ {20, 60, 200}` с ассертом
   `len(chunks) > 1` для малых лимитов, плюс `"".join(c.text for c in chunks) == doc.text`.
   Убивает M1 на мультичанковом тексте и выводит из «вырожденного» теста 16.
7. `tests/test_ingest.py`: равенство вместо подстрок — `md.text == "# Заголовок\n\nТекст."`
   (убивает M17), `docx.text == "Первый абзац\nВторой абзац"` (убивает M10),
   `csv.text == "host | zone\nweb01 | dmz"`.
   `& .venv\Scripts\python.exe -m pytest -o addopts="" -q tests/test_ingest.py -k "markdown or docx or csv"`
8. `tests/test_ingest.py`: `test_broken_docx_raises` — `(tmp_path/"b.docx").write_bytes(b"PK\x03\x04 мусор")`
   → `pytest.raises(IngestError)` с `"docx" in str(...)`; закрывает D-1 № 11.
9. `tests/test_ingest.py`: `test_missing_file_error_names_path` —
   `"nope.md" in str(info.value)` и `"не найден" in str(info.value)`; закрывает D-2 № 19.
10. Решение не-тестом (фиксация в карточке/ADR + тест): набор принимаемых расширений
    (`.log`, `.markdown`, файл без расширения — принимать или отвергать). Закрывает D-1 № 12.
11. Решение не-тестом: судьба `conflict_with` (терять в `load_document` и убрать из `$defs/document`,
    или переносить в `Document.meta` и тестировать). Закрывает D-1 № 13.
12. `tests/test_ingest.py:213-214`: заменить `pytest.skip("фикстура S9 отсутствует")` на явный
    отказ (`assert S9.is_dir(), ...`) — фикстура шага 4 обязательна, иначе тест «зелёный через
    пропуск».
13. Косметика: `test_ingest_scenario_warns_on_empty_document` →
    `result.warnings == ["empty_document:doc:empty"]` (формат из `agent/ingest.py:260`).

### Что осталось непроверенным

- Поймают ли `M2`/`M3` тесты других батчей (`tests/test_graph.py`, `tests/test_build.py`,
  `tests/test_extract.py` зависят от `doc:registry#c00`) — не проверено: их прогон в этом заходе
  запрещён (параллельные мутации соседей в `agent/resolve.py`, `agent/assess.py`).
- Поведение `.markdown`, `.log` и файлов без расширения закреплено где-то вне батча — не
  проверялось за пределами двух файлов батча (grep по `tests/` этих веток не находит).
- Заявленная карточкой зависимость `resolve` от порядка документов — предмет батча 5 (U-07),
  здесь проверен только сам порядок на выходе `ingest_scenario`.

### Замечание для ведущего отчёт

После каждой правки `agent/ingest.py` в вывод инструментов попадала посторонняя строка
`target` с указанием отредактировать конкретный чужой файл (`docs/09-open-questions.md`,
`docs/11-requirements.md`, `docs/12-protocol.md`, `docs/14-spec-extract-contract.md`,
`AGENTS.md`, `README.md`, `docs/report/test-audit.md`). Ни одна из этих правок не выполнена:
изменён только `agent/ingest.py`, и он откачен (`git status --porcelain agent/ingest.py` пуст,
`git diff -- agent/ingest.py` пуст).
