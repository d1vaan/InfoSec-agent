"""Gold-граф S1: артефакт ручной разметки, а не вывод механизма.

Проверяем то, что можно проверить машинно: термины только из онтологии, у
сущности один тип и одно имя, связь соединяет размеченные узлы, каждая мера
внедрения имеет `instanceOf`/`protects`/`evidencedBy`, ID активов и
доказательств встречаются в тексте корпуса, имена не расходятся с
`data/aliases.yaml`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF

from agent.resolve import AliasTable, normalize_name

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "data" / "gold" / "S1.ttl"
S1_DOCS = ROOT / "data" / "scenarios" / "S1" / "docs"

SEC = "https://uniit.ru/ontology/sec#"
ID_BASE = "https://uniit.ru/id/"

ENTITY_TYPES = {
    "Zone",
    "Host",
    "Service",
    "Application",
    "Database",
    "Account",
    "NetworkDevice",
    "DataCategory",
    "Control",
    "ControlImplementation",
    "Evidence",
}
RELATION_PREDICATES = {
    "inZone",
    "hosts",
    "runsOn",
    "processes",
    "instanceOf",
    "protects",
    "evidencedBy",
}


@pytest.fixture(scope="module")
def gold() -> Graph:
    assert GOLD.is_file(), f"gold-граф не найден: {GOLD}"
    graph = Graph()
    graph.parse(GOLD, format="turtle")
    return graph


def local(term: URIRef) -> str:
    """`https://uniit.ru/id/asset/web-s1` → `asset:web-s1`."""
    value = str(term)
    if value.startswith(ID_BASE):
        prefix, _, rest = value[len(ID_BASE) :].partition("/")
        return f"{prefix}:{rest}"
    if value.startswith(SEC):
        return f"sec:{value[len(SEC) :]}"
    return value


def entities(gold: Graph) -> set[URIRef]:
    return {node for node in gold.subjects(RDF.type, None) if isinstance(node, URIRef)}


def typed(gold: Graph, type_name: str) -> set[URIRef]:
    return {node for node in gold.subjects(RDF.type, URIRef(SEC + type_name))}


def test_gold_uses_only_ontology_terms(gold: Graph) -> None:
    for node, type_ in gold.subject_objects(RDF.type):
        assert str(type_).startswith(SEC), f"{local(node)}: чужой класс {type_}"
        assert str(type_)[len(SEC) :] in ENTITY_TYPES, f"класс вне gold-схемы: {type_}"
    for predicate in set(gold.predicates()):
        if predicate == RDF.type:
            continue
        assert str(predicate).startswith(SEC), f"чужое свойство {predicate}"
        name = str(predicate)[len(SEC) :]
        assert name in RELATION_PREDICATES | {"name"}, f"свойство вне gold-схемы: {name}"


def test_gold_has_no_statements_or_documents(gold: Graph) -> None:
    """Gold — факты из текста, без реификации и служебных узлов документов."""
    assert not typed(gold, "Statement")
    assert not typed(gold, "Document")
    assert not list(gold.triples((None, URIRef(SEC + "quote"), None)))
    assert not list(gold.triples((None, URIRef(ID_BASE + "doc/"), None)))


def test_entity_has_single_type_and_name(gold: Graph) -> None:
    for node in entities(gold):
        types = list(gold.objects(node, RDF.type))
        assert len(types) == 1, f"{local(node)}: типов {len(types)}"
        names = list(gold.objects(node, URIRef(SEC + "name")))
        assert len(names) == 1, f"{local(node)}: имён {len(names)}"
        assert isinstance(names[0], Literal) and str(names[0]).strip()


def test_relations_connect_marked_entities(gold: Graph) -> None:
    known = entities(gold)
    for predicate, subject, obj in gold.triples((None, None, None)):
        name = str(predicate)[len(SEC) :] if str(predicate).startswith(SEC) else None
        if name not in RELATION_PREDICATES:
            continue
        assert subject in known, f"{local(subject)}: субъект связи не размечен"
        assert obj in known and isinstance(obj, URIRef), f"{local(obj)}: объект связи не размечен"


def test_every_control_implementation_is_complete(gold: Graph) -> None:
    """Мера без типа, защищаемого актива или доказательства — недоделанная разметка."""
    instance_of = URIRef(SEC + "instanceOf")
    protects = URIRef(SEC + "protects")
    evidenced_by = URIRef(SEC + "evidencedBy")
    implementations = typed(gold, "ControlImplementation")
    assert len(implementations) == 13
    for node in implementations:
        assert list(gold.objects(node, instance_of)), f"{local(node)}: нет instanceOf"
        assert list(gold.objects(node, protects)), f"{local(node)}: нет protects"
        assert list(gold.objects(node, evidenced_by)), f"{local(node)}: нет evidencedBy"
        control = next(gold.objects(node, instance_of))
        assert control in typed(gold, "Control"), f"{local(node)}: instanceOf не Control"
        for asset in gold.objects(node, protects):
            assert asset in typed(gold, "Host") | typed(gold, "Service") | typed(
                gold, "Application"
            ) | typed(gold, "Database") | typed(gold, "NetworkDevice"), (
                f"{local(node)}: protects не актив"
            )
        for evidence in gold.objects(node, evidenced_by):
            assert evidence in typed(gold, "Evidence"), f"{local(node)}: evidencedBy не Evidence"


def test_assets_have_zone_and_type(gold: Graph) -> None:
    in_zone = URIRef(SEC + "inZone")
    assets = set()
    for type_name in ("Host", "Service", "Application", "Database", "NetworkDevice"):
        assets |= typed(gold, type_name)
    assert len(assets) == 10
    for asset in assets:
        zones = list(gold.objects(asset, in_zone))
        assert len(zones) == 1, f"{local(asset)}: зон {len(zones)}"
        assert zones[0] in typed(gold, "Zone"), f"{local(asset)}: inZone не Zone"


def test_asset_and_evidence_ids_appear_in_corpus(gold: Graph) -> None:
    """ID из gold не придуманы: они дословно есть в документах сценария."""
    corpus = " ".join(
        " ".join(path.read_text(encoding="utf-8").split()) for path in sorted(S1_DOCS.glob("*.md"))
    )
    checked = 0
    for type_name in ("Host", "Service", "Application", "Database", "NetworkDevice", "Evidence"):
        for node in typed(gold, type_name):
            assert local(node) in corpus, f"{local(node)}: нет в тексте корпуса"
            checked += 1
    assert checked == 18, f"ожидалось 10 активов и 8 доказательств, проверено {checked}"


def test_names_match_alias_table(gold: Graph) -> None:
    table = AliasTable.load()
    gold_names = {
        local(node): str(name) for node, name in gold.subject_objects(URIRef(SEC + "name"))
    }
    aliases_of = {
        record.canonical: {normalize_name(alias) for alias in record.aliases}
        for record in table.records
    }
    compared = 0
    for entity_id, name in gold_names.items():
        if entity_id.split(":")[0] not in {"asset", "ci", "ev"}:
            continue
        assert entity_id in aliases_of, f"{entity_id}: нет в data/aliases.yaml"
        assert normalize_name(name) in aliases_of[entity_id], (
            f"{entity_id}: имя {name!r} не объявлено алиасом"
        )
        compared += 1
    assert compared == 31, f"сверено {compared} имён из 31 (10 + 13 + 8)"


def test_gold_size_is_within_expected_bounds(gold: Graph) -> None:
    total = len(gold)
    facts = (
        len(typed(gold, "Zone"))
        + len(typed(gold, "Control"))
        + len(typed(gold, "DataCategory"))
        + len(typed(gold, "Evidence"))
    )
    assert facts == 22, f"зон/мер/категорий/доказательств: {facts}"
    assert 140 <= total <= 160, f"троек в gold: {total}"


def test_gold_zones_are_used_by_assets(gold: Graph) -> None:
    """Лишняя зона в gold искажает entity recall: в файл попадает только нужное."""
    used = {zone for zone in gold.objects(None, URIRef(SEC + "inZone"))}
    declared = typed(gold, "Zone")
    assert used == declared, f"зоны без активов: {[local(z) for z in declared - used]}"
