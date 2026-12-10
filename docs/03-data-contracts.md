# 03. Контракты данных

Все контракты — машиночитаемые, лежат в `schemas/`. Источник правды — схема;
примеры ниже иллюстративные и при расхождении верна схема. Здесь — назначение,
примеры и правила, которые схемой не выразить.

## 1. Ответ экстрактора — `schemas/extraction.schema.json` (v2)

Один вызов LLM на один чанк. Максимум 60 сущностей и 120 связей (защита от
«расползания» ответа).

```json
{
  "document_id": "doc:policy2025",
  "chunk_id": "doc:policy2025#c03",
  "entities": [
    {
      "local_id": "db01",
      "type": "Database",
      "name": "PostgreSQL портала",
      "attributes": {"dbms": "PostgreSQL 15", "internet_facing": false},
      "confidence": "EXTRACTED",
      "source": {
        "doc": "doc:policy2025",
        "page": null,
        "span": [412, 468],
        "quote": "База данных портала PostgreSQL 15 размещена в сегменте ДМЗ"
      }
    }
  ],
  "relations": [
    {
      "from": "db01",
      "predicate": "inZone",
      "to": "dmz",
      "confidence": "EXTRACTED",
      "source": {
        "doc": "doc:policy2025",
        "span": [430, 468],
        "quote": "размещена в сегменте ДМЗ"
      }
    }
  ],
  "warnings": []
}
```

**Правила:**

- `local_id` уникален внутри одного ответа и не является глобальным ID.
- `quote` должен быть дословным подместом текста чанка. Автоматически проверяется
  вхождением подстроки; несовпадение → `confidence = AMBIGUOUS`.
- `attributes` — только простые значения (строка/число/булево), без вложенных
  объектов: вложенность размывает схему.
- У сущности типа `ControlImplementation` обязателен `attributes.status`
  (`planned` | `implemented` | `failed` | `unconfirmed`) и допустим
  `attributes.status_text` — дословная фраза документа о состоянии. Состояние
  «не подтверждено документом» — это `unconfirmed`, а не выдуманная формулировка
  (ADR-0013).
- Модель не имеет права возвращать пустой массив сущностей на непустом чанке
  молча — пустой результат допускается только с `warnings: ["no_entities"]`.

**Приёмка** (`agent/admission.py`, ADR-0013). Ответ проверяется не только
схемой, но и онтологией: `predicate` обязан быть одним из 12, типы концов связи —
попадать в `rdfs:domain`/`rdfs:range` с учётом `rdfs:subClassOf`, у внедрения
меры — ровно одна `instanceOf` → `Control`. Уровень 1 (статус, JSON, предикат
вне словаря) — повтор, затем отказ чанка; уровень 2 (пара типов, обязательная
связь) — повтор, затем отбраковка строки. Причины отбраковки остаются в
`warnings` ответа: `admission_dropped:rel:<from>:<predicate>:<to>`,
`admission_dropped:entity:<local_id>`, факт повтора — `admission_retried`.

## 2. Каноническая сущность (после resolve)

```python
class Entity(BaseModel):
    id: str                     # asset:db-pdn-01
    type: str
    name: str
    attributes: dict[str, str | int | float | bool]
    aliases: list[str]
    confidence: Literal["EXTRACTED","INFERRED","AMBIGUOUS"]
    sources: list[SourceRef]
```

## 3. `Statement` — реифицированное утверждение

Любая связь попадает в граф не «голой» тройкой, а через `Statement`:

```python
class Statement(BaseModel):
    id: str                     # stmt:<hash16> — sha256 от (s|p|o|doc|quote)
    subject: str
    predicate: str
    object: str
    valid_from: date | None     # верно в мире
    valid_to: date | None
    recorded_at: date           # узнали
    asserted_by: str            # doc:...
    confidence: str
    quote: str
```

В графе (`agent/graph.py`) это тройки:

```turtle
<s> sec:<predicate> <o> .                    # сама связь — для правил и SHACL
<stmt> a sec:Statement ;                     # реификация — для объяснения
       rdf:subject <s> ; rdf:predicate sec:<predicate> ; rdf:object <o> ;
       sec:recordedAt "2025-03-01" ; sec:assertedBy <doc> ;
       sec:confidence "EXTRACTED" ; sec:quote "…" .
```

`sec:recordedAt` — дата документа из манифеста, а если её нет — дата прогона
(`run_date` в `materialize`). `valid_from`/`valid_to` пока не заполняются: дат
«верно в мире» экстрактор не извлекает, а выдумывать их нельзя. Документ
попадает в граф узлом `doc:<slug>` с `rdf:type sec:Document`, `sec:path`,
`sec:kind` — иначе `sec:assertedBy` не проходит SHACL (`sh:class sec:Document`).

Это даёт возможность отвечать на вопрос «политика 2025 противоречит приказу 2023 —
что верно?» не молча, а с указанием обоих утверждений и дат.

## 4. Формат сценария — `schemas/scenario.schema.json`

Каталог `data/scenarios/<S>/`:

```
manifest.yaml
docs/
  registry.md
  architecture.md
  policy-2025.md
  ...
expected/
  findings.yaml
```

`manifest.yaml`:

```yaml
id: S2
title: "Типичные дыры"
system:
  id: sys-portal
  name: "Региональный портал услуг"
  zone: zone-dmz
assets:
  - id: asset:db-pdn-01
    type: Database
    name: "PostgreSQL портала"
    zone: zone-dmz
    data_categories: [cat:PDn]
    description: "Хранит заявления граждан"
controls:
  - id: ci:mfa-db01-01
    control: ctl:MFA
    protects: asset:db-pdn-01
    status: unconfirmed
    evidence: []
documents:
  - path: docs/architecture.md
    kind: architecture
    date: 2025-02-01
  - path: docs/policy-2025.md
    kind: policy
    date: 2025-03-01
  - path: docs/registry-old.md
    kind: registry
    date: 2023-11-01
    conflict_with: docs/registry.md
```

