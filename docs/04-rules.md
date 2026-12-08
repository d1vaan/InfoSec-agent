# 04. Правила оценки

Правила — декларативные, в YAML, компилируются в SPARQL. Эксперт ИБ читает и
правит их без Python. Это ключевой аргумент объяснимости: логика вывода — артефакт,
а не чёрный ящик.

## Формат

`rules/_schema.yaml` задаёт мета-схему. Одно правило:

```yaml
- id: FSTEC17-IAF.1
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

## Каталог v0 (`rules/fstec17-core.yaml`)

Стартовый набор — 10 правил, покрывающих ядро оценки. Коды сверить с действующей
редакцией (см. `09-open-questions.md`).

| ID | Суть | Severity при провале |
|---|---|---|
| `FSTEC17-IAF.1` | MFA для удалённого/привилегированного доступа к ПДн | high |
| `FSTEC17-IAF.2` | нет общих учётных записей | medium |
| `FSTEC17-IAF.3` | пароли: политика сложности и срок действия | medium |
| `FSTEC17-UPD.1` | доступ по принципу минимальных привилегий к БД с ПДн | high |
| `FSTEC17-RSB.1` | регистрация событий безопасности на всех хостах контура | high |
| `FSTEC17-RSB.2` | централизованный сбор и защита журналов | medium |
| `FSTEC17-ANZ.1` | антивирусная защита на хостах с ПДн | high |
| `FSTEC17-ZNI.1` | контроль съёмных носителей на АРМ администраторов | medium |
| `ISO-A.8.13` | резервное копирование БД с ПДн + проверка восстановления | high |
| `ISO-A.8.8` | управление уязвимостями для интернет-доступных сервисов | high |

Сквозные правила (не привязаны к нормативу, применяются всегда):

| ID | Суть | Severity |
|---|---|---|
| `X-UNCONFIRMED` | мера `implemented` без доказательства | medium |
| `X-CONTRADICTION` | одно и то же утверждение с разными значениями | high |
| `X-UNCLASSIFIED` | актив с ПДн без зоны | medium |
| `X-NO-OWNER` | интернет-сервис без ответственного актива-хоста | low |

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
