"""Контракт U-10: SHACL-прогон графа и карантин нарушителей."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent.store import GraphStore, StoreError, open_store
from agent.validate import (
    ValidateError,
    ValidationReport,
    apply_quarantine,
    validate,
)

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "data" / "fixtures" / "graph" / "S9.expected.ttl"

ID = "https://uniit.ru/id"
DOC = f"{ID}/doc/registry"
ASSET = f"{ID}/asset/db01"
STMT = f"{ID}/stmt/0123456789abcdef"

PREFIXES = """
@prefix sec: <https://uniit.ru/ontology/sec#> .
@prefix ctl: <https://uniit.ru/ontology/ctl#> .
@prefix cat: <https://uniit.ru/ontology/cat#> .
@prefix zone: <https://uniit.ru/ontology/zone#> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
"""

DOC_NODE = f'<{DOC}> a sec:Document ; sec:path "docs/registry.md" ; sec:kind "registry" .'

MISSING_ZONE = "Актив должен принадлежать ровно одной зоне"
TWO_ZONES = "Актив не должен принадлежать нескольким зонам сразу"
PDN_WARNING = "БД с ПДн без зоны: невозможно оценить применимые требования"
NO_DATE = "Утверждение должно иметь дату фиксации"
NO_EVIDENCE = "Мера помечена как implemented, но не имеет доказательства"


def store_of(*fragments: str) -> GraphStore:
    store = open_store(backend="memory")
    store.load(PREFIXES + "\n".join(fragments))
    return store


def asset(
    slug: str = "db01",
    type_name: str = "Database",
    zone: str | None = "zone:dmz",
    pdn: bool = True,
) -> str:
    membership = f"sec:inZone {zone} ;" if zone else ""
    data = "sec:processes cat:PDn ;" if pdn else ""
    return (
        f"<{ID}/asset/{slug}> a sec:{type_name} ;"
        f'    sec:name "Актив {slug}" ;'
        f"    {membership}"
        f"    {data}"
        f'    sec:confidence "EXTRACTED" .'
    )


def two_zone_asset(slug: str = "web01", type_name: str = "Host") -> str:
    """Актив в двух зонах сразу — гарантированный violation для тестов карантина."""
    return (
        f"<{ID}/asset/{slug}> a sec:{type_name} ;"
        f'    sec:name "Актив {slug}" ;'
        f"    sec:inZone zone:dmz, zone:monitoring ;"
        f'    sec:confidence "EXTRACTED" .'
    )


def statement(
    subject: str = ASSET,
    doc: str = DOC,
    recorded: str | None = "2026-12-09",
    quote: str = "Актив в зоне dmz",
) -> str:
    date = f'sec:recordedAt "{recorded}" ;' if recorded else ""
    return (
        f"<{STMT}> a sec:Statement ;"
        f"    rdf:subject <{subject}> ;"
        f"    rdf:predicate sec:inZone ;"
        f"    rdf:object zone:dmz ;"
        f"    {date}"
        f"    sec:assertedBy <{doc}> ;"
        f'    sec:confidence "EXTRACTED" ;'
        f'    sec:quote "{quote}" .'
    )


def control_implementation(evidence: bool, status: str = "implemented") -> str:
    link = f"sec:evidencedBy <{ID}/ev/policy-1> ;" if evidence else ""
    return (
        f"<{ID}/ci/mfa-01> a sec:ControlImplementation ;"
        f"    sec:instanceOf ctl:MFA ;"
        f"    sec:protects <{ASSET}> ;"
        f'    sec:status "{status}" ;'
        f"    {link}"
        f'    sec:confidence "EXTRACTED" .'
    )


@pytest.fixture(params=["memory", "oxigraph"])
def backend(request: pytest.FixtureRequest) -> str:
    try:
        open_store(backend=request.param)
    except StoreError as exc:  # pragma: no cover — зависит от окружения
        pytest.skip(f"бэкенд {request.param} недоступен: {exc}")
    return request.param


# --- положительный случай ------------------------------------------------


def test_valid_graph_conforms() -> None:
    report = validate(store_of(DOC_NODE, asset(), statement()))

    assert isinstance(report, ValidationReport)
    assert report.conforms is True
    assert (report.violations, report.warnings, report.quarantined) == ([], [], [])


def test_validation_does_not_depend_on_backend(backend: str) -> None:
    store = open_store(backend=backend)
    store.load(PREFIXES + DOC_NODE + asset() + statement())

    report = validate(store)

    assert report.conforms is True


def test_empty_graph_conforms() -> None:
    report = validate(open_store(backend="memory"))

    assert report.conforms is True
    assert report.quarantined == []


def test_golden_s9_conforms() -> None:
    store = open_store(backend="memory")
    store.load(GOLDEN.read_text(encoding="utf-8"))

    report = validate(store)

    assert report.conforms is True
    assert (report.violations, report.warnings) == ([], [])


# --- нарушения -----------------------------------------------------------


def test_asset_without_zone_is_warning() -> None:
    """Не-Database без зоны остаётся в графе: meta-правило X-UNCLASSIFIED объяснит пробел."""
    report = validate(store_of(DOC_NODE, asset(type_name="Host", zone=None)))

    assert report.conforms is True
    assert report.violations == []
    assert report.quarantined == []
    assert [(item.focus_node, item.path, item.severity) for item in report.warnings] == [
        ("asset:db01", "sec:inZone", "Warning")
    ]
    assert report.warnings[0].message == MISSING_ZONE


def test_asset_in_two_zones_is_violation() -> None:
    report = validate(store_of(DOC_NODE, two_zone_asset(slug="db01")))

    assert [(item.focus_node, item.path, item.message) for item in report.violations] == [
        ("asset:db01", "sec:inZone", TWO_ZONES)
    ]


def test_typed_string_status_is_accepted() -> None:
    """`"planned"^^xsd:string` — тот же литерал, что и `"planned"` (RDF 1.1)."""
    typed = (
        f"<{ID}/ci/mfa-01> a sec:ControlImplementation ;"
        f"    sec:instanceOf ctl:MFA ;"
        f"    sec:protects <{ASSET}> ;"
        f'    sec:status "planned"^^<http://www.w3.org/2001/XMLSchema#string> ;'
        f'    sec:confidence "EXTRACTED" .'
    )

    report = validate(store_of(DOC_NODE, asset(), typed))

    assert report.conforms is True
    assert report.violations == []


def test_warning_does_not_break_conformance() -> None:
    report = validate(store_of(DOC_NODE, asset(), control_implementation(evidence=False)))

    assert report.conforms is True
    assert report.quarantined == []
    assert [(item.focus_node, item.path, item.severity) for item in report.warnings] == [
        ("ci:mfa-01", None, "Warning")
    ]
    assert report.warnings[0].message == NO_EVIDENCE


def test_confirmed_implementation_has_no_warning() -> None:
    report = validate(store_of(DOC_NODE, asset(), control_implementation(evidence=True)))

    assert report.warnings == []


def test_planned_implementation_has_no_warning() -> None:
    report = validate(
        store_of(DOC_NODE, asset(), control_implementation(evidence=False, status="planned"))
    )

    assert report.warnings == []


def test_database_with_pdn_without_zone_gives_violation_and_warning() -> None:
    report = validate(store_of(DOC_NODE, asset(zone=None)))

    assert [item.message for item in report.violations] == [PDN_WARNING]
    assert report.quarantined == ["asset:db01"]
    assert [item.message for item in report.warnings] == [MISSING_ZONE]


def test_database_without_pdn_and_zone_is_only_warning() -> None:
    report = validate(store_of(DOC_NODE, asset(type_name="Database", zone=None, pdn=False)))

    assert report.violations == []
    assert [item.message for item in report.warnings] == [MISSING_ZONE]


def test_statement_without_date_is_violation() -> None:
    report = validate(store_of(DOC_NODE, asset(), statement(recorded=None)))

    assert report.conforms is False
    assert [(item.focus_node, item.path, item.message) for item in report.violations] == [
        ("stmt:0123456789abcdef", "sec:recordedAt", NO_DATE)
    ]
    assert report.quarantined == ["stmt:0123456789abcdef"]


def test_violations_are_sorted_and_unique() -> None:
    report = validate(
        store_of(
            DOC_NODE,
            two_zone_asset(slug="db02"),
            two_zone_asset(slug="db01"),
        )
    )

    assert [item.focus_node for item in report.violations] == ["asset:db01", "asset:db02"]
    assert report.quarantined == ["asset:db01", "asset:db02"]


def test_report_is_deterministic() -> None:
    store = store_of(DOC_NODE, asset(zone=None), statement(recorded=None))

    assert validate(store) == validate(store)


# --- карантин ------------------------------------------------------------


def quarantined_pair() -> GraphStore:
    return store_of(
        DOC_NODE,
        asset(slug="db01"),
        two_zone_asset(slug="web01"),
        statement(),
    )


def test_quarantine_drops_the_node() -> None:
    store = quarantined_pair()
    report = validate(store)

    clean = apply_quarantine(store, report)

    assert report.quarantined == ["asset:web01"]
    rows = clean.query(
        "SELECT ?s ?p ?o WHERE { { BIND(<https://uniit.ru/id/asset/web01> AS ?s) ?s ?p ?o }"
        " UNION { ?s ?p <https://uniit.ru/id/asset/web01> } }"
    )
    assert rows == []


def test_quarantine_keeps_healthy_nodes() -> None:
    store = quarantined_pair()

    clean = apply_quarantine(store, validate(store))

    assert clean.query("SELECT ?a WHERE { ?a a sec:Database ; sec:name ?n }") == [{"a": ASSET}]
    doomed = store.query(f"SELECT ?p ?o WHERE {{ <{ID}/asset/web01> ?p ?o }}")
    assert len(clean) == len(store) - len(doomed)


def test_quarantine_drops_statements_about_removed_node() -> None:
    store = store_of(DOC_NODE, two_zone_asset(slug="db01"), statement())

    clean = apply_quarantine(store, validate(store))

    assert clean.query("SELECT ?stmt WHERE { ?stmt a sec:Statement }") == []
    assert clean.canonical_hash() != store.canonical_hash()


def test_quarantine_does_not_mutate_source() -> None:
    store = quarantined_pair()
    before = (len(store), store.canonical_hash())
    report = validate(store)

    apply_quarantine(store, report)

    assert (len(store), store.canonical_hash()) == before


def test_quarantine_of_clean_graph_is_identity() -> None:
    store = store_of(DOC_NODE, asset(), statement())

    clean = apply_quarantine(store, validate(store))

    assert clean.canonical_hash() == store.canonical_hash()


def test_quarantine_result_is_valid() -> None:
    store = quarantined_pair()

    clean = apply_quarantine(store, validate(store))

    assert validate(clean).conforms is True


def test_missing_shapes_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ValidateError):
        validate(store_of(DOC_NODE), shapes=tmp_path / "nope.ttl")


def test_quarantine_of_absent_node_is_noop() -> None:
    store = store_of(DOC_NODE, asset())

    clean = apply_quarantine(store, ValidationReport(conforms=False, quarantined=["asset:ghost"]))

    assert clean.canonical_hash() == store.canonical_hash()


def test_quarantine_keeps_url_literals_intact() -> None:
    quote = "Политика опубликована на https://uniit.ru/policy и действует с 2025 года."
    store = store_of(
        DOC_NODE,
        asset(slug="db01"),
        statement(quote=quote),
        two_zone_asset(slug="web01"),
    )

    clean = apply_quarantine(store, validate(store))

    assert clean.query("SELECT ?quote WHERE { ?s sec:quote ?quote }") == [{"quote": quote}]


# --- вывод по domain/range не должен превращать узлы в другие классы -------
# ADR-0005 п. 1 гоняет формы с `inference="rdfs"`. Этого требует только
# `sh:targetClass sec:Asset`: без вывода он не видит `sec:Database`. Побочный
# эффект — `rdfs:domain`/`rdfs:range` из `core.ttl` достраивают типы: объект
# `sec:implements` (range `sec:Requirement`) становится требованием, и форма
# требует у актива `sec:code`. Живой прогон S2 изымал так 62 узла.


def test_object_of_relation_with_requirement_range_is_not_quarantined() -> None:
    implementation = (
        f"<{ID}/ci/av01> a sec:ControlImplementation ;"
        f'    sec:name "Антивирус" ;'
        f"    sec:instanceOf ctl:MFA ;"
        f'    sec:status "implemented" ;'
        f"    sec:evidencedBy <{ID}/ev/policy-1> ;"
        f"    sec:protects <{ASSET}> ;"
        f"    sec:implements <{ASSET}> ."
    )

    report = validate(store_of(asset(), implementation))

    assert not [item for item in report.violations if "Требование без кода" in item.message]
    assert report.conforms


def test_subject_of_relation_with_requirement_domain_is_not_quarantined() -> None:
    implementation = (
        f"<{ID}/ci/av01> a sec:ControlImplementation ;"
        f'    sec:name "Антивирус" ;'
        f"    sec:instanceOf ctl:MFA ;"
        f'    sec:status "implemented" ;'
        f"    sec:evidencedBy <{ID}/ev/policy-1> ;"
        f"    sec:protects <{ASSET}> ;"
        f"    sec:applicableTo <{ASSET}> ."
    )

    report = validate(store_of(asset(), implementation))

    assert not [item for item in report.violations if "Требование без кода" in item.message]
    assert report.conforms


def test_requirement_shape_still_catches_a_real_requirement() -> None:
    empty = f'<{ID}/req/IAF1> a sec:Requirement ; sec:confidence "EXTRACTED" .'

    report = validate(store_of(asset(), empty))

    assert "req:IAF1" in report.quarantined
