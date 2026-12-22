# 13. План сборки (V0)

Ближайший работающий срез — V0: один документ `S9` проходит
ingest → extract → resolve → graph → SHACL → одно правило → находка → объяснение.

Документ задаёт юниты, их контракты и порядок сборки. Источник правды по
требованиям — `docs/11-requirements.md`, по стадиям — `docs/01-architecture.md`,
по форматам — `schemas/`, по правилам — `rules/fstec17-core.yaml`. Здесь они не
пересказываются: только сигнатуры, инварианты и команды проверки.

## 0. Текущее состояние

Проверено командами 2026-12-09 в этом окружении.

| Артефакт | Состояние | Доказательство |
|---|---|---|
| Документация, ADR, контракты | работает | `git ls-files docs schemas ontology rules` |
| `ontology/core.ttl`, `shapes.ttl` | работает | разбор + positive/negative прогон (до сброса окружения) |
| `schemas/*.json`, `rules/_schema.yaml` | работает | валидны, `rules/fstec17-core.yaml` проходит мета-схему |
| `pyproject.toml`, `Makefile` | работает | зависимости и цели объявлены |
| Python ≥ 3.11 | **нет** | `python3 -V` → 3.9.6 |
| `uv` | **нет** | `which uv` → not found |
| `make test` | **красный** | `pytest`: exit 5, ни одного теста |
| `agent/`, `tests/`, `eval/`, `ui/` | нет | только `.gitkeep` |
| `make graph/assess/eval` | красный | модулей нет — это контракт, не дефект |

Вывод: первая работа — не код, а окружение + один зелёный тест. Всё остальное
до этого не проверяемо.

## 1. Граф сборки

```
U-01 models ──► U-02 settings ──► U-03 llm_client ──► U-06 extract ──► U-07 resolve ──┐
            ├──► U-04 cache ────────────┘                                              │
            ├──► U-05 ingest ────────────────────────────────────────────────────────► U-06
            ├──► U-08 store ◄─────────────────────────────────────────────── U-09, U-10, U-12, U-13
            ├──► U-11 rules_compile ──────────────────────────────────────── U-12
            └──► U-15 runmeta ────────────────────────────────────────────── U-12, U-14

U-07 resolve ──► U-09 graph ──► U-10 validate ──► U-12 assess ──► U-13 explain ──► U-14 build
U-16 meta ──► U-12
U-17 ui ──► U-12, U-13
U-18 dataset ──► U-19 metrics ──► U-20 harness ──► U-21 baseline
```

Рёбра в порядке появления:

| Юнит | Потребляет |
|---|---|
| U-01 models | — |
| U-02 settings | U-01 |
| U-03 llm_client | U-01, U-02 |
| U-04 cache | U-01, U-02 |
| U-05 ingest | U-01 |
| U-06 extract | U-01, U-03, U-04, U-05 |
| U-07 resolve | U-01, U-05, U-06 |
| U-08 store | U-01 |
| U-09 graph | U-01, U-07, U-08 |
| U-10 validate | U-01, U-08 |
| U-11 rules_compile | U-01 |
| U-12 assess | U-01, U-08, U-10, U-11, U-15 |
| U-13 explain | U-01, U-03, U-08, U-12 |
| U-14 build | U-02…U-13, U-15 |
| U-15 runmeta | U-01, U-02 |
| U-16 meta | U-01, U-08, U-12 |
| U-17 ui | U-01, U-08, U-12, U-13 |
| U-18 dataset | U-01 |
| U-19 metrics | U-18 |
| U-20 harness | U-02, U-14, U-19 |
| U-21 baseline | U-03, U-20 |

Циклов нет. Если при реализации появляется ребро «назад» — значит контракт
разрезан неверно: например, `U-11` начнёт импортировать `U-12`.

## 2. Вертикальные срезы

| Срез | Что работает end-to-end | Юниты | Демо-команда |
|---|---|---|---|
| **V0** | один документ → граф → правило `FSTEC17-IAF.1` → находка → объяснение с цитатой | U-01…U-15 | `make demo S=S9` |
| **V1** | корпус S2 → 10 нормативных правил → findings + coverage + SHACL-карантин + метаправила `X-UNCONFIRMED`/`X-UNCLASSIFIED`/`X-NO-OWNER` | +U-16 | `make graph S=S2 && make assess S=S2` |
| **V2** | S3: два противоречащих реестра, `planned` против `implemented`, однофамильные хосты | U-16 (contradiction), U-07 | `make demo S=S3` |
| **V3** | UI: находка → подграф → цитата в документе | +U-17 | `make ui S=S2` |
| **V4** | eval: A/B, матрица моделей, `summary.csv`, baseline `llm_only` | +U-18…U-21 | `make eval OFFLINE=1` |

Правило: каждый срез закрывается командой из последней колонки, а не набором
тестов. Если команда не отрабатывает на реальных файлах — срез не закрыт.

**Состояние на 2026-12-10:** V0, V1 и V2 закрыты, корпус S1 — тоже.
`make graph S=S2 && make assess S=S2`
даёт 12 чанков (8 своих документов + 4 общих шумовых) без карантина, 494 тройки,
39 утверждений, 12 находок и coverage 0.41 (`tests/test_scenario_s2.py`).
`make demo S=S3` проходит целиком: 13 чанков, 596 троек, 56 утверждений,
`asset:db-kadry` в карантине по двум зонам, 6 находок, coverage 0.82,
6 объяснений с отбраковкой двух ссылок вне подграфа (`tests/test_scenario_s3.py`).
`make demo S=S1` проходит целиком и даёт 12 чанков, 764 тройки, 64 утверждения,
9 строк чек-листа без единой находки, coverage 1.00 (`tests/test_scenario_s1.py`) —
контрольная группа на ложные срабатывания. Общий шум (`data/noise/`) добавляет
только узлы `sec:Document` и ни одного факта, поэтому ожидания и gold не меняются. Gold-граф S1 (`data/gold/S1.ttl`, 144 тройки) размечен вручную;
на нём извлечение даёт P = R = F1 = 1.00 — метрику извлечения считает `T-23`. Для S2 записанных объяснений нет: они появляются
в V3 вместе с экраном «почему». Отказы объяснения
считаются честно (`status: failed`, `unsupported_claim_rate`), а не подменяются
текстом.

V0 сознательно однодокументный и однорулёвый: он проверяет сквозную проводку,
а не качество извлечения. Качество — предмет V1 и V4.

## 3. Спецификация юнитов

### U-01. models

**Модуль:** `agent/models.py`
**Ответственность:** pydantic-модели контрактов. Ни I/O, ни логики, ни импортов
из `agent.*`.
**Потребители:** все.

```python
class SourceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc: str
    page: int | None = None
    span: tuple[int, int] | None = None
    quote: str

class Document(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str                                  # doc:policy2025
    path: str
    kind: Literal["registry","architecture","policy","config","evidence","noise"]
    date: date | None
    text: str
    meta: dict[str, str] = {}

class Chunk(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str                                  # doc:policy2025#c03
    doc_id: str
    text: str
    span: tuple[int, int]
    page: int | None = None
```

Плюс: `ExtractedEntity`, `ExtractedRelation`, `ExtractionResult` (зеркало
`schemas/extraction.schema.json`), `Entity`, `Statement`, `Finding`,
`ChecklistRow`, `Coverage`, `Explanation`, `Claim`, `RunMeta`, `RunResult`,
`Manifest`/`AssetSpec`/`ControlSpec`/`DocumentSpec` (зеркало
`schemas/scenario.schema.json`), `ValidationReport`, `AssessmentResult`.

**Инварианты:**
- `extra="forbid"` во всех моделях;
- ID соответствуют шаблонам из `AGENTS.md` (regex-валидаторы);
- `Chunk.span` — полуинтервал `[start, end)`, `end > start`;
- даты — `datetime.date`, сериализация ISO 8601.

**Тесты:** `tests/test_models.py` — round-trip фикстур; лишнее поле → `ValidationError`;
кириллический ID → `ValidationError`; `span` с `end <= start` → `ValidationError`.
**Acceptance:** `uv run pytest tests/test_models.py -q`.

