"""Локальные ID ответов → канонические ID и таблица алиасов."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, model_validator

from agent.models import (
    ID_PATTERNS,
    Entity,
    EntityId,
    EntityType,
    ExtractionResult,
    Manifest,
    Predicate,
    SourceRef,
)

ROOT = Path(__file__).resolve().parents[1]
ALIASES_PATH = ROOT / "data" / "aliases.yaml"

# Тип сущности → префикс ID. System, Threat и Risk префикса не имеют и в граф
# не попадают (ADR-0004, п. 5): ID для них придумывать нельзя.
TYPE_PREFIX: dict[str, str] = {
    "Host": "asset",
    "Service": "asset",
    "Application": "asset",
    "Database": "asset",
    "Account": "asset",
    "NetworkDevice": "asset",
    "Zone": "zone",
    "DataCategory": "cat",
    "Control": "ctl",
    "ControlImplementation": "ci",
    "Evidence": "ev",
    "Requirement": "req",
}
ASSET_TYPES = frozenset(name for name, prefix in TYPE_PREFIX.items() if prefix == "asset")
# Обратное соответствие для типов, которые префикс определяет однозначно.
PREFIX_TYPE: dict[str, str] = {
    prefix: type_ for type_, prefix in TYPE_PREFIX.items() if prefix != "asset"
}
# `cat:` и `ctl:` по контракту ID не допускают дефис (AGENTS, таблица ID).
NO_HYPHEN_PREFIXES = frozenset({"cat", "ctl"})

# Префиксы, которые участвуют в правилах (docs/04). Авто-ID для них считается
# догадкой: правило, привязанное к canonical-ID, иначе молча сработает не на том.
CANONICAL_PREFIXES = frozenset({"zone", "cat", "ctl", "req"})

# Документы пишут идентификатор прямо в названии: «Веб-сервер nginx (asset:nginx-s2)».
# Экстрактор переносит такую строку в `name` целиком, поэтому ID ищется в тексте.
_ID_TOKEN = re.compile(r"\b(asset|zone|ctl|cat|req|ci|ev):([A-Za-z0-9][A-Za-z0-9._-]*)")

_QUOTES = str.maketrans({char: None for char in "«»„\"'''`"})
_WORST = {"EXTRACTED": 0, "INFERRED": 1, "AMBIGUOUS": 2}
# Trailing slug: last whitespace-separated token that looks like a machine ID
# (ASCII, starts with a letter, contains at least one hyphen/dot/underscore).
# Matches "Веб-интерфейс web-s1" → "web-s1", but not "база данных реестра".
_TRAILING_SLUG = re.compile(r"(?:^|\s)([A-Za-z][A-Za-z0-9]*(?:[-._][A-Za-z0-9]+)+)$")


class ResolveError(Exception):
    """Таблица алиасов не прочитана или противоречит сама себе."""

    def __init__(self, subject: str, reason: str) -> None:
        super().__init__(f"{subject}: {reason}")
        self.subject = subject
        self.reason = reason


def normalize_name(name: str) -> str:
    """Ключ сравнения имён: регистр, ё, пробелы и кавычки не различаются."""
    return " ".join(name.translate(_QUOTES).casefold().replace("ё", "е").split())


# Предикаты, которыми модель описывает одно, а онтология — другое. Пара
# «предикат + тип объекта»: `implements` от внедрения меры к типу меры значит
# `instanceOf`, потому что `sec:implements` в онтологии — «мера закрывает
# требование».
_PREDICATE_FOR_TYPES: dict[tuple[str, str, str], str] = {
    ("implements", "ControlImplementation", "Control"): "instanceOf",
}


def name_variants(name: str) -> list[str]:
    """Нормализованное имя и его части без пояснения в скобках, по порядку доверия."""
    normalized = normalize_name(name)
    variants = [normalized]
    match = re.search(r"\(([^()]*)\)", name)
    if match is not None:
        outside = normalize_name(f"{name[: match.start()]} {name[match.end() :]}")
        inside = normalize_name(match.group(1))
        if outside and outside != normalized:
            variants.append(outside)
        if inside and inside != normalized:
            variants.append(inside)
    return variants


def trailing_slug(name: str) -> str | None:
    """Машиночитаемый ID в конце имени: «Веб-интерфейс web-s1» → «web-s1».

    Модель дописывает к описанию слаг из документа. Русское слово с дефисом
    («рабочая-станция») под паттерн не попадает: слаг — ASCII и начинается
    с буквы.
    """
    match = _TRAILING_SLUG.search(name.strip())
    return match.group(1) if match is not None else None


def split_id(name: str, type_: str) -> tuple[str, str | None]:
    """Отделить канонический ID от названия: «Имя (asset:x)» → («Имя», «asset:x»)."""
    prefix = TYPE_PREFIX.get(type_)
    if prefix is None:
        return name, None
    for match in _ID_TOKEN.finditer(name):
        candidate = match.group(0)
        if match.group(1) != prefix or not ID_PATTERNS[prefix].match(candidate):
            continue
        rest = " ".join(f"{name[: match.start()]} {name[match.end() :]}".split())
        rest = re.sub(r"[()\[\]]", " ", rest)
        rest = " ".join(rest.split()).strip(" -—,:;")
        return (rest or name), candidate
    return name, None


def _auto_id(name: str, type_: str) -> str:
    prefix = TYPE_PREFIX[type_]
    digest = hashlib.sha1(f"{name}|{type_}".encode()).hexdigest()[:8]
    separator = "" if prefix in NO_HYPHEN_PREFIXES else "-"
    return f"{prefix}:auto{separator}{digest}"


def _prefix_of(entity_id: str) -> str:
    return entity_id.partition(":")[0]


class AliasRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    canonical: EntityId
    type: EntityType | None = None
    aliases: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _type_matches_prefix(self) -> AliasRecord:
        prefix = _prefix_of(self.canonical)
        if self.type is None:
            if prefix == "asset":
                raise ValueError(f"{self.canonical}: для asset-алиаса нужен явный type")
            inferred = PREFIX_TYPE.get(prefix)
            if inferred is None:
                raise ValueError(f"{self.canonical}: тип не выводится из префикса {prefix}")
            object.__setattr__(self, "type", inferred)
            return self
        if TYPE_PREFIX.get(self.type) != prefix:
            raise ValueError(
                f"{self.canonical}: тип {self.type} не соответствует префиксу {prefix}"
            )
        return self


class AliasTable(BaseModel):
    """Соответствие «нормализованное имя + тип» → канонический ID."""

    model_config = ConfigDict(extra="forbid")

    records: list[AliasRecord] = Field(default_factory=list)
    _index: dict[tuple[str, str], str] = PrivateAttr(default_factory=dict)
    # Алиасы по типу, длинные раньше: имя модели часто длиннее алиаса.
    _by_type: dict[str, list[tuple[str, str]]] = PrivateAttr(default_factory=dict)

    @model_validator(mode="after")
    def _build_index(self) -> AliasTable:
        index: dict[tuple[str, str], str] = {}
        owners: dict[str, str] = {}
        for record in self.records:
            known_owner = owners.get(record.canonical)
            if known_owner is not None:
                raise ValueError(
                    f"{record.canonical}: запись объявлена дважды "
                    f"(имя {known_owner!r} и {record.aliases[0]!r}); "
                    "дополнительное имя — алиас в той же записи"
                )
            owners[record.canonical] = record.aliases[0]
            for alias in record.aliases:
                key = (normalize_name(alias), str(record.type))
                known = index.get(key)
                if known is not None and known != record.canonical:
                    raise ValueError(
                        f"алиас {key[0]!r} ({key[1]}) задан дважды: {known} и {record.canonical}"
                    )
                index[key] = record.canonical
        by_type: dict[str, list[tuple[str, str]]] = {}
        for (alias, type_), canonical in index.items():
            by_type.setdefault(type_, []).append((alias, canonical))
        for items in by_type.values():
            items.sort(key=lambda pair: (-len(pair[0]), pair[0]))
        self._index = index
        self._by_type = by_type
        return self

    def __len__(self) -> int:
        return len(self.records)

    @classmethod
    def load(cls, path: Path = ALIASES_PATH) -> AliasTable:
        """Прочитать `data/aliases.yaml`."""
        path = Path(path)
        if not path.is_file():
            raise ResolveError(str(path), "файл алиасов не найден")
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        except yaml.YAMLError as exc:
            raise ResolveError(str(path), f"не разобран YAML: {exc}") from exc
        if not isinstance(data, list):
            raise ResolveError(str(path), "ожидался список записей")
        try:
            return cls(records=data)
        except ValidationError as exc:
            error = exc.errors()[0]
            location = ".".join(str(part) for part in error["loc"])
            raise ResolveError(str(path), f"{location}: {error['msg']}") from exc
        except ValueError as exc:
            raise ResolveError(str(path), str(exc)) from exc

    def canonical_for(self, name: str, type_: str) -> str | None:
        """Канонический ID для имени и типа; `None`, если алиас не задан."""
        return self._index.get((normalize_name(name), type_))

    def canonical_by_prefix(self, name: str, type_: str) -> str | None:
        """Канонический ID по самому длинному алиасу в начале имени.

        Модель дописывает к готовому имени пояснение и ID актива: «Резервное
        копирование базы заявителей asset:db-pdn-s2 на asset:bkp-s2». Совпадение
        обрывается по границе слова, иначе «Резервное копирование баз» стало бы
        «Резервное копирование базы заявителей».
        """
        normalized = normalize_name(name)
        for alias, canonical in self._by_type.get(type_, []):
            if not normalized.startswith(alias):
                continue
            if len(normalized) > len(alias) and normalized[len(alias)].isalnum():
                continue
            return canonical
        return None

    def canonical_for_slug(self, slug: str) -> str | None:
        """Канонический ID для машиночитаемого слага без учёта типа.

        Используется, когда модель дописывает слаг к описанию («База данных
        db-s1», «Веб-интерфейс web-s1»), но объявляет неверный тип. Поиск идёт
        по всем типам из `ASSET_TYPES`; возвращает первое совпадение.
        """
        normalized = normalize_name(slug)
        for type_ in ASSET_TYPES:
            hit = self._index.get((normalized, type_))
            if hit is not None:
                return hit
        return None


class ResolvedRelation(BaseModel):
    """Связь с каноническими концами; ещё не утверждение графа."""

    model_config = ConfigDict(extra="forbid")

    subject: EntityId
    predicate: Predicate
    object: EntityId
    confidence: str = "EXTRACTED"
    source: SourceRef
    chunk_id: str = Field(min_length=1)


class ResolveResult(BaseModel):
    """Канонические сущности, связи и карта локальных ID."""

    model_config = ConfigDict(extra="forbid")

    entities: dict[str, Entity] = Field(default_factory=dict)
    relations: list[ResolvedRelation] = Field(default_factory=list)
    alias_index: dict[tuple[str, str], str] = Field(default_factory=dict)
    local_map: dict[tuple[str, str], str] = Field(default_factory=dict)
    ambiguous: list[str] = Field(default_factory=list)
    conflicts: list[dict[str, str]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class _Accumulator:
    """Накопитель одной канонической сущности до сборки `Entity`."""

    def __init__(self, entity_id: str, name: str, type_: str, *, auto_created: bool) -> None:
        self.id = entity_id
        self.auto_created = auto_created
        self.name = name
        self.type = type_
        self.attributes: dict[str, str | int | float | bool] = {}
        self.aliases: list[str] = []
        self.sources: list[SourceRef] = []
        self.confidence = "EXTRACTED"
        self.occurrences = 0
        self.from_name = False

    def add(self, item: Any, *, from_name: bool) -> None:
        self.occurrences += 1
        self.from_name = self.from_name or from_name
        if _WORST[item.confidence] > _WORST[self.confidence]:
            self.confidence = item.confidence
        if item.name != self.name and item.name not in self.aliases:
            self.aliases.append(item.name)
        key = (item.source.doc, item.source.quote, str(item.source.span))
        if all(
            (existing.doc, existing.quote, str(existing.span)) != key for existing in self.sources
        ):
            self.sources.append(item.source)

    def build(self) -> Entity:
        return Entity(
            id=self.id,
            type=self.type,
            name=self.name,
            attributes=self.attributes,
            aliases=self.aliases,
            confidence=self.confidence,
            sources=self.sources,
        )


def _seed(
    manifest: Manifest, aliases: AliasTable
) -> tuple[dict[tuple[str, str], str], dict[str, str], list[str]]:
    """Засеять индекс (активы манифеста, затем алиасы) и канонические имена."""
    index: dict[tuple[str, str], str] = {}
    names: dict[str, str] = {}
    warnings: list[str] = []
    for asset in manifest.assets:
        index[(normalize_name(asset.name), asset.type)] = asset.id
        names[asset.id] = asset.name
    for record in aliases.records:
        for alias in record.aliases:
            key = (normalize_name(alias), str(record.type))
            known = index.get(key)
            if known is not None and known != record.canonical:
                warnings.append(f"alias_conflict:{key[0]}:{key[1]}:{known}:{record.canonical}")
                continue
            index[key] = record.canonical
    return index, names, warnings


def resolve(
    extractions: list[ExtractionResult],
    manifest: Manifest,
    aliases: AliasTable,
) -> ResolveResult:
    """Свести ответы экстрактора к каноническим сущностям и связям."""
    index, seed_names, warnings = _seed(manifest, aliases)
    local_map: dict[tuple[str, str], str] = {}
    accumulators: dict[str, _Accumulator] = {}
    conflicts: list[dict[str, str]] = []

    ordered = sorted(extractions, key=lambda item: (item.document_id, item.chunk_id))
    for extraction in ordered:
        for entity in sorted(extraction.entities, key=lambda item: item.local_id):
            prefix = TYPE_PREFIX.get(entity.type)
            if prefix is None:
                warnings.append(f"unsupported_type:{entity.type}:{entity.local_id}")
                continue

            name, explicit = split_id(entity.name, entity.type)
            key = (normalize_name(name), entity.type)
            if explicit is None:
                variants = name_variants(name)
                hits = {
                    index[(variant, entity.type)]: variant
                    for variant in variants
                    if (variant, entity.type) in index
                }
                if len(hits) > 1:
                    warnings.append(
                        f"variant_conflict:{key[0]}:{entity.type}:"
                        + ",".join(variant for _, variant in sorted(hits.items()))
                    )
                if hits:
                    explicit = min(hits.items())[0]
                if explicit is None:
                    explicit = aliases.canonical_by_prefix(name, entity.type)
                # «База данных db-s1», «Веб-интерфейс web-s1» — модель дописывает
                # слаг к описанию и порой объявляет неверный тип. Ищем слаг по
                # всем asset-типам, не ограничиваясь объявленным.
                if explicit is None and entity.type in ASSET_TYPES:
                    slug = trailing_slug(name)
                    if slug is not None:
                        explicit = aliases.canonical_for_slug(slug)
            entity_id = explicit if explicit is not None else index.get(key)
            if entity_id is not None:
                from_name = False
                index.setdefault(key, entity_id)
            else:
                entity_id = _auto_id(key[0], entity.type)
                index[key] = entity_id
                from_name = True

            accumulator = accumulators.get(entity_id)
            if accumulator is None:
                accumulator = _Accumulator(
                    entity_id,
                    seed_names.get(entity_id, name),
                    entity.type,
                    auto_created=from_name,
                )
                accumulators[entity_id] = accumulator
            for name, value in sorted(entity.attributes.items()):
                kept = accumulator.attributes.get(name)
                if kept is None:
                    accumulator.attributes[name] = value
                elif kept != value:
                    conflicts.append(
                        {
                            "entity": entity_id,
                            "attribute": name,
                            "kept": str(kept),
                            "dropped": str(value),
                            "doc": extraction.document_id,
                        }
                    )
            accumulator.add(entity, from_name=from_name)
            local_map[(extraction.chunk_id, entity.local_id)] = entity_id

    ambiguous: list[str] = []
    for entity_id, accumulator in accumulators.items():
        prefix = _prefix_of(entity_id)
        if accumulator.auto_created and prefix in CANONICAL_PREFIXES:
            accumulator.confidence = "AMBIGUOUS"
            warnings.append(f"unmatched_canonical:{entity_id}")
        elif accumulator.occurrences > 1 and accumulator.from_name:
            accumulator.confidence = "AMBIGUOUS"

    by_name: dict[str, set[str]] = {}
    for entity_id, accumulator in accumulators.items():
        by_name.setdefault(normalize_name(accumulator.name), set()).add(entity_id)
    for name, entity_ids in by_name.items():
        types = {accumulators[entity_id].type for entity_id in entity_ids}
        if len(types) < 2:
            continue
        for entity_id in entity_ids:
            accumulators[entity_id].confidence = "AMBIGUOUS"
        warnings.append(f"name_collision:{name}:{len(entity_ids)}")

    entities = {entity_id: accumulator.build() for entity_id, accumulator in accumulators.items()}
    for entity_id, entity in entities.items():
        if entity.confidence == "AMBIGUOUS":
            ambiguous.append(entity_id)

    # Локальные ID живут в пределах документа, а не чанка: реальный экстрактор
    # связывает сущность из одного чанка со ссылкой на сущность из соседнего.
    document_scope: dict[tuple[str, str], set[str]] = {}
    for (chunk_id, local_id), entity_id in local_map.items():
        document_scope.setdefault((chunk_id.split("#")[0], local_id), set()).add(entity_id)

    def endpoint(extraction: ExtractionResult, local_id: str) -> str | None:
        found = local_map.get((extraction.chunk_id, local_id))
        if found is not None:
            return found
        candidates = document_scope.get((extraction.document_id, local_id), set())
        if len(candidates) == 1:
            return next(iter(candidates))
        return None

    relations: list[ResolvedRelation] = []
    for extraction in ordered:
        for relation in extraction.relations:
            subject = endpoint(extraction, relation.from_)
            target = endpoint(extraction, relation.to)
            ends = f"{relation.from_}->{relation.predicate}->{relation.to}"
            if subject is None or target is None:
                clashes = [
                    local
                    for local in (relation.from_, relation.to)
                    if len(document_scope.get((extraction.document_id, local), set())) > 1
                ]
                if clashes:
                    warnings.append(
                        f"ambiguous_endpoint:{extraction.chunk_id}:{ends}:{','.join(clashes)}"
                    )
                else:
                    warnings.append(f"dangling_relation:{extraction.chunk_id}:{ends}")
                continue
            if subject == target:
                warnings.append(f"self_relation:{extraction.chunk_id}:{ends}")
                continue
            predicate = _PREDICATE_FOR_TYPES.get(
                (
                    relation.predicate,
                    accumulators[subject].type,
                    accumulators[target].type,
                ),
                relation.predicate,
            )
            relations.append(
                ResolvedRelation(
                    subject=subject,
                    predicate=predicate,
                    object=target,
                    confidence=relation.confidence,
                    source=relation.source,
                    chunk_id=extraction.chunk_id,
                )
            )

    relations.sort(
        key=lambda item: (
            item.subject,
            item.predicate,
            item.object,
            item.source.doc,
            item.source.quote,
        )
    )
    conflicts.sort(key=lambda item: (item["entity"], item["attribute"], item["doc"]))
    ambiguous.sort()
    warnings.sort()

    return ResolveResult(
        entities=entities,
        relations=relations,
        alias_index=index,
        local_map=local_map,
        ambiguous=ambiguous,
        conflicts=conflicts,
        warnings=warnings,
    )


__all__ = [
    "ALIASES_PATH",
    "AliasRecord",
    "AliasTable",
    "ResolveError",
    "ResolveResult",
    "ResolvedRelation",
    "normalize_name",
    "resolve",
]
