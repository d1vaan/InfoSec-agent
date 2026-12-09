"""Контракт U-09: ResolveResult → тройки RDF + реифицированные Statement."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from agent.extract import extract_chunk, extraction_schema
from agent.graph import MaterializeStats, materialize, statement_id
from agent.ingest import ingest_scenario
from agent.llm.client import RecordedClient
from agent.models import Document, Entity, Manifest
from agent.resolve import AliasTable, ResolvedRelation, ResolveResult, resolve
from agent.store import open_store

ROOT = Path(__file__).resolve().parents[1]
S9 = ROOT / "data" / "scenarios" / "S9"
FIXTURES = ROOT / "data" / "fixtures" / "llm" / "extract-v1" / "S9"
GOLDEN = ROOT / "data" / "fixtures" / "graph" / "S9.expected.ttl"

RUN_DATE = date(2026, 12, 9)
DOC_QUOTE = "База данных `db-pdn-s2` размещена в демилитаризованной зоне `zone:dmz`."
DOC_IRI = "https://uniit.ru/id/doc/registry"


@pytest.fixture(scope="module")
def scenario():
    ingested = ingest_scenario(S9)
    client = RecordedClient(FIXTURES)
    extractions = [
        extract_chunk(chunk, client, schema=extraction_schema()) for chunk in ingested.chunks
    ]
    resolved = resolve(extractions, ingested.manifest, AliasTable.load())
    documents = {document.id: document for document in ingested.documents}
    return resolved, documents, ingested.manifest


def document(doc_id: str, path: str) -> Document:
    """Минимальный документ для синтетических случаев."""

    return Document(id=doc_id, path=path, kind="registry", text="текст", meta={})


def nodes_without_type(store) -> list[str]:
    rows = store.query("SELECT ?node WHERE { ?node ?p ?o . FILTER NOT EXISTS { ?node a ?type } }")
    return sorted({row["node"] for row in rows})


def statements(store) -> list[dict[str, str]]:
    return store.query(
        "SELECT ?stmt ?subject ?predicate ?object WHERE {"
        "  ?stmt a sec:Statement ;"
        "        rdf:subject ?subject ;"
        "        rdf:predicate ?predicate ;"
        "        rdf:object ?object ."
        "}"
    )


def statements_of(store, subject: str, predicate: str) -> list[dict[str, str]]:
    return [
        row
        for row in statements(store)
        if row["subject"].endswith(subject) and row["predicate"].endswith(predicate)
    ]


# --- statement_id ---------------------------------------------------------


def test_statement_id_is_deterministic() -> None:
    first = statement_id("asset:db-pdn-s2", "inZone", "zone:dmz", "doc:registry", DOC_QUOTE)
    second = statement_id("asset:db-pdn-s2", "inZone", "zone:dmz", "doc:registry", DOC_QUOTE)

    assert first == second


def test_statement_id_shape() -> None:
    value = statement_id("asset:db-pdn-s2", "inZone", "zone:dmz", "doc:registry", DOC_QUOTE)

    assert value.startswith("stmt:")
    assert len(value) == len("stmt:") + 16
    assert all(char in "0123456789abcdef" for char in value.removeprefix("stmt:"))


def test_statement_id_depends_on_every_part() -> None:
    base = ("asset:db-pdn-s2", "inZone", "zone:dmz", "doc:registry", DOC_QUOTE)

    variants = [
        ("asset:other", *base[1:]),
        (base[0], "processes", *base[2:]),
        (base[0], base[1], "zone:lan", *base[3:]),
        (base[0], base[1], base[2], "doc:other", base[4]),
        (*base[:4], DOC_QUOTE + " "),
    ]

    ids = {statement_id(*base), *(statement_id(*variant) for variant in variants)}

    assert len(ids) == len(variants) + 1


# --- сущности -------------------------------------------------------------


def test_entities_become_typed_nodes(scenario) -> None:
    resolved, documents, manifest = scenario
    store = open_store(backend="memory")

    stats = materialize(resolved, documents, manifest, store, run_date=RUN_DATE)

    assert stats.entities == 4
    rows = store.query("SELECT ?entity ?type ?name WHERE { ?entity a ?type ; sec:name ?name }")
    assert len(rows) == 4

    database = store.query(
        "SELECT ?name WHERE {{ <{}> a sec:Database ; sec:name ?name }}".format(
            "https://uniit.ru/id/asset/db-pdn-s2"
        )
    )
    assert database == [{"name": "База данных сведений о получателях выплат"}]


def test_zone_is_the_ontology_individual(scenario) -> None:
    resolved, documents, manifest = scenario
    store = open_store(backend="memory")

    materialize(resolved, documents, manifest, store, run_date=RUN_DATE)

    rows = store.query("SELECT ?zone WHERE { ?zone a sec:Zone ; sec:name ?name }")

    assert [row["zone"] for row in rows] == ["https://uniit.ru/ontology/zone#dmz"]


def test_every_node_has_type(scenario) -> None:
    resolved, documents, manifest = scenario
    store = open_store(backend="memory")

    materialize(resolved, documents, manifest, store, run_date=RUN_DATE)

    assert nodes_without_type(store) == []


def test_known_attribute_is_materialized(scenario) -> None:
    resolved, documents, manifest = scenario
    updated = resolved.model_copy(
        update={
            "entities": {
                entity_id: entity.model_copy(
                    update={"attributes": {**entity.attributes, "status": "implemented"}}
                )
                for entity_id, entity in resolved.entities.items()
            }
        }
    )
    store = open_store(backend="memory")

    stats = materialize(updated, documents, manifest, store, run_date=RUN_DATE)

    assert stats.warnings == []
    rows = store.query(
        "SELECT ?value WHERE { <https://uniit.ru/id/asset/db-pdn-s2> sec:status ?value }"
    )
    assert rows == [{"value": "implemented"}]


def test_unknown_attribute_is_skipped_with_warning(scenario) -> None:
    resolved, documents, manifest = scenario
    entity = resolved.entities["asset:db-pdn-s2"]
    updated = resolved.model_copy(
        update={
            "entities": {
                **resolved.entities,
                entity.id: entity.model_copy(
                    update={"attributes": {"dbms": "PostgreSQL 15", "internet_facing": False}}
                ),
            }
        }
    )
    store = open_store(backend="memory")

    stats = materialize(updated, documents, manifest, store, run_date=RUN_DATE)

    assert stats.warnings == [
        "unknown_attribute:asset:db-pdn-s2:dbms",
        "unknown_attribute:asset:db-pdn-s2:internet_facing",
    ]
    assert store.query("SELECT ?v WHERE { ?s sec:dbms ?v }") == []


# --- утверждения ----------------------------------------------------------


def test_relations_become_direct_triples(scenario) -> None:
    resolved, documents, manifest = scenario
    store = open_store(backend="memory")

    stats = materialize(resolved, documents, manifest, store, run_date=RUN_DATE)

    assert stats.statements == 3
    rows = store.query(
        "SELECT ?zone WHERE { <https://uniit.ru/id/asset/db-pdn-s2> sec:inZone ?zone }"
    )
    assert rows == [{"zone": "https://uniit.ru/ontology/zone#dmz"}]


def test_statement_carries_provenance(scenario) -> None:
    resolved, documents, manifest = scenario
    store = open_store(backend="memory")

    materialize(resolved, documents, manifest, store, run_date=RUN_DATE)

    rows = statements_of(store, "asset/db-pdn-s2", "inZone")

    assert len(rows) == 1
    detail = store.query(
        f"SELECT ?recorded ?doc ?conf ?quote WHERE {{"
        f"  <{rows[0]['stmt']}> sec:recordedAt ?recorded ;"
        f"                     sec:assertedBy ?doc ;"
        f"                     sec:confidence ?conf ;"
        f"                     sec:quote ?quote ."
        f"}}"
    )
    assert detail == [
        {
            "recorded": "2026-12-09",
            "doc": "https://uniit.ru/id/doc/registry",
            "conf": "EXTRACTED",
            "quote": DOC_QUOTE,
        }
    ]


def test_document_date_wins_over_run_date(scenario) -> None:
    resolved, documents, manifest = scenario
    document = documents["doc:registry"].model_copy(update={"date": date(2025, 3, 1)})
    store = open_store(backend="memory")

    materialize(resolved, {"doc:registry": document}, manifest, store, run_date=RUN_DATE)

    rows = store.query("SELECT DISTINCT ?recorded WHERE { ?s sec:recordedAt ?recorded }")

    assert rows == [{"recorded": "2025-03-01"}]


def test_document_node_is_typed(scenario) -> None:
    resolved, documents, manifest = scenario
    store = open_store(backend="memory")

    materialize(resolved, documents, manifest, store, run_date=RUN_DATE)

    rows = store.query(
        f"SELECT ?kind ?path WHERE {{ <{DOC_IRI}> a sec:Document ;"
        f" sec:kind ?kind ; sec:path ?path }}"
    )

    assert rows == [{"kind": "registry", "path": "docs/registry.md"}]


def test_same_relation_in_two_documents_gives_two_statements() -> None:
    entity = Entity(
        id="asset:db-pdn-s2",
        type="Database",
        name="База данных",
        confidence="EXTRACTED",
    )
    resolved = ResolveResult(
        entities={entity.id: entity},
        relations=[
            ResolvedRelation(
                subject=entity.id,
                predicate="inZone",
                object="zone:dmz",
                source={
                    "doc": "doc:a",
                    "quote": "База данных размещена в зоне zone:dmz.",
                },
                chunk_id="doc:a#c00",
            ),
            ResolvedRelation(
                subject=entity.id,
                predicate="inZone",
                object="zone:dmz",
                source={
                    "doc": "doc:b",
                    "quote": "СУБД находится в сегменте zone:dmz согласно схеме.",
                },
                chunk_id="doc:b#c00",
            ),
        ],
    )
    documents = {
        doc_id: document(doc_id, path) for doc_id, path in (("doc:a", "a.md"), ("doc:b", "b.md"))
    }
    manifest = Manifest.model_validate(
        {
            "id": "S1",
            "title": "t",
            "system": {"id": "sys-x", "name": "x"},
            "assets": [
                {
                    "id": "asset:db-pdn-s2",
                    "type": "Database",
                    "name": "База данных",
                    "zone": "zone:dmz",
                }
            ],
            "documents": [
                {"path": "a.md", "kind": "registry"},
                {"path": "b.md", "kind": "registry"},
            ],
        }
    )
    store = open_store(backend="memory")

    stats = materialize(resolved, documents, manifest, store, run_date=RUN_DATE)

    assert stats.statements == 2
    assert len(statements_of(store, "asset/db-pdn-s2", "inZone")) == 2
    direct = store.query(
        "SELECT ?zone WHERE { <https://uniit.ru/id/asset/db-pdn-s2> sec:inZone ?zone }"
    )
    assert len(direct) == 1


def test_duplicate_statement_is_counted_once(scenario) -> None:
    resolved, documents, manifest = scenario
    duplicated = resolved.model_copy(
        update={"relations": [*resolved.relations, resolved.relations[0]]}
    )
    store = open_store(backend="memory")

    stats = materialize(duplicated, documents, manifest, store, run_date=RUN_DATE)

    assert stats.statements == 3
    assert len(statements(store)) == 3


def test_unknown_document_is_reported(scenario) -> None:
    resolved, documents, manifest = scenario
    store = open_store(backend="memory")

    remaining = {doc_id: doc for doc_id, doc in documents.items() if doc_id != "doc:registry"}

    stats = materialize(resolved, remaining, manifest, store, run_date=RUN_DATE)

    assert "unknown_document:doc:registry" in stats.warnings
    assert nodes_without_type(store) == []


# --- повторный прогон и полнота -------------------------------------------


def test_repeat_run_is_idempotent(scenario) -> None:
    resolved, documents, manifest = scenario
    store = open_store(backend="memory")

    first = materialize(resolved, documents, manifest, store, run_date=RUN_DATE)
    size_after_first = len(store)
    digest_after_first = store.canonical_hash()
    second = materialize(resolved, documents, manifest, store, run_date=RUN_DATE)

    assert len(store) == size_after_first
    assert store.canonical_hash() == digest_after_first
    assert first.new_statements == 3
    assert second.new_statements == 0


def test_two_runs_in_fresh_stores_hash_equal(scenario) -> None:
    resolved, documents, manifest = scenario
    first = open_store(backend="memory")
    second = open_store(backend="memory")

    materialize(resolved, documents, manifest, first, run_date=RUN_DATE)
    materialize(resolved, documents, manifest, second, run_date=RUN_DATE)

    assert first.canonical_hash() == second.canonical_hash()


def test_absent_manifest_asset_is_reported() -> None:
    entity = Entity(
        id="asset:db-pdn-s2", type="Database", name="База данных", confidence="EXTRACTED"
    )
    resolved = ResolveResult(entities={entity.id: entity})
    manifest = Manifest.model_validate(
        {
            "id": "S1",
            "title": "t",
            "system": {"id": "sys-x", "name": "x"},
            "assets": [
                {
                    "id": "asset:db-pdn-s2",
                    "type": "Database",
                    "name": "База данных",
                    "zone": "zone:dmz",
                },
                {
                    "id": "asset:web-pay-01",
                    "type": "Host",
                    "name": "Веб-сервер",
                    "zone": "zone:dmz",
                },
            ],
            "documents": [{"path": "a.md", "kind": "registry"}],
        }
    )
    store = open_store(backend="memory")

    stats = materialize(resolved, {}, manifest, store, run_date=RUN_DATE)

    assert stats.warnings == ["manifest_absent:asset:web-pay-01"]


def test_empty_input_gives_empty_graph(scenario) -> None:
    _, documents, manifest = scenario
    store = open_store(backend="memory")

    stats = materialize(ResolveResult(), {}, manifest, store, run_date=RUN_DATE)

    assert isinstance(stats, MaterializeStats)
    assert (stats.documents, stats.entities, stats.statements, stats.triples) == (0, 0, 0, 0)
    assert len(store) == 0


def test_s9_graph_matches_golden_fixture(scenario) -> None:
    resolved, documents, manifest = scenario
    store = open_store(backend="memory")
    materialize(resolved, documents, manifest, store, run_date=RUN_DATE)

    golden = open_store(backend="memory")
    golden.load(GOLDEN.read_text(encoding="utf-8"))

    assert store.canonical_hash() == golden.canonical_hash()


def test_triple_count_matches_store(scenario) -> None:
    resolved, documents, manifest = scenario
    store = open_store(backend="memory")

    stats = materialize(resolved, documents, manifest, store, run_date=RUN_DATE)

    assert stats.triples == len(store)
    assert stats.triples == 58


def test_fixture_json_is_consumed_as_is() -> None:
    """Страховка: фикстура экстрактора не зависит от кода графа."""

    data = json.loads((FIXTURES / "doc_registry_c00.json").read_text(encoding="utf-8"))
    assert data["data"]["relations"]