`assets` и `controls` — подсказка для eval и для быстрого старта, но **не** вход
экстрактора: граф должен собираться из документов. Расхождение «подсказка vs
извлечённое» — отдельная метрика.

## 5. Ожидаемые находки — `expected/findings.yaml`

```yaml
- id: fnd:FSTEC17-IAF.1-db01
  rule: FSTEC17-IAF.1
  asset: asset:db-pdn-01
  severity: high
  required_evidence: [ev:policy2025-03]
  forbidden: false
  notes: "MFA заявлена, доказательств нет → unconfirmed"
```

`forbidden: true` — то, чего агент **не должен** выдавать (контроль ложных
срабатываний), например `fnd:...` по активу, который вне скоупа.

## 6. Gold-граф — `data/gold/<S>.ttl`

Ручная разметка ~100 троек на сценарий: только то, что реально есть в тексте.
Используется для extraction F1. Не содержит выводов — только факты.

## 7. Алиасы — `data/aliases.yaml`

```yaml
- canonical: asset:db-pdn-01
  type: Database               # обязателен для asset: префикс не говорит, хост это или база
  aliases: ["PostgreSQL портала", "БД портала", "portal_db"]
- canonical: zone:dmz
  aliases: ["Демилитаризованная зона", "dmz"]   # тип выводится из префикса
```

Заполняется вручную на этапе resolve; всё, чего нет в таблице и что не совпало
по нормализованному имени, получает авто-ID `<префикс>:auto-<8 hex>`, а для
`zone:`/`cat:`/`ctl:`/`req:` ещё и пометку `AMBIGUOUS` — правило не должно
молча срабатывать не на том узле. Алиас, заданный дважды для разных
канонических ID, — ошибка загрузки (`ResolveError`), а не «последний выиграл».

Порядок узнавания имени (`docs/adr/0012`): канонический ID внутри имени
(«Название (`asset:x`)», «`zone:dev` (описание)», голый ID) → точное имя или его
вариант без скобок → самый длинный алиас в начале имени, обрываемый по границе
слова → авто-ID. Префикс ID обязан соответствовать типу сущности: `zone:dmz`
внутри `Host` — текст, а не ID. Связь «`ControlImplementation` — `implements` —
`Control`» при материализации становится `sec:instanceOf`: в онтологии
`sec:implements` значит «мера закрывает требование».

## 8. Результат прогона — `eval/results/<run_id>.json`

```python
class ScenarioResult(BaseModel):
    findings: list[Finding]
    coverage: Coverage
    metrics: dict[str, float]          # только числа
    metrics_undefined: list[str]       # имена метрик без значения, не нули

class RunResult(BaseModel):
    run_id: str                 # 20261210T1200__qwen3-max__graph__t0[__r2]
    architecture: Literal["graph","llm_only"]
    model: str
    model_version: str
    prompt_version: str
    temperature: float
    corpus_hash: str
    rules_version: str
    ontology_version: str
    scenarios: dict[str, ScenarioResult]
    metrics: dict[str, float]
    costs: dict[str, float]     # tokens_in, tokens_out, usd, seconds
    repeat: int                 # 0 — базовый прогон, N — повтор
    admission: AdmissionStats   # счётчики приёмки ответа, см. ниже
```

`AdmissionStats` — диагностика прогона, а не метрика, поэтому живёт только здесь
и в `run.json`, но не в `summary.csv`: `retried` (сколько ответов ушло на
повтор), `refused_chunks` (сколько чанков отбито по уровню 1), `dropped_relations`
и `dropped_entities` (сколько строк не попало в граф по уровню 2, ADR-0013).

`run_id` собирается из этих же полей — прогон без полного набора метаданных
недействителен. Пятая часть `__rN` появляется только у повторов измерения
(`repeat ≥ 1`), чтобы повтор не перезаписал каталог базового прогона.

Метрика без знаменателя (нет повторов, нет положительных ассертов, нет gold)
**отсутствует** в `metrics` и названа в `metrics_undefined` — ноль означал бы
измеренное отсутствие, которого в этом случае нет (`docs/05`, ADR-0009).

### Ответ ветки `llm_only` — `schemas/llm-only.schema.json`

Ветка A не строит граф, поэтому её ответ — не `Finding` и не `Explanation`, а
свой объект: `findings[]` (`rule`, `asset`, `severity`, `status`, `text`,
необязательные `cites` до 4 штук вида `doc:<slug>#cNN`) и `notes`. `status` —
словарь `CheckStatus` из `agent/models.py`, то есть тот же, что у оценки;
`implemented` из рубрики правил соответствует `compliant` (схема и `rule_block`
переводят его при печати рубрики). `uniqueItems` у `cites` не используется:
провайдер отвергает такую схему, дубли снимает постобработка. Причина
отдельной схемы: `justified_by` в `Finding` — ссылки на узлы графа, которых в A
нет. Ответ валидируется схемой и pydantic, ошибка — один повтор, затем отказ
(ADR-0010). Дополнительно к `metrics_undefined` в A всегда попадают
`entity_f1`, `relation_f1`, `source_acc` и `trace_depth`: считать их без графа
не из чего.

## 9. Соглашения

- Даты — ISO 8601.
- Деньги — USD с 4 знаками.
- Все ID — строчные, `kebab-case`, префикс типа через двоеточие.
- Никаких кириллических ID: имена — в `name`, ID — латиница.
- Пустое значение — `null`, не пустая строка.
