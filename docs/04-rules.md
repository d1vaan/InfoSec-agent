# 04. Правила оценки

Правила — декларативные, в YAML, компилируются в SPARQL. Эксперт ИБ читает и
правит их без Python. Это ключевой аргумент объяснимости: логика вывода — артефакт,
а не чёрный ящик.

## Формат

`rules/_schema.yaml` задаёт мета-схему. Одно правило:

```yaml
# Пример формата, не правило из каталога. Реальные правила — rules/fstec17-core.yaml.
- id: EXAMPLE-IAF.1
  ref: "Приказ ФСТЭК России №17, меры ИАФ.1"
  description: "Многофакторная аутентификация для удалённого доступа"
  scope:
    asset_types: [Host, Service, Application, Database]
  when:
    all:
      - asset.inZone: [zone:internet-facing, zone:dmz]
      - asset.processes: [category:PDn]
  require:
    control: ctl:MFA
    status: [implemented]
    evidence: required
  on_fail:
    severity: high
    type: missing_control
  on_partial:
    severity: medium
    type: unconfirmed_control
  rationale: >
    Удалённый доступ к активам с ПДн без второго фактора позволяет
    скомпрометировать учётную запись одним паролем.
```

## Семантика

| Поле | Смысл |
|---|---|
| `scope.asset_types` | к каким классам активов применяется |
| `when` | селектор активов; поддерживаются `all`, `any`, `not` и предикаты `asset.<prop>` |
| `require.control` | какой тип меры должен быть внедрён |
| `require.status` | допустимые статусы внедрения |
| `require.evidence` | `required` / `optional` / `forbidden` |
| `on_fail` | находка, если меры нет |
| `on_partial` | находка, если мера есть, но нет доказательства или статус `unconfirmed` |
| `rationale` | текст для объяснения, попадает в подграф как узел `req:<id>` |

Статусы результата проверки:

| Условие | Результат |
|---|---|
| мера `implemented` + доказательство | `compliant` |
| мера `implemented` без доказательства | `unconfirmed` → `on_partial` |
| мера `planned` | `planned` → `on_partial` |
| мера `failed` | `failed` → `on_fail` |
| меры нет | `missing` → `on_fail` |
| актив не найден / `AMBIGUOUS` | `unknown` → отдельная находка `data_gap` |

## Компиляция

`rules/compile.py` превращает YAML в SPARQL `SELECT` по шаблону:

```sparql
SELECT ?asset ?ci ?evidence WHERE {
  ?asset a ?type .
  FILTER(?type IN (sec:Host, sec:Service, sec:Application, sec:Database))
  ?asset sec:inZone ?zone .
  FILTER(?zone IN (zone:internet-facing, zone:dmz))
  ?asset sec:processes cat:PDn .
  OPTIONAL {
    ?ci sec:instanceOf sec:ctl-MFA ;
        sec:protects ?asset ;
        sec:status ?status .
    OPTIONAL { ?ci sec:evidencedBy ?evidence }
  }
}
```

Компилятор обязан быть покрыт тестами на: пустой селектор, отсутствие актива,
несколько внедрений одной меры, доказательство с `AMBIGUOUS`.

## Каталог v0

Состав правил — `rules/fstec17-core.yaml`, это источник правды. Здесь он не
перечисляется: список меняется чаще, чем этот документ.

Что нужно знать при чтении файла:

- нормативные правила имеют `ref` — конкретный пункт норматива;
- сквозные (`X-*`) не привязаны к нормативу и применяются всегда;
- severity задаётся в `on_fail` / `on_partial` каждого правила;
- `kind: control` — проверка меры, `kind: meta` — проверка качества графа.

Посмотреть состав:

```
grep -E "^\s+- id:" rules/fstec17-core.yaml
```

Коды мер сверить с действующей редакцией — `docs/09-open-questions.md`, Т1.

## Правило добавления

1. Правило должно ссылаться на конкретный пункт норматива либо на сквозной риск.
2. Обязательны `rationale` и хотя бы один тестовый кейс (positive + negative).
3. Правило не может требовать данных, которых нет в онтологии, — сначала ADR на
   онтологию.
4. Правила версионируются: `rules/VERSION` + `git tag`.

## Что правилами не решается

- Оценка «достаточно ли зрелый процесс» — вне скоупа, это не бинарное соответствие.
- Юридическая трактовка формулировок норматива.
- Решения о допустимом остаточном риске — человек.

## Формула покрытия

```
coverage = Σ(w_req × s) / Σ(w_req),   s ∈ {1.0, 0.5, 0.0}
```

`w_req`: high = 3, medium = 2, low = 1. `s = 1.0` — compliant, `0.5` — unconfirmed
или planned, `0.0` — missing/failed. Активы со статусом `unknown` исключаются из
знаменателя и считаются отдельно (`data_coverage`). Подробнее — ADR-0003.
