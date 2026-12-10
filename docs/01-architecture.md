# 01. Архитектура и контракты стадий

## Поток

```
data/scenarios/<S>/  ──► [1] ingest ──► Document[], Chunk[]
                                          │
                                          ▼
                                   [2] extract (LLM)
                                          │  ExtractionResult (JSON Schema)
                                          ▼
                                   [3] resolve
                                          │  canonical entities + aliases
                                          ▼
                                   [4] graph
                                          │  TTL: entities, Statement(provenance)
                                          ▼
                                   [5] validate (SHACL) ──► quarantine
                                          │
                                          ▼
                                   [6] assess (rules → SPARQL)
                                          │  Finding[], coverage
                                          ▼
                                   [7] explain (LLM + citation check)
                                          │  Explanation(claims[+ids])
                                          ▼
                                   [8] ui / api / report
```

Общий шум `data/noise/` подмешивается на стадии `[1] ingest` во все сценарии
(`docs/06-scenarios.md` §Шум): он не описывает контур и служит проверкой, что
экстрактор не тянет в граф всё подряд.

## Стадии и контракты

### [1] ingest

**Вход:** каталог сценария (`manifest.yaml` + документы).
**Выход:** `Document` и `Chunk`.

```python
class Document(BaseModel):
    id: str                 # doc:policy2025
    path: str
    kind: Literal["registry","architecture","policy","config","evidence","noise"]
    date: date | None
    text: str
    meta: dict[str, str]

class Chunk(BaseModel):
    id: str                 # doc:policy2025#c03
    doc_id: str
    text: str
    span: tuple[int, int]
    page: int | None
```

**Правила:** не интерпретировать; сохранять смещения; формат MVP — `.md`, `.txt`,
`.csv`, `.docx`; PDF — опционально.

### [2] extract (единственное место, где LLM читает текст)

**Вход:** `Chunk` + `schemas/extraction.schema.json` (v2) + версия промпта.
**Выход:** `ExtractionResult` (см. `03-data-contracts.md`).

**Правила:**
- ответ валидируется схемой; ошибка → 1 retry с текстом ошибки → при повторной
  ошибке `ExtractionError`, чанк в карантин;
- затем ответ проходит приёмку по онтологии (`agent/admission.py`): нарушение
  словаря (статус вне четырёх, предикат вне 12, JSON) — отказ чанка после
  повтора; несовместимые концы связи или отсутствие обязательной связи узла —
  повтор, а затем отбраковка строки со счётчиком в паспорте прогона. Разбор —
  `docs/adr/0013-extract-admission.md`;
- каждая сущность и связь обязана иметь `source.quote` — дословный фрагмент;
- модель, промпт и `temperature` пишутся в метаданные результата;
- кэш: ключ `sha256(chunk.text + model + prompt_version)`.

### [3] resolve

**Вход:** все `ExtractionResult` корпуса.
**Выход:** канонические ID + таблица `alias → id`.
**Правила:** нормализация имени, сравнение по типу, ручные алиасы из
`data/aliases.yaml`. Канонический ID, записанный в самом имени
(«Веб-сервер nginx (`asset:nginx-s2`)»), приоритетнее алиасов; алиас может быть
частью имени — пояснением в скобках или началом строки. Связь, конец которой
объявлен в соседнем чанке того же документа, — не висячая.
Конфликт без уверенного решения → `AMBIGUOUS`, сущность не участвует в оценке,
но попадает в отчёт как «требует проверки» (`docs/adr/0012`).

### [4] graph

**Вход:** канонические сущности + связи.
**Выход:** тройки в store; каждая связь реифицируется в `Statement` с
`validFrom`, `recordedAt`, `assertedBy`, `confidence`, `quote`.

**Правила:** граф — единственный источник правды для оценки; материализация
не идёт через LLM. Значение с пробелом (обычно это цитата) пишется литералом,
а не IRI; субъект или предикат с пробелом — ошибка сборки (ADR-0011).

### [5] validate (SHACL)