### U-02. settings

**Модуль:** `agent/settings.py`
**Ответственность:** переменные окружения → `Settings`. Больше ничего.

```python
class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    llm_backend: Literal["cloud", "local", "recorded"] = "local"
    extractor_model: str
    explainer_model: str
    base_url: str | None = None
    api_key: SecretStr | None = None
    temperature: float = 0.0
    timeout_s: float = 120.0
    graph_dir: Path = Path("data/graph")
    runs_dir: Path = Path("eval/results")
    fixtures_dir: Path = Path("data/fixtures/llm")
    prompt_version: str = "v1"

def load_settings(
    env: Mapping[str, str] | None = None,
    env_file: Path | None = Path(".env"),
) -> Settings: ...
```

**Алгоритм:** прочитать `.env` (построчно, без внешних зависимостей), наложить
`os.environ`; собрать модель; проверить `recorded` → существует `fixtures_dir`.
**Ошибки:** `SettingsError(missing: list[str])` — один раз, со всеми пропущенными
ключами; не падать на первом.
**Тесты:** `tests/test_settings.py` — отсутствие `EXTRACTOR_MODEL` → список из
одного элемента; `.env` перекрывается окружением; `LLM_BACKEND=recorded` без
каталога фикстур → ошибка.
**Acceptance:** `uv run pytest tests/test_settings.py -q`.

### U-03. llm_client

**Модуль:** `agent/llm/client.py`
**Ответственность:** один вызов модели → сырой JSON + стоимость. Без ретраев,
без валидации схемы — это делает U-06.

```python
@dataclass(frozen=True)
class LlmResponse:
    data: dict
    model: str
    tokens_in: int
    tokens_out: int
    usd: float
    seconds: float

class LLMClient(Protocol):
    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse: ...

class LiteLLMClient:      # llm_backend = cloud | local
    def __init__(self, settings: Settings, model: str) -> None: ...

class RecordedClient:     # llm_backend = recorded
    def __init__(self, root: Path) -> None: ...
```

`RecordedClient` читает `<root>/<request_id>.json`; формат файла — `LlmResponse`
плюс `request_id` и `prompt_version` для сверки. Для `extract` request_id = `chunk.id`,
для `explain` — `finding_id`. Каталог фикстур назван версией промпта, а id чанков в
сценариях общие, поэтому переложить файл между каталогами нельзя: если у клиента
задан `prompt_version`, фикстура обязана нести то же значение, иначе
`LLMResponseError`.
**Вызов модели** (`LiteLLMClient`) идёт потоком (`stream=True`,
`stream_options={"include_usage": True}`): шлюзы обрывают безстримовый ответ, пока
модель молча генерирует. `reasoning_effort` и `max_output_tokens` берутся из
`Settings` (`REASONING_EFFORT`, `MAX_OUTPUT_TOKENS`) и попадают в паспорт прогона;
без сниженного рассуждения reasoning-модель на промпте экстрактора до JSON не
доходит. Подробности и замеры — ADR-0017.
**Ошибки:** `LLMUnavailable(reason)` — сеть, таймаут, отсутствующая фикстура;
`LLMResponseError(raw, reason)` — провайдер вернул не-JSON или оборвал ответ на
лимите токенов (`finish_reason = length`): обрезанный вывод не «дочитывается».
**Тесты:** `tests/test_llm_client.py` — `RecordedClient` отдаёт фикстуру;
отсутствующий `request_id` → `LLMUnavailable`; мок litellm с исключением →
`LLMUnavailable` (без ретраев внутри клиента); фикстура с чужой `prompt_version` →
`LLMResponseError`; враждебный `request_id` (`../../evil`) не выносит файл за каталог
фикстур; поток собирается в ответ,
`reasoning_effort` отправляется только когда задан, обрезанный ответ → отказ.
**Acceptance:** `uv run pytest tests/test_llm_client.py -q`.
**Пометка:** реальный вызов — только `@pytest.mark.llm`, в `make test` не входит.

### U-04. cache

**Модуль:** `agent/llm/cache.py`
**Ответственность:** дисковый кэш ответов по содержимому запроса.

```python
class JsonCache:
    def __init__(self, root: Path) -> None: ...
    @staticmethod
    def key(*, model: str, prompt_version: str, payload: str) -> str: ...
    def get(self, key: str) -> dict | None: ...
    def put(self, key: str, value: dict) -> None: ...

class CachedClient:               # обёртка над LiteLLMClient
    def __init__(self, inner: LLMClient, cache: JsonCache, *, model: str,
                 prompt_version: str, generation: Mapping[str, Any] | None = None) -> None: ...
```

**Инварианты:** `key = sha256(f"{model}|{prompt_version}|{payload}")[:32]`, где
`payload` — `{system, user, schema, generation}`; `generation` — параметры,
меняющие ответ модели (`temperature`, `max_output_tokens`, `reasoning_effort`),
`None`-значения в payload не попадают: «параметр не отправляли» и «параметра нет»
— один и тот же запрос. Без них в ключе ответ, полученный с `reasoning_effort=low`,
доставался бы прогону без него (ADR-0017). Запись атомарна (`*.tmp` + `os.replace`);
битый файл — промах кэша + `logger.warning`, не исключение.
**Тесты:** `tests/test_cache.py` — промах/попадание; битый JSON → промах;
одинаковый payload разных моделей → разные ключи; разные параметры генерации →
разные ключи; `None`-параметр → тот же ключ.
**Acceptance:** `uv run pytest tests/test_cache.py -q`.

### U-05. ingest

**Модуль:** `agent/ingest.py`
**Ответственность:** каталог сценария → `Manifest`, `Document[]`, `Chunk[]`.

```python
def load_manifest(scenario_dir: Path) -> Manifest: ...
def load_noise_manifest(noise_dir: Path) -> list[DocumentSpec]: ...   # только kind: noise
def default_noise_dir(scenario_dir: Path) -> Path | None: ...         # data/scenarios/S1 → data/noise
def load_document(root: Path, spec: DocumentSpec) -> Document: ...
def chunk_document(doc: Document, *, max_chars: int = 1800) -> list[Chunk]: ...
def ingest_scenario(
    scenario_dir: Path, *, noise_dir: Path | None = None
) -> IngestResult: ...   # manifest, documents, chunks, warnings, noise_dir
```

**Общий шум.** `ingest_scenario` подмешивает `data/noise/manifest.yaml` после
документов сценария (порядок стабилен: сначала сценарий, затем шум — от него
зависит `resolve` при равных аргументах). Элементы манифеста шума валидируются
под-схемой `$defs/document` из `schemas/scenario.schema.json`, допустим только
`kind: noise`. Одинаковый `doc:<имя>` у сценария и шума → `IngestError`: молчаливая
подмена документа запрещена. Нет каталога шума → сценарий читается как раньше
(`noise_dir=None`); каталог есть, а манифеста в нём нет → `IngestError`.

**Алгоритм чанкинга:**
1. Разбить текст по пустым строкам и заголовкам `#` на блоки.
2. Жадно накапливать блоки до `max_chars`; блок длиннее лимита резать по
   предложениям, затем жёстко по символам.
3. Смещения считать через `text.find(block, pos)` от текущей позиции, а не
   арифметикой по длинам.
4. `chunk.id = f"{doc.id}#c{i:02d}"`, порядок — порядок в документе.

**Форматы:** `.md`, `.txt` — как есть; `.csv` — строки через `" | "`;
`.docx` — абзацы через `\n`. PDF — вне V0 (`docs/10-stack.md`).
**Инварианты:** `doc.text[c.span[0]:c.span[1]] == c.text`; сумма длин чанков
покрывает весь текст без пропусков; пустой документ → 0 чанков + warning.
**Ошибки:** `IngestError(path, reason)` — неизвестное расширение, файл из
манифеста отсутствует, `docx` не разобран.
**Тесты:** `tests/test_ingest.py` — три формата, инвариант смещений на каждом
чанке; документ с одним абзацем длиннее лимита; пустой файл.
**Acceptance:** `uv run pytest tests/test_ingest.py -q`.

### U-06. extract

