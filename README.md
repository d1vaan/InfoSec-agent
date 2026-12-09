# Агент оценки защищённости информационных систем — прототип

R&D-прототип AI-агента, который оценивает защищённость ИС на основе **графа знаний**
(онтология ИБ) и **LLM**.

## Ключевой тезис

> LLM не является источником фактов. Оценка защищённости считается детерминированно —
> правилами по графу знаний. LLM делает ровно две вещи: превращает документы в
> структурированные узлы графа (с цитатой-источником) и рендерит объяснение строго
> по подграфу, который ей выдали.

Из этого следуют три обещания, которые проект должен доказать:

1. **Воспроизводимость** — одинаковый корпус + правила = одинаковый результат.
2. **Объяснимость** — каждое утверждение в отчёте ссылается на узел графа и фрагмент документа.
3. **Устойчивость к галлюцинациям** — утверждение без опоры отбрасывается автоматически.

## Быстрый старт

```bash
uv sync                 # окружение
cp .env.example .env    # ключи LLM
make test               # тесты
make demo               # сквозной прогон S2 + UI
```

## Карта документации

| Документ | Для кого | О чём |
|---|---|---|
| [`AGENTS.md`](AGENTS.md) | все агенты и разработчики | правила работы в репозитории, границы модулей, DoD |
| [`docs/00-context.md`](docs/00-context.md) | все | ТЗ, скоуп, глоссарий |
| [`docs/01-architecture.md`](docs/01-architecture.md) | Р2, Р3 | пайплайн, контракты стадий, отказы |
| [`docs/02-ontology.md`](docs/02-ontology.md) | Р1 | классы, связи, инварианты |
| [`docs/03-data-contracts.md`](docs/03-data-contracts.md) | Р2, Р3 | JSON-схемы, соглашения об ID |
| [`docs/04-rules.md`](docs/04-rules.md) | Р1, Р2 | DSL правил и каталог v0 |
| [`docs/05-eval.md`](docs/05-eval.md) | Р3 | метрики, датасет, дизайн A/B |
| [`docs/06-scenarios.md`](docs/06-scenarios.md) | Р3 | S1–S3: корпус и ожидаемые findings |
| [`docs/07-plan.md`](docs/07-plan.md) | все | 14-дневный план и чекпоинты |
| [`docs/08-tasks.md`](docs/08-tasks.md) | все | доска задач T-01…T-24 |
| [`docs/09-open-questions.md`](docs/09-open-questions.md) | лид | что уточнить у заказчика |
| [`docs/10-stack.md`](docs/10-stack.md) | все | стек: выбор, версии, причины, что не берём |
| [`docs/11-requirements.md`](docs/11-requirements.md) | все | требования FR/NFR, приёмка, состав поставки, трассировка |
| [`docs/12-protocol.md`](docs/12-protocol.md) | Р3, лид | гипотезы, пороги и правила анализа эксперимента |
| [`docs/13-build-plan.md`](docs/13-build-plan.md) | агенты-разработчики | юниты, их контракты и порядок сборки |
| [`docs/prompts/impl-plan.md`](docs/prompts/impl-plan.md) | агенты-разработчики | промт для технического плана сборки (юниты, контракты, срезы) |
| [`docs/adr/`](docs/adr/) | все | принятые решения и их причины |

## Машиночитаемые артефакты

| Путь | Что это |
|---|---|
| `ontology/core.ttl` | онтология v0.1 (RDFS/OWL) |
| `ontology/shapes.ttl` | SHACL-валидация графа |
| `schemas/extraction.schema.json` | контракт ответа LLM-экстрактора |
| `schemas/scenario.schema.json` | формат демо-сценария |
| `rules/_schema.yaml` | мета-схема правил |
| `rules/fstec17-core.yaml` | стартовый каталог правил |

## Структура репозитория

Легенда: `[+]` реализовано, `[ ]` запланировано (`docs/13-build-plan.md`).

```
agent/            пайплайн оценки
  models.py       [+] pydantic-контракты (U-01)
  ingest.py       [+] документы → чанки (U-05)
  extract.py      [+] чанк → ExtractionResult, LLM (U-06)
  resolve.py      [+] локальные ID → канонические, алиасы (U-07)
  graph.py        [+] сущности → тройки + Statement (U-09)
  store.py        [+] RDF-хранилище, канонический хэш (U-08)
  validate.py     [+] SHACL + карантин (U-10)
  assess.py       [+] правила по графу → findings, coverage (U-12)
  explain.py      [+] подграф → объяснение с цитатами (U-13)
  build.py        [+] сборка графа сценария одной командой (U-14)
  settings.py     [+] конфиг из окружения (U-02)
  runmeta.py      [+] метаданные прогона, run_id, хэш корпуса (U-15)
  meta.py         [ ] сквозные проверки X-* (U-16)
  llm/            [+] client.py, cache.py (U-03, U-04)

rules/            декларативные правила оценки
  _schema.yaml    [+] мета-схема
  fstec17-core.yaml [+] каталог (14 правил)
  compile.py      [+] YAML → SPARQL (U-11)

schemas/          JSON-контракты
  extraction.schema.json [+]
  scenario.schema.json   [+]

ontology/         core.ttl, shapes.ttl [+]

data/
  scenarios/      [+] S9-фикстура; [ ] S1..S3
  gold/           [ ] эталон для метрик (замораживается на Д8)
  graph/          [ ] собранные TTL (в .gitignore)

eval/             [ ] dataset, metrics, harness, baselines (U-18..U-21)
ui/               [ ] Streamlit-приложение (U-17)

tests/            [+] models, smoke, settings, store_contract, rules_compile, llm_client,
                      cache, ingest, extract, resolve, graph, shacl, assess, explain,
                      build, runmeta
docs/             документация, ADR, промты
```

## Статус

Документация, онтология, схемы и правила зафиксированы (v0.1); план сборки —
`docs/13-build-plan.md`. Окружение поднято (`uv`, Python 3.11). Реализованы
`U-01 models`, `U-02 settings`, `U-03 llm_client`, `U-04 cache`, `U-05 ingest`,
`U-06 extract`, `U-07 resolve`, `U-08 store`, `U-09 graph`, `U-10 validate`,
`U-11 rules_compile`, `U-12 assess`, `U-13 explain`, `U-14 build`, `U-15 runmeta`;
фикстура `S9`
проходит путь одной командой `make demo S=S9`: «документ → чанки → проверенные
факты → канонические сущности → граф с провенансом → SHACL без нарушений →
checklist и находки с покрытием → объяснение с проверенными ссылками» (42 тройки,
3 утверждения, карантин пуст, 5 применимых правил из 10, 1 записанное
объяснение: 2 утверждения из 3, одно отброшено как ссылка вне подграфа).
`make test` (279 тестов) и `make lint` зелёные. Каждый прогон сборки получает
паспорт `eval/results/<run_id>/run.json` (модель, промпт, температура, версии
правил и онтологии, хэш корпуса). Остальные юниты `U-16…U-21` — в работе по плану.