**Вход:** граф.
**Выход:** отчёт валидации.
**Правила:** `sh:Violation` → сущность в карантин, оценка по ней не считается;
`sh:Warning` → попадает в отчёт как риск качества данных. Оценка идёт по графу
без карантинных узлов; прогон недействителен при карантине > 20% активов
(`docs/adr/0004-build-contracts.md`). Формы гоняются с онтологией отдельным
графом — иначе подклассы не попадают под `sh:targetClass`; вывод ограничен
`rdfs:subClassOf`, `domain`/`range` типы не достраивают
(`docs/adr/0005-shacl-validation.md`, п. 5).

### [6] assess

**Вход:** граф + `rules/*.yaml`.
**Выход:** `Finding[]`, `coverage`, `checklist` (требование × актив × статус).

**Правила:** никаких обращений к LLM и текстам; только SPARQL; детерминированный
порядок; каждое `Finding` несёт `justifiedBy` (узлы/утверждения).

### [7] explain

**Вход:** `Finding` + подграф (≤ 40 троек) + рубрика.
**Выход:** `Explanation`:

```python
class Claim(BaseModel):
    text: str
    cites: list[str]        # ID узлов/утверждений

class Explanation(BaseModel):
    finding_id: str
    summary: str
    claims: list[Claim]
    dropped: list[str]      # предложения, выброшенные проверкой
```

**Постпроверка:** предложение без `cites` или с ID вне подграфа — выбрасывается.
Доля выброшенных пишется в метрики (`unsupported_claim_rate`). Что попадает в
подграф и что считается допустимой ссылкой — `docs/adr/0006-explain-evidence.md`.

### [8] ui

Streamlit: граф, список находок, панель «почему», трассировка до цитаты,
переключатель сценария. Никакой бизнес-логики.

### evalb. Ветка A — `eval/baselines` (рядом с конвейером, не в нём)

**Вход:** корпус сценария + каталог правил.
**Выход:** находки и паспорт прогона; метрики считает тот же `eval.harness`.

**Правила:** один запрос на сценарий, весь корпус и полная рубрика; ссылки — на
фрагменты документов и проверяются на существование; ответ валидируется схемой,
ошибка — один повтор, затем отказ. Графа, извлечения и объяснений здесь нет,
поэтому `entity_f1`, `relation_f1`, `source_acc`, `trace_depth` — «не
определено». Контракт и обоснования — `docs/adr/0010-llm-only-baseline.md`.

## Отказы и деградация

| Отказ | Поведение |
|---|---|
| LLM недоступна | локальный провайдер → кэш → остановка с понятной ошибкой |
| Невалидный JSON | 1 retry, затем карантин чанка |
| Пара типов связи вне `domain`/`range` | 1 retry, затем отбраковка строки, счётчик в паспорт |
| SHACL violation | граф не оценивается, отчёт о нарушении |
| Нет доказательства | статус `unconfirmed`, находка `medium`, не «выполнено» |
| Противоречие в документах | `AMBIGUOUS` + отдельная находка `contradiction` |
| Ветка A: ответ не прошёл схему дважды | `BaselineError`, прогон не записывается |

## Детерминизм

Фиксируются: версия модели, версия промпта, `temperature`, версия правил, версия
онтологии, хэш корпуса. Прогон без хэша не считается воспроизводимым. Состав
паспорта прогона и формат `run_id` — `docs/13-build-plan.md`, U-15.

## Каталоги

```
agent/models.py     agent/settings.py  agent/runmeta.py
agent/ingest.py     agent/extract.py   agent/resolve.py
agent/graph.py      agent/store.py     agent/validate.py
agent/assess.py     agent/explain.py   agent/build.py
agent/llm/client.py agent/llm/cache.py
rules/compile.py    ontology/          schemas/
eval/harness.py     eval/metrics.py    eval/dataset.py
eval/baselines/llm_only.py
```

Состав юнитов и порядок сборки — `docs/13-build-plan.md`.