**Модуль:** `agent/extract.py`, шаблоны `agent/prompts/extract.system.j2`
и `extract.user.j2` (system и user разделены: их правят по отдельности)
**Ответственность:** чанк → валидированный `ExtractionResult` с проверенными
цитатами. Единственное место, где LLM читает текст.

```python
PROMPT_VERSION = "extract-v1"

def build_prompt(chunk: Chunk) -> tuple[str, str]: ...            # system, user
def validate_response(raw: dict, chunk: Chunk) -> ExtractionResult: ...
def check_quotes(result: ExtractionResult, chunk: Chunk) -> ExtractionResult: ...
def extract_chunk(chunk: Chunk, llm: LLMClient, *, schema: dict,
                  prompt_version: str = PROMPT_VERSION) -> ExtractionResult: ...
```

**Алгоритм:**
1. `system, user = build_prompt(chunk)`; в user — текст чанка и JSON Schema.
2. `resp = llm.json(..., request_id=chunk.id)`.
3. Валидация: pydantic-модель + `jsonschema` по `schemas/extraction.schema.json`.
4. Ошибка → **один** повтор с текстом ошибок в user.
5. Повторная ошибка → `ExtractionError(chunk_id, errors)`.
6. `check_quotes`: `quote` не подстрока `chunk.text` → `confidence=AMBIGUOUS`,
   warning `quote_not_found:<local_id>`. Пробелы и ёлочки кавычек нормализуются,
   регистр — нет.
7. `document_id`/`chunk_id` принудительно из чанка; расхождение → warning
   `id_mismatch`, а не ошибка.
8. Пустой `entities` на непустом чанке → warning `empty_extraction`.

**Инварианты:** `len(entities) <= 60`, `len(relations) <= 120`; каждая сущность и
связь имеет `source`; после `check_quotes` ни одна сущность не имеет
`confidence=EXTRACTED` с отсутствующей цитатой.
**Ошибки:** `LLMUnavailable` пробрасывается (без retry); `ExtractionError` —
после второго провала валидации.
**Тесты:** `tests/test_extract.py`:
- валидная фикстура → модели совпадают;
- битый JSON → ровно 2 вызова клиента, затем `ExtractionError` (счётчик в
  подставном клиенте);
- цитата не из чанка → `AMBIGUOUS` + warning;
- `document_id` из ответа не совпал → перезаписан, warning есть;
- паритет: фикстуры проходят и pydantic, и `jsonschema`, вердикты совпадают.
**Acceptance:** `uv run pytest tests/test_extract.py -q`.

### U-07. resolve

**Модуль:** `agent/resolve.py`
**Ответственность:** локальные ID ответов → канонические ID + таблица алиасов.

```python
class AliasTable(BaseModel):
    @classmethod
    def load(cls, path: Path = Path("data/aliases.yaml")) -> "AliasTable": ...
    def canonical_for(self, name: str, type_: str) -> str | None: ...

class ResolvedRelation(BaseModel):
    subject: EntityId
    predicate: Predicate
    object: EntityId
    confidence: Confidence
    source: SourceRef
    chunk_id: str

class ResolveResult(BaseModel):
    entities: dict[str, Entity]                  # id → сущность
    relations: list[ResolvedRelation]            # канонические концы
    alias_index: dict[tuple[str, str], str]      # (имя, тип) → id
    local_map: dict[tuple[str, str], str]        # (chunk_id, local_id) → id
    ambiguous: list[str]
    conflicts: list[dict[str, str]]              # расхождения атрибутов
    warnings: list[str]

def resolve(extractions: list[ExtractionResult], manifest: Manifest,
            aliases: AliasTable) -> ResolveResult: ...
```

Ключ `local_map` — **чанк**, а не документ: `local_id` уникален внутри ответа,
и в двух чанках одного документа `zone_dmz` может означать разные объекты.

**Алгоритм:**
1. Засеять `alias_index` из `manifest.assets` (id + name) и `data/aliases.yaml`.
   Имя канонической сущности берётся из манифеста: он выверен руками, ответ
   модели — нет. Имена из ответов уходят в `aliases`.
2. Нормализация имени: `casefold`, `ё → е`, схлопывание пробелов, снятие
   кавычек (`«»„“”"` и обратные). Ключ — `(нормализованное имя, тип)`.
3. Совпадение по ключу → существующий ID. Иначе — новый
   `<префикс>:auto-<sha1(имя|тип)[:8]>` (ADR-0004; у `cat:` и `ctl:` дефиса нет,
   его не допускает контракт ID).
4. Префикс `zone:`, `cat:`, `ctl:`, `req:` участвует в правилах, поэтому
   авто-ID такого узла помечается `AMBIGUOUS` + warning `unmatched_canonical`:
   правило не должно молча срабатывать не на том узле.
5. `System`, `Threat`, `Risk` префикса в контракте ID не имеют: сущность
   пропускается с warning `unsupported_type:<тип>:<local_id>` (ADR-0004, п. 5).
6. Одно имя при разных типах → узлы **не** сливаются, оба получают
   `AMBIGUOUS` и warning `name_collision`.
7. Один и тот же узел, собранный по имени из нескольких ответов **без**
   алиаса, помечается `AMBIGUOUS`: совпадение имени — догадка, алиас —
   утверждение.
8. Связи: концы ищутся в `local_map` по `(chunk_id, local_id)`; неизвестный
   конец → warning `dangling_relation`, связь отбрасывается. Связь узла с самим
   собой → warning `self_relation`, тоже отбрасывается.
9. Атрибуты: одинаковый ключ с разными значениями → первое значение (порядок
   детерминирован: ответы сортируются по `(document_id, chunk_id)`, сущности
   внутри ответа — по `local_id`), конфликт в `conflicts` (его разбирает
   `X-CONTRADICTION`).

**Инварианты:** `len(local_map) == Σ материализованных сущностей` (пропущенные
по п. 5 не входят); все ID проходят regex из `U-01`; каждый конец связи есть в
`entities`; результат не зависит от порядка входных ответов (связи, конфликты и
`ambiguous` сортируются).
**Тесты:** `tests/test_resolve.py` — совпадение по алиасу и по имени из
манифеста; разные типы с одним именем → `AMBIGUOUS`; авто-ID для зоны →
`AMBIGUOUS`; `System` пропущен; висячая и петлевая связи отброшены; конфликт
атрибутов; детерминизм ID и независимость от порядка ответов.
**Acceptance:** `uv run pytest tests/test_resolve.py -q`.

### U-08. store

**Модуль:** `agent/store.py`
**Ответственность:** доступ к RDF-хранилищу: загрузка, выгрузка, SPARQL,
канонический хэш. Не знает про домен.

```python
Triple = tuple[str, str, str]

class GraphStore(Protocol):
    def add(self, triples: Iterable[Triple]) -> None: ...
    def load(self, ttl: str) -> None: ...
    def query(self, sparql: str) -> list[dict[str, str]]: ...
    def triples(self) -> Iterator[Triple]: ...
    def serialize(self) -> str: ...
    def canonical_hash(self) -> str: ...
    def __len__(self) -> int: ...

def open_store(*, backend: Literal["auto","oxigraph","memory"] = "auto") -> GraphStore: ...
```

**Инварианты:** `canonical_hash` не зависит от порядка вставки (сортировка
N-Triples перед хэшированием); `query` возвращает `list[dict]` со строковыми
значениями; `backend="auto"` при недоступном `oxrdflib` уходит в `memory` с
warning, а не падает.
**Тесты:** `tests/test_store_contract.py` — один набор тестов, параметризованный
по обоим бэкендам: вставка, SPARQL `SELECT`, `canonical_hash` одинаков для
переставленной вставки, `len`.
**Acceptance:** `uv run pytest tests/test_store_contract.py -q`.

### U-09. graph

**Модуль:** `agent/graph.py`
**Ответственность:** `ResolveResult` → тройки + реифицированные `Statement`.
Без правил и без LLM.

