"""Контракт СП-2 (T-34): «не измерено» вместо «отсутствует» (docs/14 §2)."""

from __future__ import annotations

from pathlib import Path

from agent.assess import assess
from agent.models import ChecklistRow
from agent.store import open_store
from rules.compile import compile_file

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "rules" / "fstec17-core.yaml"

PREFIXES = """
@prefix sec: <https://uniit.ru/ontology/sec#> .
@prefix ctl: <https://uniit.ru/ontology/ctl#> .
@prefix cat: <https://uniit.ru/ontology/cat#> .
@prefix zone: <https://uniit.ru/ontology/zone#> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix asset: <https://uniit.ru/id/asset/> .
@prefix ci: <https://uniit.ru/id/ci/> .
@prefix ev: <https://uniit.ru/id/ev/> .
@prefix stmt: <https://uniit.ru/id/stmt/> .
"""


def store_of(*fragments: str):
    store = open_store(backend="memory")
    store.load(PREFIXES + "\n".join(fragments))
    return store


def asset(
    slug: str = "db01",
    type_name: str = "Database",
    zone: str = "zone:dmz",
    categories: tuple[str, ...] = ("cat:PDn",),
    confidence: str = "EXTRACTED",
) -> str:
    links = [f"sec:processes {category}" for category in categories]
    body = f"    {' ;'.join(links)} ;" if links else ""
    return (
        f"asset:{slug} a sec:{type_name} ;"
        f'    sec:name "Актив {slug}" ;'
        f"    sec:inZone {zone} ;"
        f"    {body}"
        f'    sec:confidence "{confidence}" .'
    )


def control(
    control: str = "ctl:MFA",
    slug: str = "mfa-01",
    protects: str = "asset:db01",
    status: str = "implemented",
    evidence: tuple[str, ...] = (),
) -> str:
    links = "".join(f"    sec:evidencedBy {item} ;\n" for item in evidence)
    return (
        f"ci:{slug} a sec:ControlImplementation ;"
        f"    sec:instanceOf {control} ;"
        f"    sec:protects {protects} ;"
        f'    sec:status "{status}" ;'
        f"{links}"
        f'    sec:confidence "EXTRACTED" .'
    )


def only(rule_id: str, store, scenario_id: str = "S9"):
    return assess(store, compile_file(CATALOG), only_rule=rule_id, scenario_id=scenario_id)


def row(rule_id: str, asset_id: str, *, status: str, weight: int = 3, score: float = 0.0):
    return ChecklistRow(
        rule_id=rule_id,
        asset_id=asset_id,
        status=status,
        severity_weight=weight,
        score=score,
    )


# --- 1. нет данных вообще ---------------------------------------------------


def test_no_implementations_anywhere_is_unknown_no_data() -> None:
    report = only("FSTEC17-IAF.1", store_of(asset()))

    assert report.checklist[0].status == "unknown"
    assert report.checklist[0].reason == "no_data"
    assert report.findings == []
    assert [(gap.rule_id, gap.control, gap.assets) for gap in report.data_gaps] == [
        ("FSTEC17-IAF.1", "ctl:MFA", ["asset:db01"])
    ]


# --- 2. внедрение есть, но на другом активе ---------------------------------


def test_implementation_on_other_asset_is_missing_with_finding() -> None:
    store = store_of(
        asset(slug="db01"),
        asset(slug="web01", type_name="Host"),
        control(protects="asset:web01", evidence=("ev:policy-1",)),
    )

    report = only("FSTEC17-IAF.1", store)

    by_asset = {row.asset_id: row for row in report.checklist}
    assert by_asset["asset:db01"].status == "missing"
    assert by_asset["asset:db01"].reason is None
    assert any(f.subject == "asset:db01" and f.type == "missing_control" for f in report.findings)
    assert report.data_gaps == []


# --- 3. внедрение на активе с доказательством -------------------------------


def test_implementation_with_evidence_is_compliant() -> None:
    report = only("FSTEC17-IAF.1", store_of(asset(), control(evidence=("ev:policy-1",))))

    assert report.checklist[0].status == "compliant"
    assert report.data_gaps == []


# --- 4. assessed_rows == 0 → покрытие не определено --------------------------


def test_zero_assessed_rows_undefined_coverage() -> None:
    from agent.assess import coverage

    rows = [row("R1", "asset:a", status="unknown")]
    result = coverage(rows)

    assert result.assessed_rows == 0
    assert result.data_coverage == 0.0
    # harness уводит coverage в metrics_undefined при assessed_rows == 0
    scores: dict[str, float | None] = {}
    if result.assessed_rows == 0:
        scores["coverage"] = None
    assert scores["coverage"] is None


# --- 5. data_coverage считает строки, не активы ------------------------------


def test_data_coverage_counts_rows_not_assets() -> None:
    from agent.assess import coverage

    rows = [
        row("R1", "asset:a", status="unknown", score=0.0),
        row("R2", "asset:a", status="compliant", score=1.0),
    ]
    result = coverage(rows)

    assert result.data_coverage == 0.5
    assert result.assessed_rows == 1


# --- 6. AMBIGUOUS не перекрывается no_data ----------------------------------


def test_ambiguous_beats_no_data() -> None:
    store = store_of(asset(confidence="AMBIGUOUS"))

    report = only("FSTEC17-IAF.1", store)

    assert report.checklist[0].status == "unknown"
    assert report.checklist[0].reason == "ambiguous"
    assert report.data_gaps == []
    assert report.findings == []
