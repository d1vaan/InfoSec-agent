"""Контракт U-16: сквозные проверки качества графа (`X-*`) без LLM."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent.assess import assess
from agent.meta import (
    MetaError,
    contradiction,
    meta_findings,
    orphan,
    unclassified,
    unconfirmed,
)
from agent.store import GraphStore, open_store
from rules.compile import Rule, compile_file, load_rules

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "rules" / "fstec17-core.yaml"

PREFIXES = """
@prefix sec: <https://uniit.ru/ontology/sec#> .
@prefix ctl: <https://uniit.ru/ontology/ctl#> .
@prefix cat: <https://uniit.ru/ontology/cat#> .
@prefix zone: <https://uniit.ru/ontology/zone#> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix asset: <https://uniit.ru/id/asset/> .
@prefix ci: <https://uniit.ru/id/ci/> .
@prefix ev: <https://uniit.ru/id/ev/> .
@prefix stmt: <https://uniit.ru/id/stmt/> .
"""

CATALOG = load_rules(CATALOG_PATH)
RULES: dict[str, Rule] = {rule.id: rule for rule in CATALOG.rules}


@pytest.fixture(scope="module")
def compiled():
    return compile_file(CATALOG_PATH)


def store_of(*fragments: str) -> GraphStore:
    store = open_store(backend="memory")
    store.load(PREFIXES + "\n".join(fragments))
    return store


def asset(
    slug: str = "db01",
    type_name: str = "Database",
    zone: str | None = "zone:dmz",
    categories: tuple[str, ...] = ("cat:PDn",),
) -> str:
    links = "".join(f"    sec:processes {category} ;\n" for category in categories)
    zone_link = f"    sec:inZone {zone} ;\n" if zone else ""
    return (
        f"asset:{slug} a sec:{type_name} ;"
        f'    sec:name "Актив {slug}" ;'
        f"{zone_link}"
        f"{links}"
        f'    sec:confidence "EXTRACTED" .'
    )


def control(
    slug: str = "mfa-01",
    control_id: str = "ctl:MFA",
    protects: str = "asset:db01",
    status: str = "implemented",
    evidence: tuple[str, ...] = (),
) -> str:
    links = "".join(f"    sec:evidencedBy {item} ;\n" for item in evidence)
    return (
        f"ci:{slug} a sec:ControlImplementation ;"
        f"    sec:instanceOf {control_id} ;"
        f"    sec:protects {protects} ;"
        f'    sec:status "{status}" ;'
        f"{links}"
        f'    sec:confidence "EXTRACTED" .'
    )


def stmt(
    slug: str,
    *,
    subject: str = "asset:db01",
    predicate: str = "inZone",
    obj: str = "zone:dmz",
    valid_from: str | None = None,
    valid_to: str | None = None,
) -> str:
    dates = ""
    if valid_from:
        dates += f'    sec:validFrom "{valid_from}"^^xsd:date ;\n'
    if valid_to:
        dates += f'    sec:validTo "{valid_to}"^^xsd:date ;\n'
    return (
        f"stmt:{slug} a sec:Statement ;"
        f"    rdf:subject {subject} ;"
        f"    rdf:predicate sec:{predicate} ;"
        f"    rdf:object {obj} ;\n"
        f"{dates}"
        f'    sec:confidence "EXTRACTED" .'
    )


# --- X-UNCONFIRMED --------------------------------------------------------


def test_unconfirmed_flags_implemented_without_evidence() -> None:
    store = store_of(asset(), control())

    findings = unconfirmed(store, RULES["X-UNCONFIRMED"])

    assert len(findings) == 1
    finding = findings[0]
    assert finding.id == "fnd:X-UNCONFIRMED-mfa-01"
    assert finding.rule_id == "X-UNCONFIRMED"
    assert finding.subject == "ci:mfa-01"
    assert finding.type == "unconfirmed_control"
    assert finding.severity == "medium"
    assert finding.status is None
    assert finding.justified_by == ["asset:db01", "ci:mfa-01", "ctl:MFA"]


def test_unconfirmed_ignores_implementation_with_evidence() -> None:
    store = store_of(asset(), control(evidence=("ev:vpn-log",)))

    assert unconfirmed(store, RULES["X-UNCONFIRMED"]) == []


@pytest.mark.parametrize("status", ["planned", "failed", "unconfirmed"])
def test_unconfirmed_ignores_other_statuses(status: str) -> None:
    store = store_of(asset(), control(status=status))

    assert unconfirmed(store, RULES["X-UNCONFIRMED"]) == []


def test_unconfirmed_reports_each_implementation_once() -> None:
    store = store_of(
        asset(),
        control(slug="mfa-01"),
        control(slug="mfa-02", status="planned"),
        control(slug="logs-01", control_id="ctl:LOG"),
    )

    found = {item.id for item in unconfirmed(store, RULES["X-UNCONFIRMED"])}

    assert found == {"fnd:X-UNCONFIRMED-mfa-01", "fnd:X-UNCONFIRMED-logs-01"}


def test_unconfirmed_deduplicates_suffix_collision() -> None:
    """Два CI с одинаковым auto-ID не бросают MetaError, а нумеруются."""
    # Одинаковый slug → одинаковый суффикс → без дедупликации была бы коллизия ID.
    store = store_of(
        asset(),
        control(slug="auto-dcf8d2d3"),
        control(slug="auto-dcf8d2d3", protects="asset:db01"),
    )

    # Не должно бросить MetaError
    findings = unconfirmed(store, RULES["X-UNCONFIRMED"])
    ids = {item.id for item in findings}
    # Оба ID уникальны
    assert len(ids) == len(findings)


# --- X-CONTRADICTION ------------------------------------------------------


def test_contradiction_finds_two_values_for_one_predicate() -> None:
    store = store_of(
        asset(),
        stmt("aaaaaaaaaaaaaaa1", obj="zone:dmz"),
        stmt("aaaaaaaaaaaaaaa2", obj="zone:lan"),
    )

    findings = contradiction(store, RULES["X-CONTRADICTION"])

    assert len(findings) == 1
    finding = findings[0]
    assert finding.id == "fnd:X-CONTRADICTION-db01-inZone"
    assert finding.subject == "asset:db01"
    assert finding.type == "contradiction"
    assert finding.severity == "high"
    assert finding.justified_by == [
        "asset:db01",
        "stmt:aaaaaaaaaaaaaaa1",
        "stmt:aaaaaaaaaaaaaaa2",
    ]
    assert "zone:dmz" in (finding.message or "")
    assert "zone:lan" in (finding.message or "")


def test_contradiction_ignores_same_value_twice() -> None:
    store = store_of(
        asset(),
        stmt("aaaaaaaaaaaaaaa1", obj="zone:dmz"),
        stmt("aaaaaaaaaaaaaaa2", obj="zone:dmz"),
    )

    assert contradiction(store, RULES["X-CONTRADICTION"]) == []


def test_contradiction_ignores_different_predicates() -> None:
    store = store_of(
        asset(),
        stmt("aaaaaaaaaaaaaaa1", predicate="inZone", obj="zone:dmz"),
        stmt("aaaaaaaaaaaaaaa2", predicate="processes", obj="cat:PDn"),
    )

    assert contradiction(store, RULES["X-CONTRADICTION"]) == []


def test_contradiction_ignores_different_subjects() -> None:
    store = store_of(
        asset("db01"),
        asset("db02"),
        stmt("aaaaaaaaaaaaaaa1", subject="asset:db01", obj="zone:dmz"),
        stmt("aaaaaaaaaaaaaaa2", subject="asset:db02", obj="zone:lan"),
    )

    assert contradiction(store, RULES["X-CONTRADICTION"]) == []


def test_contradiction_skips_non_overlapping_periods() -> None:
    store = store_of(
        asset(),
        stmt("aaaaaaaaaaaaaaa1", obj="zone:lan", valid_from="2023-01-01", valid_to="2023-12-31"),
        stmt("aaaaaaaaaaaaaaa2", obj="zone:dmz", valid_from="2025-01-01"),
    )

    assert contradiction(store, RULES["X-CONTRADICTION"]) == []


def test_contradiction_reports_overlapping_periods() -> None:
    store = store_of(
        asset(),
        stmt("aaaaaaaaaaaaaaa1", obj="zone:lan", valid_from="2023-01-01"),
        stmt("aaaaaaaaaaaaaaa2", obj="zone:dmz", valid_from="2024-01-01", valid_to="2024-12-31"),
    )

    findings = contradiction(store, RULES["X-CONTRADICTION"])

    assert len(findings) == 1


def test_contradiction_treats_missing_dates_as_open_intervals() -> None:
    store = store_of(
        asset(),
        stmt("aaaaaaaaaaaaaaa1", obj="zone:lan"),
        stmt("aaaaaaaaaaaaaaa2", obj="zone:dmz", valid_from="2025-01-01"),
    )

    assert len(contradiction(store, RULES["X-CONTRADICTION"])) == 1


def test_contradiction_keeps_three_values_in_one_finding() -> None:
    store = store_of(
        asset(),
        stmt("aaaaaaaaaaaaaaa1", obj="zone:dmz"),
        stmt("aaaaaaaaaaaaaaa2", obj="zone:lan"),
        stmt("aaaaaaaaaaaaaaa3", obj="zone:admin"),
    )

    findings = contradiction(store, RULES["X-CONTRADICTION"])

    assert len(findings) == 1
    assert findings[0].justified_by == [
        "asset:db01",
        "stmt:aaaaaaaaaaaaaaa1",
        "stmt:aaaaaaaaaaaaaaa2",
        "stmt:aaaaaaaaaaaaaaa3",
    ]


# --- X-UNCLASSIFIED -------------------------------------------------------


def test_unclassified_flags_pdn_asset_without_zone() -> None:
    store = store_of(asset(zone=None))

    findings = unclassified(store, RULES["X-UNCLASSIFIED"])

    assert len(findings) == 1
    finding = findings[0]
    assert finding.id == "fnd:X-UNCLASSIFIED-db01"
    assert finding.subject == "asset:db01"
    assert finding.type == "data_gap"
    assert finding.severity == "medium"
    assert finding.justified_by == ["asset:db01"]


def test_unclassified_ignores_asset_with_zone() -> None:
    assert unclassified(store_of(asset()), RULES["X-UNCLASSIFIED"]) == []


def test_unclassified_ignores_asset_without_pdn() -> None:
    store = store_of(asset(zone=None, categories=()))

    assert unclassified(store, RULES["X-UNCLASSIFIED"]) == []


# --- X-NO-OWNER -----------------------------------------------------------


def test_orphan_flags_internet_service_without_host() -> None:
    store = store_of(
        asset(
            "portal",
            type_name="Service",
            zone="zone:internet-facing",
            categories=(),
        )
    )

    findings = orphan(store, RULES["X-NO-OWNER"])

    assert len(findings) == 1
    finding = findings[0]
    assert finding.id == "fnd:X-NO-OWNER-portal"
    assert finding.subject == "asset:portal"
    assert finding.type == "orphan_asset"
    assert finding.justified_by == ["asset:portal"]


def test_orphan_accepts_service_running_on_host() -> None:
    store = store_of(
        asset("portal", type_name="Service", zone="zone:internet-facing", categories=()),
        asset("web01", type_name="Host", zone="zone:dmz", categories=()),
        "asset:portal sec:runsOn asset:web01 .",
    )

    assert orphan(store, RULES["X-NO-OWNER"]) == []


def test_orphan_accepts_host_side_link() -> None:
    store = store_of(
        asset("portal", type_name="Service", zone="zone:internet-facing", categories=()),
        asset("web01", type_name="Host", zone="zone:dmz", categories=()),
        "asset:web01 sec:hosts asset:portal .",
    )

    assert orphan(store, RULES["X-NO-OWNER"]) == []


def test_orphan_ignores_services_outside_internet_zone() -> None:
    store = store_of(asset("portal", type_name="Service", zone="zone:dmz", categories=()))

    assert orphan(store, RULES["X-NO-OWNER"]) == []


# --- диспетчер и интеграция с assess --------------------------------------


def test_meta_findings_runs_every_meta_rule() -> None:
    store = store_of(asset(zone=None), control())

    found = {item.rule_id for item in meta_findings(store, CATALOG.rules)}

    assert found == {"X-UNCONFIRMED", "X-UNCLASSIFIED"}


def test_meta_findings_skips_control_rules() -> None:
    store = store_of(asset(), control())

    assert {item.rule_id for item in meta_findings(store, CATALOG.rules)} == {"X-UNCONFIRMED"}


def test_meta_rule_without_check_is_rejected() -> None:
    broken = Rule.model_validate(
        {
            "id": "X-BROKEN",
            "kind": "meta",
            "description": "мета-правило без функции проверки",
        }
    )

    with pytest.raises(MetaError):
        meta_findings(store_of(asset()), [broken])


def test_assess_merges_meta_findings(compiled) -> None:
    # asset:db01 без зоны (meta-правила), asset:portal01 в dmz с ПДн (control-правила)
    # ci:mfa-01 (ctl:MFA) — _any_control_exists вернёт True, portal01 получит missing
    store = store_of(
        asset(zone=None),
        asset(slug="portal01", type_name="Application", zone="zone:dmz"),
        control(),
    )

    result = assess(store, compiled, scenario_id="S9")

    meta_ids = {item.id for item in result.findings if item.rule_id.startswith("X-")}
    assert meta_ids == {"fnd:X-UNCONFIRMED-mfa-01", "fnd:X-UNCLASSIFIED-db01"}
    control_ids = {item.rule_id for item in result.findings if not item.rule_id.startswith("X-")}
    assert control_ids


def test_assess_only_rule_accepts_meta_rule(compiled) -> None:
    store = store_of(asset(zone=None), control())

    result = assess(store, compiled, only_rule="X-UNCLASSIFIED", scenario_id="S9")

    assert [item.id for item in result.findings] == ["fnd:X-UNCLASSIFIED-db01"]


def test_assess_is_deterministic_with_meta_rules(compiled) -> None:
    store = store_of(
        asset(zone=None),
        stmt("aaaaaaaaaaaaaaa1", obj="zone:dmz"),
        stmt("aaaaaaaaaaaaaaa2", obj="zone:lan"),
        control(),
        control(slug="logs-01", control_id="ctl:LOG"),
    )

    first = assess(store, compiled, scenario_id="S9")
    second = assess(store, compiled, scenario_id="S9")

    assert first.model_dump_json() == second.model_dump_json()
    assert [item.id for item in first.findings] == sorted(item.id for item in first.findings)