```python
class MaterializeStats(BaseModel):
    documents: int
    entities: int
    statements: int          # уникальных утверждений на входе
    new_statements: int      # из них тех, которых ещё не было в хранилище
    triples: int             # сколько троек реально добавилось
    warnings: list[str]

def statement_id(subject: str, predicate: str, obj: str, doc: str,
                 quote: str) -> str: ...        # stmt:<sha256(...)[:16]>
def materialize(resolved: ResolveResult, documents: dict[str, Document],
                manifest: Manifest, store: GraphStore, *,
                run_date: date | None = None) -> MaterializeStats: ...
```

**Что пишется:**
1. Документ → `doc:<slug> a sec:Document`, `sec:path`, `sec:kind`,
   `sec:date` (если дата известна). Без этого узла `sec:assertedBy` не проходит
   `sh:class sec:Document` в `StatementShape`.
2. Сущность → `a sec:<Type>`, `sec:name`, `sec:confidence`.
3. Атрибуты — только свойства онтологии из `ENTITY_ATTRIBUTES`
   (`status`, `hasPrivilege`, `kind`, `code`, `path`); остальные → warning
   `unknown_attribute:<id>:<имя>`, в граф не попадают (ADR-0004, п. 4).
4. Связь → прямая тройка `<s> sec:<pred> <o>` **и** узел `stmt:<hash16>` с
   `rdf:subject`, `rdf:predicate`, `rdf:object`, `sec:recordedAt`,
   `sec:assertedBy`, `sec:confidence`, `sec:quote`.
5. `sec:recordedAt` — дата документа из манифеста, иначе `run_date`
   (по умолчанию — сегодня). `validFrom`/`validTo` не заполняются: экстрактор
   не извлекает дат «верно в мире».
6. Связь ссылается на документ, которого нет в `documents` → узел документа
   всё равно создаётся, но с warning `unknown_document:<doc>`.
7. Актив из манифеста, который не встретился ни в одном документе → warning
   `manifest_absent:<asset_id>`. Сущность при этом **не** создаётся: манифест
   описывает сценарий, а не наблюдение, и выдумывать ей провенанс нельзя.

**Инварианты:** число `Statement` = числу уникальных
`(s, p, o, doc, quote)`; повторный `materialize` не добавляет троек
(`new_statements == 0`) и не меняет `canonical_hash`; два прогона в чистых
хранилищах дают одинаковый хэш; ни одного узла без `rdf:type`.
**Тесты:** `tests/test_graph.py` — фикстура S9 → 4 сущности, 3 утверждения,
42 тройки; повторный прогон → тот же хэш; одна связь из двух документов → два
`Statement` и одна прямая тройка; известный атрибут попал в граф, неизвестный
отброшен с warning; дата документа важнее даты прогона.
**Acceptance:** `uv run pytest tests/test_graph.py -q` (22 теста), включая сверку
с золотым графом `data/fixtures/graph/S9.expected.ttl`.

### U-10. validate

**Модуль:** `agent/validate.py`
**Ответственность:** SHACL-прогон и карантин. Без правил и без LLM.

```python
class Violation(BaseModel):
    focus_node: str              # asset:db-pdn-01 (prefixed-name, как в графе)
    path: str | None             # sec:inZone; None у sh:sparql-ограничений
    message: str
    severity: Literal["Violation", "Warning"]

class ValidationReport(BaseModel):
    conforms: bool               # нет нарушений уровня Violation
    violations: list[Violation]
    warnings: list[Violation]
    quarantined: list[str]       # уникальные focus_node с Violation

def validate(store: GraphStore, shapes: Path = DEFAULT_SHAPES, *,
             ontology: Path = DEFAULT_ONTOLOGY,
             inference: str = "rdfs") -> ValidationReport: ...
def apply_quarantine(store: GraphStore, report: ValidationReport) -> GraphStore: ...
```

`DEFAULT_SHAPES`/`DEFAULT_ONTOLOGY` — абсолютные пути от корня репозитория, а не
от текущего каталога: `make assess` запускается из любого места.

**Алгоритм:**
1. Снимок хранилища — `store.serialize()` → `rdflib.Graph`; так валидатор не
   зависит от бэкенда (`memory` и `oxigraph` дают одинаковый отчёт).
2. `pyshacl.validate(data, shacl_graph=shapes, ont_graph=core, inference="rdfs",
   allow_warnings=True)`. Онтология — **отдельным** графом: без `rdfs:subClassOf`
   из `core.ttl` `sh:targetClass sec:Asset` не находит активов (ADR-0005, п. 1).
3. Разбор `sh:ValidationResult` в `Violation`; `focus_node` и `path` —
   в prefixed-name через `compact_iri`. Списки сортируются по
   `(focus_node, path, message)`, чтобы отчёт был детерминирован.
4. `quarantine` = уникальные `focus_node` с `sh:Violation`, по алфавиту.

**Карантин:** `apply_quarantine` возвращает **новое** хранилище (память) без
всех троек, где карантинный узел — субъект или объект, и дополнительно
выбрасывает `sec:Statement`, у которого после этого пропал `rdf:subject` или
`rdf:object` (ADR-0005, п. 3). Исходное хранилище не меняется.

**Ошибки:** нет файла форм/онтологии или Turtle не разобрался →
`ValidateError` с путём; пустой граф — валиден.

**Инварианты:** валидный граф → `conforms=True`, карантин пуст; невалидный →
ровно ожидаемый набор `Violation` (полное равенство модели, не подстрока);
предупреждение не ломает `conforms` и не попадает в карантин; повторный вызов
даёт тот же отчёт; карантин не мутирует источник и сохраняет литералы с URLs.
**Тесты:** `tests/test_shacl.py` — 23 теста: positive на мини-графе и на
золотом графе S9; negative «актив без зоны», «актив в двух зонах»,
«утверждение без даты», «мера implemented без доказательства» (Warning),
«документ без зоны» (Violation + Warning); карантин узла, его входящих связей и
утверждений; одинаковый отчёт на обоих бэкендах.
**Acceptance:** `uv run pytest tests/test_shacl.py -q`.

### U-11. rules_compile

**Модуль:** `rules/compile.py`
**Ответственность:** YAML-каталог → список `CompiledRule` с готовым SPARQL.

```python
@dataclass(frozen=True)
class CompiledRule:
    id: str
    kind: Literal["control", "meta"]
    sparql: str
    rule: Rule

def load_rules(path: Path = Path("rules/fstec17-core.yaml")) -> RuleFile: ...
def compile_rule(rule: Rule) -> CompiledRule: ...
def compile_file(path: Path) -> list[CompiledRule]: ...
```

**Алгоритм компиляции:**
1. `rules/_schema.yaml` → `jsonschema.validate`; ошибка → `RuleSchemaError`.
2. `scope.asset_types` → `VALUES ?type { sec:Host ... }`.
3. `when.all` → последовательность pattern'ов в `WHERE`; `any` → `UNION`;
   `not` → `FILTER NOT EXISTS`.
4. `asset.inZone` / `asset.processes` → `?asset sec:inZone ?zone . VALUES ?zone {...}`.
5. `require.control` → `OPTIONAL { ?ci sec:instanceOf ctl:MFA ; ... }`.
6. `kind: meta` → шаблон по `check.function`, тело переносится в U-16.

**Инварианты:** ни один запрос не содержит `INSERT`/`DELETE`/`LOAD`; каждый
скомпилированный запрос разбирается парсером (`rdflib.plugins.sparql.prepareQuery`);
ни один запрос не возвращает ошибку на пустом графе.
**Тесты:** `tests/test_rules_compile.py` — 4 случая из `docs/04`: пустой
селектор, отсутствующий актив, несколько внедрений, доказательство с
`AMBIGUOUS`; плюс «весь каталог компилируется и выполняется на пустом графе».
**Acceptance:** `uv run pytest tests/test_rules_compile.py -q`.

### U-12. assess

**Модуль:** `agent/assess.py`
**Ответственность:** правила по графу → `ChecklistRow[]`, `Finding[]`,
`Coverage`. Без LLM, без чтения документов.

```python
def assess(store: GraphStore, compiled: list[CompiledRule], *,
           only_rule: str | None = None,
           scenario_id: str = "unknown") -> AssessmentResult: ...
def coverage(rows: list[ChecklistRow]) -> Coverage: ...
```

