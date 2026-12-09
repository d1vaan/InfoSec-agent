# 02. Онтология

Источник правды: `ontology/core.ttl` (классы и свойства), `ontology/shapes.ttl`
(SHACL). Версия 0.1.2. Расширение — только через ADR.

Таблицы ниже объясняют смысл и не являются перечнем: при расхождении верна
онтология, а таблица правится.

## Зачем разделять меру и её внедрение

`Control` — это *тип* меры из норматива («многофакторная аутентификация»).
`ControlImplementation` — конкретное внедрение этой меры на конкретном активе.
`Evidence` — артефакт, подтверждающий внедрение.

Без этого разделения нельзя отличить «мера заявлена в политике» от «мера реально
работает и подтверждена». Именно на этом различии строятся находки вида
«не подтверждено» — ключевой сценарий объяснимости (S3).

## Классы

| Класс | Родитель | Описание | Обязательные свойства |
|---|---|---|---|
| `Organization` | — | организация-владелец | `name` |
| `System` | — | оцениваемая ИС | `name`, `inZone` |
| `Zone` | — | сегмент/зона доверия | `name` |
| `Asset` | — | абстрактный актив | `name`, `inZone` |
| `Host` | `Asset` | сервер/ВМ | |
| `Service` | `Asset` | сетевой сервис/порт | `runsOn` |
| `Application` | `Asset` | приложение | `runsOn` |
| `Database` | `Asset` | СУБД/хранилище | `runsOn`, `processes` |
| `Account` | `Asset` | учётная запись | `hasPrivilege` |
| `NetworkDevice` | `Asset` | сетевое устройство | |
| `DataCategory` | — | класс данных (ПДн, КИИ, служебная тайна) | `name` |
| `RegulatoryDocument` | — | нормативный документ | `code`, `title` |
| `Requirement` | — | требование с идентификатором | `code`, `partOf` |
| `Threat` | — | угроза | `code`, `name` |
| `Control` | — | тип меры | `code`, `name` |
| `ControlImplementation` | — | внедрение меры | `instanceOf`, `protects`, `status` |
| `Evidence` | — | доказательство | `kind`, `date`, `locatedAt` |
| `Risk` | — | риск | `hasThreat`, `affects`, `likelihood`, `impact` |
| `Finding` | — | вывод агента | `about`, `severity`, `justifiedBy` |
| `Statement` | `rdf:Statement` | реифицированное утверждение | `rdf:subject`, `rdf:predicate`, `rdf:object`, `recordedAt`, `assertedBy` |
| `Document` | — | исходный документ | `path`, `kind` |
| `Assessment` | — | прогон оценки | `onSystem`, `at`, `rulesVersion` |

## Связи

| Свойство | Домен → Рейндж | Смысл |
|---|---|---|
| `inZone` | `System`/`Asset` → `Zone` | принадлежность зоне |
| `hosts` | `Host` → `Service`/`Application`/`Database` | что запущено на хосте |
| `runsOn` | `Service`/`Application`/`Database` → `Host` | обратная к `hosts` |
| `processes` | `Asset` → `DataCategory` | какие данные обрабатывает |
| `requires` | `System` → `Requirement` | применимые требования |
| `applicableTo` | `Requirement` → `Asset` (класс) | к чему применимо |
| `implements` | `Control` → `Requirement` | какая мера закрывает требование |
| `mitigates` | `Control` → `Threat` | что мера нейтрализует |
| `instanceOf` | `ControlImplementation` → `Control` | тип внедрённой меры |
| `protects` | `ControlImplementation` → `Asset` | что защищает |
| `evidencedBy` | `ControlImplementation`/`Requirement` → `Evidence` | подтверждение |
| `derivedFrom` | `Finding`/`Statement` → `Document` | происхождение |
| `justifiedBy` | `Finding` → `Statement`/`Requirement`/`ControlImplementation` | обоснование |
| `about` | `Finding` → `Asset`/`Requirement` | предмет находки |
| `assertedBy` | `Statement` → `Document` | кто утверждает |
| `locatedAt` | `Evidence` → `Document` | где лежит артефакт |
| `hasPrivilege` | `Account` → `xsd:string` | `admin`/`user`/`service` |

## Свойства данных

| Свойство | Тип | Значения |
|---|---|---|
| `status` | string | `planned` / `implemented` / `failed` / `unconfirmed` |
| `severity` | string | `critical` / `high` / `medium` / `low` / `info` |
| `confidence` | string | `EXTRACTED` / `INFERRED` / `AMBIGUOUS` |
| `likelihood` | decimal [0,1] | вероятность реализации угрозы |
| `impact` | decimal [0,1] | тяжесть последствий |
| `validFrom` / `validTo` | date | когда утверждение верно в мире |
| `recordedAt` | date | когда мы об этом узнали |
| `quote` | string | дословный фрагмент источника |
| `code` | string | идентификатор требования/меры |

## Инварианты (проверяются SHACL)

1. `ControlImplementation` имеет ровно один `instanceOf`.
2. `ControlImplementation` с `status = implemented` имеет хотя бы одно `evidencedBy`,
   иначе валидатор переводит её в `unconfirmed` (warning + правило).
3. `Finding` имеет минимум один `justifiedBy`.
4. `Statement` имеет `recordedAt` и `assertedBy`.
5. `Asset` принадлежит не более чем одной `Zone`: две зоны — Violation (карантин),
   отсутствие зоны — Warning (пробел объясняет meta-правило `X-UNCLASSIFIED`).
6. `Database` с `processes PDn` обязан иметь `inZone` — Violation, без зоны актив
   нельзя оценить.
7. `Requirement` имеет `code` и `partOf`.

## Пример

```turtle
@prefix sec:  <https://uniit.ru/ontology/sec#> .
@prefix cat:  <https://uniit.ru/ontology/cat#> .
@prefix zone: <https://uniit.ru/ontology/zone#> .

sec:db-pdn-01 a sec:Database ;
    sec:name "PostgreSQL портала" ;
    sec:inZone zone:dmz ;
    sec:processes cat:PDn ;
    sec:runsOn sec:host-db01 .

sec:ci-mfa-db01-01 a sec:ControlImplementation ;
    sec:instanceOf sec:ctl-MFA ;
    sec:protects sec:db-pdn-01 ;
    sec:status "unconfirmed" ;
    sec:derivedFrom sec:doc-policy2025 .

sec:stmt-0192f a rdf:Statement ;
    rdf:subject sec:db-pdn-01 ;
    rdf:predicate sec:hasControlImplementation ;
    rdf:object sec:ci-mfa-db01-01 ;
    sec:validFrom "2025-03-01"^^xsd:date ;
    sec:recordedAt "2025-06-14"^^xsd:date ;
    sec:assertedBy sec:doc-policy2025 ;
    sec:confidence "EXTRACTED" .
```

## Правила расширения

- Новый класс — только если существует документ, где он различает два разных факта.
- Не более 30 классов. Каждый новый класс обязан иметь ровно одно свойство,
  которого нет у родителя, иначе он не нужен.
- Термины нормативки не дублируются в онтологии: `Requirement` ссылается на
  внешний код (`fstec17:IAF.1`), а не переописывает его текст.

## Открытые вопросы

- Точные коды мер Приказа №17 сверить с действующей редакцией (см. `09`).
- Нужен ли класс `Process`/`BusinessProcess` — решается после S1.
- RDF-star вместо классической реификации — см. ADR-0001, раздел «пересмотреть».
