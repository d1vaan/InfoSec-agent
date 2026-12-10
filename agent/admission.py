"""Приёмка ответа экстрактора: нарушение словаря отбивается, а не переводится (ADR-0013).

Проверки выводятся из `ontology/core.ttl` (`rdfs:domain`/`rdfs:range` с учётом
`rdfs:subClassOf`), `ontology/shapes.ttl` и `rules/fstec17-core.yaml`. Меняется
онтология или каталог — меняется приёмка; таблиц синонимов здесь нет.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field
from rdflib import Graph, URIRef
from rdflib.collection import Collection as RdfList
from rdflib.namespace import OWL, RDF, RDFS

from agent.models import ExtractedEntity, ExtractedRelation, ExtractionResult, Predicate
from agent.resolve import TYPE_PREFIX

ROOT = Path(__file__).resolve().parents[1]
ONTOLOGY_PATH = ROOT / "ontology" / "core.ttl"
SHAPES_PATH = ROOT / "ontology" / "shapes.ttl"
RULES_PATH = ROOT / "rules" / "fstec17-core.yaml"

SH = "http://www.w3.org/ns/shacl#"
VIOLATION = URIRef(f"{SH}Violation")
# Диапазон `applicableTo`: требование применимо к любому классу онтологии.
ANY_CLASS = "owl:Class"

Level = Literal[1, 2]
CheckName = Literal["status", "domain_range", "link_cardinality"]

# Идентификатор вида `asset:portal-s2` ссылается на актив; точный подтип из
# префикса не выводится, поэтому берётся общий класс `Asset`.
PREFIX_CLASS: dict[str, str] = {
    "asset": "Asset",
    **{prefix: name for name, prefix in TYPE_PREFIX.items() if prefix != "asset"},
}


def _local(iri: object) -> str:
    """Локальное имя IRI: `sec:Host` → `Host`, `owl:Class` остаётся с префиксом."""
    if iri == OWL.Class:
        return ANY_CLASS
    text = str(iri)
    return text.rsplit("#", 1)[-1].rstrip("/").rsplit("/", 1)[-1]


def _ru(labels: dict[str, str], name: str) -> str:
    """Подпись класса/предиката для сообщения переспроса, со строчной буквы."""
    if name == ANY_CLASS:
        return "класс объектов"
    label = labels.get(name, name)
    return label[0].lower() + label[1:] if label else name


@dataclass(frozen=True)
class Ontology:
    """То, что приёмке нужно знать про онтологию: иерархия классов и границы связей."""

    parents: dict[str, str]
    domains: dict[str, str]
    ranges: dict[str, str]
    labels: dict[str, str]

    def is_a(self, actual: str, expected: str) -> bool:
        """Является ли `actual` тем же классом или его потомком."""
        if expected == ANY_CLASS:
            return True
        seen: set[str] = set()
        node: str | None = actual
        while node is not None and node not in seen:
            if node == expected:
                return True
            seen.add(node)
            node = self.parents.get(node)
        return False

    def predicates_for(self, domain: str, range_: str) -> list[str]:
        """Предикаты, которыми законно связать пару типов; порядок — порядок словаря."""
        return [
            name
            for name in get_args(Predicate)
            if name in self.domains
            and self.is_a(domain, self.domains[name])
            and self.is_a(range_, self.ranges[name])
        ]


@lru_cache(maxsize=1)
def ontology(path: Path = ONTOLOGY_PATH) -> Ontology:
    """Классы, связи и подписи из `core.ttl`."""
    graph = Graph()
    graph.parse(path, format="turtle")
    parents = {
        _local(subject): _local(obj) for subject, obj in graph.subject_objects(RDFS.subClassOf)
    }
    labels = {
        _local(subject): str(label)
        for subject, label in graph.subject_objects(RDFS.label)
        if getattr(label, "language", None) == "ru"
    }
    domains: dict[str, str] = {}
    ranges: dict[str, str] = {}
    for prop in graph.subjects(RDF.type, OWL.ObjectProperty):
        domain = next(graph.objects(prop, RDFS.domain), None)
        range_ = next(graph.objects(prop, RDFS.range), None)
        if domain is None or range_ is None:
            continue
        domains[_local(prop)] = _local(domain)
        ranges[_local(prop)] = _local(range_)
    return Ontology(parents=parents, domains=domains, ranges=ranges, labels=labels)


def predicate_types(path: Path = ONTOLOGY_PATH) -> dict[str, tuple[str, str]]:
    """Допустимая пара (субъект, объект) для каждого предиката словаря."""
    onto = ontology(path)
    return {
        name: (onto.domains[name], onto.ranges[name])
        for name in get_args(Predicate)
        if name in onto.domains and name in onto.ranges
    }


def hints_for(domain: str, range_: str, path: Path = ONTOLOGY_PATH) -> list[str]:
    """Чем законно связать эту пару типов — подсказка для переспроса."""
    return ontology(path).predicates_for(domain, range_)


@dataclass(frozen=True)
class LinkRule:
    """Требование shapes.ttl к связи узла: сколько значений и на какой класс."""

    path: str
    min_count: int
    max_count: int | None
    target: str | None


@dataclass(frozen=True)
class ShapeRules:
    """Ограничения shapes.ttl, применимые к ответу экстрактора."""

    links: dict[str, tuple[LinkRule, ...]]
    closed: dict[str, tuple[tuple[str, tuple[str, ...]], ...]]


def _int_or_none(graph: Graph, node: object, predicate: str) -> int | None:
    value = next(graph.objects(node, URIRef(f"{SH}{predicate}")), None)
    return None if value is None else int(value)


def _list_values(graph: Graph, node: object) -> tuple[str, ...]:
    if node is None:
        return ()
    try:
        return tuple(str(item) for item in RdfList(graph, node))
    except (TypeError, ValueError):
        return ()


@lru_cache(maxsize=1)
def shape_rules(path: Path = SHAPES_PATH) -> ShapeRules:
    """Только ограничения уровня `sh:Violation`: предупреждения — не повод отбраковывать."""
    graph = Graph()
    graph.parse(path, format="turtle")
    links: dict[str, list[LinkRule]] = {}
    closed: dict[str, list[tuple[str, tuple[str, ...]]]] = {}

    for shape in graph.subjects(RDF.type, URIRef(f"{SH}NodeShape")):
        shape_severity = next(graph.objects(shape, URIRef(f"{SH}severity")), VIOLATION)
        targets = [_local(item) for item in graph.objects(shape, URIRef(f"{SH}targetClass"))]
        if not targets:
            continue
        for node in graph.objects(shape, URIRef(f"{SH}property")):
            severity = next(graph.objects(node, URIRef(f"{SH}severity")), shape_severity)
            if severity != VIOLATION:
                continue
            raw_path = next(graph.objects(node, URIRef(f"{SH}path")), None)
            if raw_path is None:  # sh:sparql — не про шаг приёмки
                continue
            name = _local(raw_path)
            values = _list_values(graph, next(graph.objects(node, URIRef(f"{SH}in")), None))
            if values:
                for target in targets:
                    closed.setdefault(target, []).append((name, values))
                continue
            target_class = next(graph.objects(node, URIRef(f"{SH}class")), None)
            rule = LinkRule(
                path=name,
                min_count=_int_or_none(graph, node, "minCount") or 0,
                max_count=_int_or_none(graph, node, "maxCount"),
                target=None if target_class is None else _local(target_class),
            )
            for target in targets:
                links.setdefault(target, []).append(rule)

    return ShapeRules(
        links={key: tuple(value) for key, value in links.items()},
        closed={key: tuple(value) for key, value in closed.items()},
    )


def status_values(path: Path = SHAPES_PATH) -> tuple[str, ...]:
    """Закрытый список статусов внедрения меры из `ControlImplementationShape`."""
    values = shape_rules(path).closed.get("ControlImplementation", ())
    for name, allowed in values:
        if name == "status":
            return allowed
    return ()


STATUS_VALUES: tuple[str, ...] = status_values()


@lru_cache(maxsize=1)
def known_control_codes(path: Path = RULES_PATH) -> frozenset[str]:
    """Коды мер из каталога правил; пустое множество — каталог не прочитан, проверка молчит."""
    try:
        payload = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return frozenset()
    rules = payload.get("rules") if isinstance(payload, dict) else None
    if not isinstance(rules, list):
        return frozenset()
    codes = {
        str(rule["require"]["control"])
        for rule in rules
        if isinstance(rule, dict) and isinstance(rule.get("require"), dict)
    }
    return frozenset(code for code in codes if code)


class Violation(BaseModel):
    """Одно нарушение приёмки: что не так и чем это грозит."""

    model_config = ConfigDict(extra="forbid")

    check: CheckName
    level: Level
    target: str = Field(min_length=1)
    message: str = Field(min_length=1)


class AdmissionReport(BaseModel):
    """Итог приёмки: что отброшено, что чинить переспросом, что осталось."""

    model_config = ConfigDict(extra="forbid")

    result: ExtractionResult
    violations: list[Violation] = Field(default_factory=list)
    dropped_relations: tuple[str, ...] = ()
    dropped_entities: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def refused(self) -> bool:
        """Уровень 1: ответ нельзя использовать частично."""
        return any(item.level == 1 for item in self.violations)

    @property
    def retry_hint(self) -> str:
        """Текст для переспроса: только то, что модель может починить сама."""
        return "\n".join(item.message for item in self.violations if item.level == 2)


def _endpoint_type(name: str, types: dict[str, str]) -> str | None:
    """Тип конца связи: по сущности чанка или по префиксу канонического ID."""
    if name in types:
        return types[name]
    prefix, sep, _ = name.partition(":")
    if not sep:
        return None
    return PREFIX_CLASS.get(prefix)


def _relation_message(onto: Ontology, subject: str, predicate: str, object_: str, link: str) -> str:
    allowed = onto.predicates_for(subject, object_)
    pair = f"{_ru(onto.labels, subject)} → {_ru(onto.labels, object_)}"
    if allowed:
        head = f"Связь «{pair}» выражается только {', '.join(allowed)}."
    else:
        head = f"В онтологии нет предиката для пары «{pair}»."
    used = (
        f"{predicate} («{_ru(onto.labels, predicate)}») связывает "
        f"«{_ru(onto.labels, onto.domains[predicate])}» "
        f"с «{_ru(onto.labels, onto.ranges[predicate])}»."
    )
    return f"{head}\n{used}\nПовтори ответ, заменив предикат у связи {link}."


def _check_status(
    entry: ExtractedEntity,
    closed: tuple[tuple[str, tuple[str, ...]], ...],
    violations: list[Violation],
) -> None:
    for name, allowed in closed:
        value = entry.attributes.get(name)
        if value is None:
            violations.append(
                Violation(
                    check="status",
                    level=1,
                    target=entry.local_id,
                    message=(
                        f"{entry.local_id}: обязательное поле «{name}» не заполнено"
                        f" (допустимо: {', '.join(allowed)})"
                    ),
                )
            )
            continue
        if str(value) in allowed:
            continue
        violations.append(
            Violation(
                check="status",
                level=1,
                target=entry.local_id,
                message=(
                    f"{entry.local_id}: статус «{value}» вне словаря"
                    f" (допустимо: {', '.join(allowed)}); если документ состояние прямо"
                    " не называет, ставь unconfirmed и исходную фразу в status_text"
                ),
            )
        )


def check_admission(
    result: ExtractionResult,
    *,
    known_controls: Collection[str] | None = None,
) -> AdmissionReport:
    """Проверить ответ по онтологии: уровень 1 — отказ чанка, уровень 2 — строка."""
    onto = ontology()
    rules = shape_rules()
    types = {item.local_id: item.type for item in result.entities}
    violations: list[Violation] = []
    warnings = list(result.warnings)

    # Уровень 1: закрытые значения полей.
    for entry in result.entities:
        closed = rules.closed.get(entry.type, ())
        if closed:
            _check_status(entry, closed, violations)

    # Уровень 2: концы связи должны попадать в domain/range предиката.
    kept: list[ExtractedRelation] = []
    dropped_relations: list[str] = []
    for relation in result.relations:
        domain = onto.domains.get(relation.predicate)
        range_ = onto.ranges.get(relation.predicate)
        subject = _endpoint_type(relation.from_, types)
        object_ = _endpoint_type(relation.to, types)
        if domain is None or range_ is None or subject is None or object_ is None:
            kept.append(relation)
            continue
        if onto.is_a(subject, domain) and onto.is_a(object_, range_):
            kept.append(relation)
            continue
        link = f"{relation.from_} → {relation.to}"
        key = f"{relation.from_}:{relation.predicate}:{relation.to}"
        violations.append(
            Violation(
                check="domain_range",
                level=2,
                target=key,
                message=_relation_message(onto, subject, relation.predicate, object_, link),
            )
        )
        dropped_relations.append(key)
        warnings.append(f"admission_dropped:rel:{key}")

    # Уровень 2: идентифицирующая связь узла (в shapes.ttl у неё задан sh:maxCount).
    dropped_entities: list[str] = []
    for entry in result.entities:
        for rule in rules.links.get(entry.type, ()):
            if rule.max_count is None:
                continue
            count = sum(
                1
                for relation in kept
                if relation.from_ == entry.local_id and relation.predicate == rule.path
            )
            if rule.min_count <= count <= rule.max_count:
                continue
            dropped_entities.append(entry.local_id)
            warnings.append(f"admission_dropped:entity:{entry.local_id}")
            violations.append(
                Violation(
                    check="link_cardinality",
                    level=2,
                    target=entry.local_id,
                    message=(
                        f"{entry.local_id}: связей «{_ru(onto.labels, rule.path)}» "
                        f"{count}, а должно быть от {rule.min_count} до {rule.max_count};"
                        " узел непонятно к чему отнести"
                    ),
                )
            )
            break

    # Код меры вне каталога — вопрос роста онтологии, а не ошибка модели.
    codes = known_control_codes() if known_controls is None else frozenset(known_controls)
    if codes:
        for entry in result.entities:
            if entry.type != "Control":
                continue
            code = entry.attributes.get("code")
            if code is None or str(code) in codes:
                continue
            warnings.append(f"control_code_unknown:{code}")

    dropped = set(dropped_entities)
    entities = [item for item in result.entities if item.local_id not in dropped]
    relations = [item for item in kept if item.from_ not in dropped and item.to not in dropped]
    cleaned = result.model_copy(
        update={"entities": entities, "relations": relations, "warnings": warnings}
    )
    return AdmissionReport(
        result=cleaned,
        violations=violations,
        dropped_relations=tuple(dropped_relations),
        dropped_entities=tuple(dict.fromkeys(dropped_entities)),
        warnings=tuple(warnings[len(result.warnings) :]),
    )


def iter_drop_warnings(warnings: Iterable[str]) -> Iterable[str]:
    """Предупреждения приёмки: всё, что отброшено по дороге в граф."""
    return (item for item in warnings if item.startswith("admission_dropped:"))


__all__ = [
    "PREFIX_CLASS",
    "STATUS_VALUES",
    "AdmissionReport",
    "Ontology",
    "ShapeRules",
    "Violation",
    "check_admission",
    "hints_for",
    "iter_drop_warnings",
    "known_control_codes",
    "ontology",
    "predicate_types",
    "shape_rules",
    "status_values",
]