**Статусная матрица** (из `docs/04-rules.md`, не переписывается): `implemented` +
доказательство → `compliant`; `implemented` без доказательства → `unconfirmed`;
`planned` → `planned`; `failed` → `failed`; меры нет → `missing`. Статус меры
берётся из `sec:status`, отсутствующий или незнакомый статус трактуется как
`unconfirmed`. Если у правила `require.evidence: optional`, доказательство не
требуется; если `forbidden` — доказательства не попадают в строку. Несколько
внедрений → приоритет `compliant > unconfirmed > planned > failed`, остальные в
`alternatives` (поле `ChecklistRow`). Актив с `sec:confidence "AMBIGUOUS"` даёт
статус `unknown` и в знаменатель покрытия не входит.
**Находки:** `missing`/`failed` → `on_fail`; `unconfirmed`/`planned` →
`on_partial` (при отсутствии — `on_fail`); `compliant`/`unknown` — нет. ID —
`fnd:<rule>-<asset-slug>`, `justifiedBy` — узел актива, `Statement` связи
(`rdf:subject` = актив) и узел `req:<rule>`.
**Coverage:** формула `ADR-0003`; `unknown` из знаменателя исключается,
считается `data_coverage`; `top_gaps` — 5 наибольших вкладов потерь.
**Meta-правила пропускаются:** компилятор отдаёт для `kind: meta` заглушку
`FILTER(false)`, поэтому `assess` их не исполняет; `X-*`-находки приходят из
`U-16` и сливаются на этапе `build`. `only_rule` с meta-ID или неизвестным ID →
`AssessError`.
**Порядок:** сортировка `(rule_id, asset_id)`; два прогона → идентичный JSON.
**CLI:** `python -m agent.assess --scenario S2 [--only-rule ID] [--graph PATH]
[--out PATH] [--rules PATH]` — читает `data/graph/<S>.ttl`, пишет
`eval/results/<S>-assess/assess.json`, печатает таблицу и coverage; нет графа →
код 2 и сообщение в stderr.
**Тесты:** `tests/test_assess.py` — матрица статусов на мини-графе, поведение при
двух внедрениях, `only_rule`, детерминизм JSON, покрытие на известном ответе,
`unknown`-актив вне знаменателя, золотой `S9`, CLI.
**Acceptance:** `uv run pytest tests/test_assess.py -q`. Проверка руками до `U-14`
(пока нет `data/graph/S9.ttl`):
`uv run python -m agent.assess --scenario S9 --graph data/fixtures/graph/S9.expected.ttl`.

### U-13. explain

**Модуль:** `agent/explain.py`, шаблоны `agent/prompts/explain.system.j2` и
`explain.user.j2`
**Ответственность:** находка + подграф → `Explanation` с проверенными ссылками.

```python
def build_subgraph(store: GraphStore, finding: Finding, *, max_triples: int = 40) -> list[Triple]: ...
def build_prompt(finding: Finding, subgraph: list[Triple], *,
                 prompt_version: str = "explain-v1") -> tuple[str, str]: ...
def allowed_ids(subgraph: list[Triple]) -> set[str]: ...
def explain(finding: Finding, subgraph: list[Triple], llm: LLMClient, *,
            prompt_version: str = "explain-v1") -> Explanation: ...
def postcheck(explanation: Explanation, allowed: set[str]) -> Explanation: ...
def unsupported_claim_rate(explanation: Explanation) -> float: ...
def main(argv: list[str] | None = None) -> int: ...
```

**Алгоритм подграфа:** обход в ширину от узла `finding.subject` по
`about`, `assertedBy`, `evidencedBy`, `instanceOf`, `protects`, `inZone`,
`processes`, `rdf:subject`, `rdf:object`, `rdf:type`; обход идёт по тройкам в обе
стороны (утверждение ссылается на актив через `rdf:subject`). Продолжается обход
только от узлов `asset:`, `stmt:`, `ci:`, `ev:` — зоны, категории, меры-типы и
документы служат листьями, иначе через общую зону в подграф попадают чужие
активы. Останов на `max_triples`, результат отсортирован.
**Промпт:** подграф компактными именами, список допустимых ID и JSON-схема
ответа (выводится из pydantic-модели `_Answer`, отдельного файла в `schemas/`
нет). `allowed_ids` — значения подграфа, компактная запись которых выглядит как
ID сущности (`asset:`, `zone:`, `cat:`, `ctl:`, `req:`, `ci:`, `ev:`, `doc:`,
`stmt:`, `fnd:`); классы онтологии (`sec:Database`) и литералы в него не входят.
**Валидация и постпроверка:** ответ проверяется JSON-схемой и pydantic; при
ошибке — 1 retry с перечнем ошибок. Затем `postcheck`: утверждение с пустым
`cites` или ссылкой вне `allowed_ids` уходит в `dropped` (текстом). Поэтому
`Claim.cites` допускает пустой список — отбраковка это работа постпроверки, а не
валидатора. Правила подграфа и постпроверки —
`docs/adr/0006-explain-evidence.md`.
**Инварианты:** сумма `len(claims)+len(dropped)` сохраняется при постпроверке;
`unsupported_claim_rate = len(dropped)/max(1, len(claims)+len(dropped))`;
пустой подграф → `ExplainError` (объяснять нечего).
**Ошибки:** любая ошибка клиента (`LlmError`) → `ExplainError(finding_id, reason)`: модель
недоступна, ответ обрезан на лимите (ADR-0017 § 3), фикстура бита или записана под другую
подсказку. CLI продолжает остальные находки и пишет `status: "failed"` для неудачной.
Повторяется только провал валидации ответа — при недоступности модели второго вызова нет,
иначе живой прогон платил бы за заведомо мёртвый шлюз.
**CLI:** `python -m agent.explain --scenario S9 [--graph PATH] [--fixtures PATH]
[--out PATH] [--rules PATH] [--live | --record]` — гоняет `assess` по графу, объясняет
каждую находку и пишет `eval/results/<S>-explain/explain.json` со списком объяснений
и агрегированным `unsupported_claim_rate`. По умолчанию ответы берутся записанными
(`data/fixtures/llm/explain-v1/<сценарий>`); `--live` зовёт модель из настроек
окружения, `--record` зовёт модель и дописывает ответы в каталог фикстур — без такой
записи живое объяснение невоспроизводимо (кэш в `eval/results/` в git не попадает).
Коды: `0` — записано, `2` — нет графа / нет каталога фикстур / конфиг не готов /
`--live` вместе с `--record`.
**Тесты:** `tests/test_explain.py` — подграф: состав, отсутствие чужих активов, лимит
троек (и `MAX_TRIPLES == 40` как контракт ADR-0006), состав при остановке на лимите и
эталонный состав всего подграфа — в том числе в чистом процессе с другим `PYTHONHASHSEED`;
`allowed_ids` без классов онтологии и литералов, блок «Допустимые ID» в промпте равняется
этому перечню; пустой подграф → отказ без вызова модели; ссылка вне подграфа отброшена;
пустой `cites` отброшен; валидное объяснение не меняется; сохранение суммы; записанный
ответ даёт 2 утверждения из 3; 1 retry при невалидном ответе, и во втором промпте лежит
перечень ошибок валидации; при недоступной модели ровно один вызов; битый или обрезанный
ответ — отказ одной находки (`status: "failed"`), остальные объясняются; агрегированный
`unsupported_claim_rate` в `explain.json` равняется доле отброшенных; CLI: нет каталога
ответов при находках → 2, `--record` пишет фикстуры, офлайн-повтор даёт тот же
`explain.json`, `--live --record` → 2.
**Acceptance:** `uv run pytest tests/test_explain.py -q`. Проверка руками до
`U-14`: `uv run python -m agent.explain --scenario S9
--graph data/fixtures/graph/S9.expected.ttl` (4 находки без фикстур дают
`status: "failed"`, это ожидаемо).

### U-14. build

**Модуль:** `agent/build.py`
**Ответственность:** сборка графа сценария одной командой.

```python
def build_scenario(
    scenario_dir: Path,
    settings: Settings,
    llm: LLMClient,
    *,
    run_date: date | None = None,  # None → date.today()
    now: datetime | None = None,   # метка времени прогона, None → текущий UTC
    repeat: int | None = None,     # номер повтора, чтобы повторы не перетёрли друг друга
    use_cache: bool = True,        # False — живой повтор: каждый вызов идёт в провайдера
    record_dir: Path | None = None,  # каталог записи ответов в формате фикстур
    budget: SpendLedger | None = None,  # счётчик более крупного контура (U-20)
    price_registry: Registry | None = None,
) -> BuildSummary: ...

class BuildError(Exception):  # сценарий не собран: вход или окружение
class BuildInvalid(BuildError):  # прогон недействителен (карантин выше порога)
class BuildBudget(BuildError):  # упёрся в потолок трат docs/12; платного запроса не было

class BuildSummary(BaseModel):
    scenario_id: str
    run_id: str                     # из U-15, задаёт каталог прогона
    corpus_hash: str                # sha256 корпуса сценария вместе с data/noise
    run_date: date
    documents: int
    chunks: int
    extracted: int
    quarantined_chunks: list[str]   # ID чанков вида doc:<slug>#cNN
    quarantine_share: float         # доля чанков в карантине, 4 знака
    entities: int
    statements: int
    triples: int
    conforms: bool                  # SHACL без Violation
    quarantined_nodes: list[str]    # узлы, выброшенные validate
    canonical_hash: str             # хэш графа после карантина (ADR-0007)
    graph_path: Path
    shacl_path: Path
    extractions_path: Path
    run_meta_path: Path             # run.json
    warnings: list[str]             # отсортированы; префикс = стадия
```

**Алгоритм:** ingest → extract по чанкам (через `CachedClient` и `JsonCache` в
`settings.runs_dir / "cache"`) → resolve → materialize (`run_date`) → validate →
quarantine → запись. Кэш ключуется версией промпта `extract-<prompt_version>` —
той же строкой, что и каталог фикстур.
**Запись:** `settings.graph_dir / <S>.ttl` (граф после карантина),
`settings.runs_dir / <run_id> / "shacl.json"` (полный `ValidationReport`),
`.../extractions.json` (список `ExtractionResult`, порядок чанков) и
`.../run.json` (паспорт прогона из `U-15` плюс поле `scenario`). Каталог
прогона создаётся заново каждый раз: повторные прогоны не перетирают друг
друга, пока различается метка времени.
**Инварианты:** `ExtractionError` / `LLMUnavailable` по чанку → чанк в карантин,
warning `chunk_quarantined:<id>:<причина>`, прогон продолжается; карантин
> 20% чанков → `BuildInvalid` и **ни один** файл не пишется; повторный прогон на
кэше не зовёт модель и даёт тот же `canonical_hash`; `corpus_hash` не зависит от
метки времени, `run_id` — зависит. Живой бэкенд (`LLM_BACKEND=cloud`) оборачивается
в потолок трат `agent/pricing.py` **под кэшем**: перед каждым вызовом проверяется
верхняя оценка (вход — по длине промпта с запасом, выход — потолок
`max_output_tokens`), после — списывается фактическая стоимость по тарифу реестра, а
не по полю `usd` ответа. Следующий вызов вышел бы за `LIVE_BUDGET_USD` (по умолчанию
$2 на сценарий, `docs/12`) или за переданный счётчик → `BuildBudget` до обращения к
сети. `recorded` и `local` не оборачиваются: они не стоят денег. `LIVE_BUDGET_USD` —
переменная окружения процесса, из `.env` она не читается (`.env` разбирает только
`Settings`; `docs/09`, Т18).
**CLI:** `python -m agent.build --scenario S9 [--offline] [--run-date YYYY-MM-DD]
[--scenario-dir PATH] [--record]`. `--offline` собирает `Settings` без env-переменных
и берёт `RecordedClient`. `--record` пишет ответы модели фикстурами в
`data/fixtures/llm/extract-<версия>/<сценарий>` — живой прогон без записи
невоспроизводим (кэш в `eval/results/` в git не попадает); в каждую запись попадает
`prompt_version` этого прогона, поэтому офлайн её не подставить под другую подсказку. Коды: `0` — собрано,
`2` — нет сценария / нет фикстур / конфиг не готов / `--record` вместе с
`--offline` / потолок трат исчерпан (`BuildBudget`: в тексте — потраченное и предел),
`3` — `BuildInvalid`.
**Тесты:** `tests/test_build.py` — summary описывает прогон, хэш совпадает с
`data/fixtures/graph/S9.expected.ttl`, записаны граф/SHACL/extractions, повтор на
кэше без вызовов модели, карантин одного чанка из ≥ 5 проходит, карантин всех
чанков → `BuildInvalid` без файла, запись фикстур воспроизводится офлайн-клиентом,
живой прогон: нулевой предел — отказ до первого вызова, предел $2 по умолчанию,
мусорный `LIVE_BUDGET_USD` → отказ, трата по тарифу реестра, повтор из кэша не
платит, CLI: `--offline` → 0, нет сценария → 2, нет фикстур → 3,
`--record --offline` → 2, отказ по бюджету → 2.
**Acceptance:** `make graph S=S9` — код 0, файл непустой; `make demo S=S9`
проходит build → assess → explain.

### U-15. runmeta

**Модуль:** `agent/runmeta.py`
**Ответственность:** метаданные прогона и `run_id`.

```python
@dataclass(frozen=True)
class RunMeta:                     # __post_init__ валидирует все поля
    run_id: str
    architecture: Literal["graph", "llm_only"]
    model: str                     # исходное имя модели, например "qwen3:8b"
    model_version: str             # по умолчанию равно model
    prompt_version: str
    temperature: float
    corpus_hash: str               # sha256, нижний регистр
    rules_version: str
    ontology_version: str
    started_at: datetime           # UTC, без микросекунд

@dataclass(frozen=True)
class RunIdParts:
    started_at: datetime
    model: str                     # slug из run_id, не исходное имя
    architecture: str
    temperature: float

class RunMetaError(Exception):     # поле/файл не найден или невалиден

def corpus_hash(paths: Iterable[Path], *, root: Path | None = None) -> str: ...
def ontology_version(path: Path = ONTOLOGY_PATH) -> str: ...
def rules_version(path: Path = RULES_PATH) -> str: ...
def build_run_meta(
    settings: Settings,
    corpus: Path,
    *,
    architecture: Literal["graph", "llm_only"],
    model: str | None = None,          # None → extractor_model
    model_version: str | None = None,  # None → model
    now: datetime | None = None,       # None → текущий UTC
    extra_dirs: Iterable[Path] = (),   # общий шум: входит в corpus_hash
) -> RunMeta: ...
def parse_run_id(run_id: str) -> RunIdParts: ...
```

**`run_id`:** `<UTC ts>__<model-slug>__<architecture>__t<temperature>`, например
`20261209T153005Z__qwen3-8b__graph__t0`. Метка времени — `%Y%m%dT%H%M%SZ`,
температура — `:g` (`t0`, `t0.2`), модель — всё вне `[A-Za-z0-9._-]` заменено на
`-`, чтобы имя годилось для каталога. Поэтому `parse_run_id` возвращает slug, а
не исходное имя модели: исходное лежит в `RunMeta.model`.
**`corpus_hash`:** sha256 по отсортированным парам «путь внутри корпуса + sha256
содержимого». Порядок аргументов не влияет, переименование файла — влияет,
перенос корня в другой каталог — нет. Пустой список, каталог вместо файла и
файл вне `root` → `RunMetaError`.
**`extra_dirs`:** файлы дополнительных каталогов (общий шум) входят в тот же хэш;
корень для относительных ключей — `os.path.commonpath` от корпуса и всех
`extra_dirs`, поэтому для `data/scenarios/S1` + `data/noise` ключи получаются
`scenarios/S1/docs/...` и `noise/charter.md` — хэш не зависит от того, где лежит
`data`. Несуществующий `extra_dirs` → `RunMetaError`; без `extra_dirs` ключи
считаются от каталога сценария, как раньше.
**Версии:** онтология — `owl:versionInfo` из `ontology/core.ttl`; правила — поле
`version` в `rules/fstec17-core.yaml`. Нет файла или поля → `RunMetaError`.
**Инварианты:** отсутствие или пустота любого поля, отрицательная температура,
хэш не в формате sha256, `started_at` без часового пояса, неизвестная
архитектура → `RunMetaError`; `now` без пояса → `RunMetaError`; `started_at`
приводится к UTC и обрезается до секунд, чтобы `run_id` и `parse_run_id`
сходились.
**Тесты:** `tests/test_runmeta.py` — 25 кейсов: порядок файлов не меняет хэш,
шум меняет хэш и учитывается в нём, отсутствующий каталог шума → `RunMetaError`,
изменение содержимого и переименование меняют, пустой/битый вход, версии
онтологии и правил, формат и безопасность `run_id`, разбор обратно, отказ на
naive-времени и пустых полях.
**Acceptance:** `uv run pytest tests/test_runmeta.py -q`; `make graph S=S9`
пишет `eval/results/<run_id>/run.json`.

### U-16. meta (V1–V2, сокращённо)

**Модуль:** `agent/meta.py`. Четыре функции по `check.function`:
`unconfirmed`, `contradiction`, `unclassified`, `orphan`. Вход — `GraphStore`,
выход — `list[Finding]`.
`contradiction`: сгруппировать `Statement` по `(subject, predicate)`; разные
объекты → находка с обоими `stmt`-ID; при наличии `validFrom` — не считать
противоречием, если интервалы не пересекаются.
**Тесты:** `tests/test_meta.py`, по одному кейсу на функцию + S3-ловушки.

### U-17. ui (V3, сокращённо)

**Модуль:** `ui/app.py`, Streamlit. Читает `data/graph/<S>.ttl` и
`eval/results/<run_id>/`, ничего не считает.
Экран: список находок → панель «почему» (объяснение с `cites`) → подсветка
цитаты в тексте документа → подграф (`pyvis`).
**Тесты:** `tests/test_ui_smoke.py` — `streamlit.testing.v1.AppTest`, сценарий
открывается без исключений.

### U-18…U-21. eval (V4, сокращённо)

| Юнит | Модуль | Контракт | Тест |
|---|---|---|---|
| U-18 dataset | `eval/dataset.py` | `load_expected(scenario) -> list[ExpectedFinding]`, `match(findings, expected) -> MatchReport` | `tests/test_dataset.py` |
| U-19 metrics | `eval/metrics.py` | `entity_prf`, `relation_prf`, `finding_prf`, `citation_metrics`, `stability` | `tests/test_metrics.py` — на известных числах |
| U-20 harness | `eval/harness.py` | `run_matrix(config, *, offline=False) -> list[ScenarioRun]`, `summary_csv(runs) -> str` | `tests/test_harness.py` — офлайн на записанных ответах; кэш внутри матрицы выключен (повтор — независимое измерение, `docs/12`), учёт токенов и времени — по обеим веткам прогона, стоимость по реестру цен, а не по полю ответа; живая матрица останавливает прогон до обращения к сети на пределе `docs/12` ($2 на сценарий, $50 на эксперимент), извлечение и объяснения платят из одного счётчика прогона |
| U-21 baseline | `eval/baselines.py` | `llm_only(scenario, llm) -> AssessmentResult` — тот же пайплайн без графа и правил | `tests/test_baseline.py` |

Пороги и дизайн — `docs/12-protocol.md`, не дублируются.

## 4. Порядок сборки

Шаг закрыт, когда зелёная команда проверки, а не когда «код написан».

| Шаг | Юниты | Результат | Проверка |
|---|---|---|---|
| 0 | — | окружение: Python 3.11+, `uv`, зависимости | `uv run python -V` → 3.11+; `uv sync` |
| 1 | U-01 | модели + smoke-тест | `make test` (зелёный впервые) |
| 2 | U-02, U-08, U-11 | settings, store, компилятор правил | `uv run pytest tests/test_settings.py tests/test_store_contract.py tests/test_rules_compile.py -q` |
| 3 | U-03, U-04 | клиент LLM + кэш | `uv run pytest tests/test_llm_client.py tests/test_cache.py -q` |
| 4 | U-05 | ingest + фикстура `S9` | `uv run pytest tests/test_ingest.py -q` |
| 5 | U-06 | extractor на записанной фикстуре | `uv run pytest tests/test_extract.py -q` |
| 6 | U-07 | resolve + `data/aliases.yaml` | `uv run pytest tests/test_resolve.py -q` |
| 7 | U-09 | материализация графа | `uv run pytest tests/test_graph.py -q` |
| 8 | U-10 | SHACL + карантин | `uv run pytest tests/test_shacl.py -q` |
| 9 | U-12 | assess + coverage + CLI | `make assess S=S9 --only-rule FSTEC17-IAF.1` |
| 10 | U-13 | explain + постпроверка | `uv run pytest tests/test_explain.py -q` |
| 11 | U-15 | runmeta | `uv run pytest tests/test_runmeta.py -q` |
| 12 | U-14 | сборка одной командой | `make graph S=S9` |
| 13 | — | приёмка V0 | `make demo S=S9` |
| 14 | U-16 | meta-проверки на S2 + корпус S2 | `make graph S=S2 && make assess S=S2`; `uv run pytest tests/test_scenario_s2.py -q` |
| 15 | U-16 | корпус-ловушка S3 + записанные объяснения | `make demo S=S3`; `uv run pytest tests/test_scenario_s3.py -q` |
| 16 | U-05, U-15 | общий каталог шума `data/noise/` | `uv run pytest tests/test_noise.py tests/test_ingest.py tests/test_runmeta.py -q` |

Параллельно можно вести: шаг 2 (`U-02`, `U-08`, `U-11` независимы), шаг 3
(`U-03`, `U-04`). Всё остальное — последовательно: каждый следующий юнит
потребляет выход предыдущего.

Заглушек, которые потом выбросят, нет: каждый юнит остаётся в системе до V4.

## 5. Фикстуры по шагам

Без фикстуры шаг не начинается.

| Шаг | Что лежит в репозитории |
|---|---|
| 4 | `data/scenarios/S9/manifest.yaml` (1 актив `asset:db-pdn-s2`, 1 документ), `data/scenarios/S9/docs/registry.md` |
| 5 | `data/fixtures/llm/extract-v1/S9/doc_registry_c00.json` — записанный ответ: 3 сущности, 2 связи, 1 предупреждение |
| 6 | `data/aliases.yaml` — 4 записи (две базы, зона, категория; для asset нужен явный `type`); второй чанк реального документа `doc:registry#c01` и его ответ `doc_registry_c01.json` с алиасом |
| 7 | `data/fixtures/graph/S9.expected.ttl` — золотой граф S9: 58 троек (42 по фактам + 16 узлов общих шумовых документов), 3 утверждения (сверка по `canonical_hash`, `run_date=2026-12-09`) |
| 8 | `data/fixtures/graph/S9.broken.ttl` — актив без `inZone` |
| 9 | `data/fixtures/expected/S9.findings.yaml` — 5 находок полного каталога на S9 (2 актива: `db-pdn-s2`, `web-pay-01`) |
| 10 | `data/fixtures/llm/explain-v1/S9/fnd_FSTEC17-IAF.1-db-pdn-s2.json` — 3 утверждения, 1 с битой ссылкой |
| 11 | новых файлов нет: `build` собирает S9 на уже записанном `extract-v1/S9`; сценарий для проверки порога карантина (≥ 5 чанков, один сбойный) создаётся тестом в `tmp_path` |
| 12 | новых файлов нет: корпус для `corpus_hash` — каталог `data/scenarios/S9` целиком плюс `data/noise` (`extra_dirs`); `run_id` в тестах фиксируется через `now=2026-12-09T15:30:05Z` |
| 14 | `data/scenarios/S2/` — манифест, 8 документов по одному чанку, `expected/findings.yaml` (12 находок + 2 `forbidden`); `data/fixtures/llm/extract-v1/S2/` — 8 записанных ответов; записи S2 в `data/aliases.yaml` |
| 15 | `data/scenarios/S3/` — манифест, 9 документов по одному чанку, `expected/findings.yaml` (6 находок + 6 `forbidden`); `data/fixtures/llm/extract-v1/S3/` — 9 ответов экстрактора; `data/fixtures/llm/explain-v1/S3/` — 6 объяснений, в двух намеренно битая ссылка; записи S3 в `data/aliases.yaml` |
| 16 | `data/noise/manifest.yaml` и 4 документа (`charter`, `support-regulation`, `safety-instruction`, `order-2019`), по одному чанку каждый; `data/fixtures/llm/extract-v1/{S1,S2,S3,S9}/doc_{charter,support-regulation,safety-instruction,order-2019}_c00.json` — пустые извлечения: офлайн-прогон воспроизводит «шум без фактов», но проверить, что живая модель не тянет из шума факты, можно только в V4 (`T-25`) |

Фикстуры лежат в `data/fixtures/llm/extract-v1/<сценарий>/`: id чанка строится
из имени документа (`doc:registry#c00`), а имена документов повторяются между
сценариями. Плоский каталог молча подменял ответ S9 ответом S2 — `request_id`
совпадал, и проверка «фикстура записана для этого запроса» проходила. Каталог
сценария — единственное место, где это различие видно.

Имя файла фикстуры — `request_id`, у которого всё вне `[A-Za-z0-9._-]` заменено
на `_` (`agent/llm/client.py::fixture_path`). Поэтому `doc:registry#c00`
становится `doc_registry_c00.json`: двоеточия и решётки в именах файлов
переносимы не везде.

Правило фикстур: записанный ответ LLM — это данные, а не эталон качества. Его
задача — сделать срез проверяемым без сети. Реальное качество измеряется в V4 на
живой модели (`@pytest.mark.llm`).

Манифест `S9` — не сценарий из `docs/06`, а техническая фикстура: один
актив, один документ, одно правило. Записанный ответ экстрактора содержит три
сущности (`Database`, `Zone`, `DataCategory`) и две связи (`inZone`,
`processes`): правило `FSTEC17-IAF.1` требует и зону, и категорию данных,
поэтому двух сущностей из первого наброска не хватает. Полные S1–S3 появляются в V1.

Идентификатор `S9` выбран потому, что `schemas/scenario.schema.json` требует
`^S[0-9]+$`: имя вида `S1-mini` схемой запрещено. Каталог — `data/scenarios/S9`,
чтобы работали существующие цели `make graph/assess/demo`.

## 6. Сквозные инварианты

| Инвариант | Где проверяется |
|---|---|
| LLM не вызывается вне `extract`/`explain` | `tests/test_boundaries.py`: AST-скан импортов `agent/assess.py`, `agent/graph.py`, `agent/meta.py`, `rules/compile.py` (модель, текст, сеть; ловят и относительные, и динамические импорты) |
| `assess` не читает документы | `tests/test_boundaries.py`: запрет `open(`, `Path.read_text`, `Path.open` в тех же четырёх модулях; исключения названы именами функций — `main` в оценке читает `--graph`, `_schema` и `load_rules` в компиляторе читают каталог правил |
| ветка A не строит граф | `tests/test_boundaries.py`: запрет импорта `agent.graph`/`agent.store` в `eval/baselines/llm_only.py` |
| цитата — подстрока чанка | `tests/test_extract.py::test_quote_not_in_chunk_becomes_ambiguous`, `test_whitespace_difference_is_forgiven` |
| каждое `Finding` имеет `justifiedBy` | SHACL `FindingShape` + `tests/test_assess.py::test_justified` |
| одинаковый вход → одинаковый результат | `tests/test_determinism.py`: повтор в чистом процессе с другим `PYTHONHASHSEED` и сравнение байтов `graph.ttl`, `assess.json`, `resolve.json` и `extractions.json`; порядок входа `resolve` и порядок вставки троек не влияют на вывод |
| схема ответа LLM не нарушена | `tests/test_extract.py::test_fixture_and_schema_agree_on_rejection` |
| контракт сценария не нарушен | `tests/test_ingest.py::test_manifest_schema` |
| секретов в репозитории нет | `make lint` + `git grep -nE "sk-[A-Za-z0-9]{16,}"` |

## 7. Матрица «контракт → потребитель»

| Контракт | Файл | Потребители | Правило изменения |
|---|---|---|---|
| `Document`, `Chunk` | `agent/models.py` | U-06, U-07, U-09 | только аддитивно; ломающее — ADR |
| `ExtractionResult` | `schemas/extraction.schema.json` | U-06, U-07, U-14 | версия схемы + ADR + перезапись фикстур |
| `Manifest` | `schemas/scenario.schema.json` | U-05, U-07, U-09, U-14 | версия схемы + ADR |
| `Entity`, `Statement` | `agent/models.py` | U-09, U-12, U-13, U-16 | только аддитивно |
| `GraphStore` | `agent/store.py` | U-09, U-10, U-12, U-13, U-17 | ломающее — ADR-0001 |
| `CompiledRule` | `rules/compile.py` | U-12 | согласовано с `rules/_schema.yaml` |
| `Finding` | `agent/models.py` | U-12, U-13, U-16, U-17, U-19 | аддитивно; `id`-шаблон не меняется |
| `Explanation` | `agent/models.py` | U-13, U-17, U-19 | аддитивно |
| `RunMeta`, `RunResult` | `agent/models.py` | U-14, U-20 | только аддитивно (FR-11) |
| `Settings` | `agent/settings.py` | U-03, U-04, U-14, U-20 | новое поле — дефолт обязателен |

## 8. Решения, которые план принимает

Записаны в `docs/adr/0004-build-contracts.md`. Без них агент придумает своё:

1. ID утверждения — хэш содержимого, а не UUIDv7 (иначе не выполняется
   детерминизм графа).
2. Авто-ID сущностей вне манифеста — `asset:auto-<8hex>`, временно.
3. Карантин по узлам вместо остановки прогона; > 20% — прогон недействителен.
4. Атрибуты вне онтологии отбрасываются с предупреждением.

## 9. Проверка плана

- [x] каждый юнит имеет контракт, инварианты и тест;
- [x] ни один юнит не длиннее ~200 строк (самые крупные — `assess`, `ingest`);
- [x] граф зависимостей ацикличен;
- [x] каждый срез имеет демо-команду;
- [x] ни один unit-тест не требует сети (`recorded`-фикстуры);
- [x] нет абстракции с одним потребителем (`GraphStore` — 5, `LLMClient` — 3,
      `JsonCache` — 1, оставлен как файл из `docs/01`, но без протокола);
- [x] ошибки описаны как поведение;
- [x] все 11 FR отображаются на юниты (таблица ниже);
- [x] порядок сборки не требует выбрасываемых заглушек;
- [x] контракты не дублируются между модулями.

| FR | Юниты |
|---|---|
| FR-1 | U-05 |
| FR-2 | U-06 |
| FR-3 | U-09 |
| FR-4 | U-10 |
| FR-5, FR-6 | U-12 |
| FR-7 | U-13 |
| FR-8 | U-16 |
| FR-9 | U-17 |
| FR-10 | U-18…U-21 |
| FR-11 | U-15 |

## 10. Связь с доской задач

`U-*` — единицы сборки внутри одной стадии; `T-*` в `docs/08-tasks.md` — задачи
доски. Это не два плана: `U` детализирует `T`, обратной связи нет.

| U | T | U | T |
|---|---|---|---|
| U-01…U-04 | T-01, T-02 | U-11 | T-13 |
| U-05 | T-08 | U-12 | T-14 |
| U-06 | T-09, T-10 | U-13 | T-15 |
| U-07 | T-12 | U-14 | T-11, T-14 |
| U-08, U-09 | T-04, T-07, T-11 | U-15 | T-23 (часть) |
| U-10 | T-05 | U-16 | T-14, T-20 |
| U-17 | T-27, T-28 | U-18…U-21 | T-23, T-24, T-25 |

Закрывая `T-08`, отмечаешь в доске; `U-05` закрывается только acceptance-командой
из своей карточки.

