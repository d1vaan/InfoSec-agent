"""Контракт U-12: правила по графу → checklist, findings, coverage."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.assess import AssessError, assess, coverage, main
from agent.models import ChecklistRow
from agent.store import GraphStore, open_store
from rules.compile import compile_file

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "rules" / "fstec17-core.yaml"
GOLDEN = ROOT / "data" / "fixtures" / "graph" / "S9.expected.ttl"
EXPECTED = ROOT / "data" / "fixtures" / "expected" / "S9.findings.yaml"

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


@pytest.fixture(scope="module")
def compiled():
    return compile_file(CATALOG)


def store_of(*fragments: str) -> GraphStore:
    store = open_store(backend="memory")
    store.load(PREFIXES + "\n".join(fragments))
    return store


def asset(
    slug: str = "db01",
    type_name: str = "Database",
    zone: str = "zone:dmz",
    categories: tuple[str, ...] = ("cat:PDn",),
    privileges: tuple[str, ...] = (),
    confidence: str = "EXTRACTED",
) -> str:
    links = [f"sec:processes {category}" for category in categories]
    links += [f'sec:hasPrivilege "{level}"' for level in privileges]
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
    status: str | None = "implemented",
    evidence: tuple[str, ...] = (),
) -> str:
    """Внедрение меры; `status=None` — узла `sec:status` нет вовсе, как после плохого извлечения."""
    state = f'    sec:status "{status}" ;' if status is not None else ""
    links = "".join(f"    sec:evidencedBy {item} ;\n" for item in evidence)
    return (
        f"ci:{slug} a sec:ControlImplementation ;"
        f"    sec:instanceOf {control} ;"
        f"    sec:protects {protects} ;"
        f"{state}"
        f"{links}"
        f'    sec:confidence "EXTRACTED" .'
    )


def statement(slug: str, subject: str = "asset:db01", obj: str = "zone:dmz") -> str:
    return (
        f"stmt:{slug} a sec:Statement ;"
        f"    rdf:subject {subject} ;"
        f"    rdf:predicate sec:inZone ;"
        f"    rdf:object {obj} ."
    )


def only(rule_id: str, store: GraphStore, *, scenario_id: str = "S9"):
    return assess(store, compile_file(CATALOG), only_rule=rule_id, scenario_id=scenario_id)


# --- статусная матрица ----------------------------------------------------


def test_missing_control_is_zero_and_finding(compiled) -> None:
    # Мера есть на другом активе → статус missing, а не no_data
    store = store_of(
        asset(),
        statement("aaaaaaaaaaaaaaaa"),
        asset(slug="web01", type_name="Host"),
        control(slug="mfa-web", protects="asset:web01", evidence=("ev:policy-1",)),
    )
    report = assess(store, compiled, scenario_id="S9")

    row = next(item for item in report.checklist if item.asset_id == "asset:db01")
    assert row.status == "missing"
    assert row.score == 0.0
    assert row.ci_id is None
    assert row.severity_weight == 3
    assert row.asset_id == "asset:db01"


def test_finding_justifies_with_asset_statement_and_requirement(compiled) -> None:
    store = store_of(
        asset(),
        statement("aaaaaaaaaaaaaaaa"),
        statement("bbbbbbbbbbbbbbbb"),
        # Мера того же типа на другом активе → db01 получит missing
        asset(slug="web01", type_name="Host"),
        control(slug="mfa-web", protects="asset:web01", evidence=("ev:policy-1",)),
    )

    report = only("FSTEC17-IAF.1", store)

    finding = next(f for f in report.findings if f.subject == "asset:db01")
    assert finding.id == "fnd:FSTEC17-IAF.1-db01"
    assert finding.rule_id == "FSTEC17-IAF.1"
    assert finding.subject == "asset:db01"
    assert finding.type == "missing_control"
    assert finding.severity == "high"
    assert finding.status == "missing"
    assert finding.justified_by == [
        "asset:db01",
        "stmt:aaaaaaaaaaaaaaaa",
        "stmt:bbbbbbbbbbbbbbbb",
        "req:FSTEC17-IAF.1",
    ]


def test_implemented_with_evidence_is_compliant() -> None:
    store = store_of(asset(), control(evidence=("ev:policy-1",)))

    report = only("FSTEC17-IAF.1", store)

    row = report.checklist[0]
    assert row.status == "compliant"
    assert row.score == 1.0
    assert row.ci_id == "ci:mfa-01"
    assert row.evidence == ["ev:policy-1"]
    assert report.findings == []


def test_implemented_without_evidence_is_unconfirmed() -> None:
    report = only("FSTEC17-IAF.1", store_of(asset(), control()))

    row = report.checklist[0]
    assert row.status == "unconfirmed"
    assert row.score == 0.5
    assert report.findings[0].type == "unconfirmed_control"
    assert report.findings[0].severity == "medium"


def test_planned_is_partial() -> None:
    report = only("FSTEC17-IAF.1", store_of(asset(), control(status="planned")))

    row = report.checklist[0]
    assert row.status == "planned"
    assert row.score == 0.5
    assert report.findings[0].type == "unconfirmed_control"


def test_failed_uses_on_fail() -> None:
    report = only("FSTEC17-IAF.1", store_of(asset(), control(status="failed")))

    row = report.checklist[0]
    assert row.status == "failed"
    assert row.score == 0.0
    assert report.findings[0].type == "missing_control"
    assert report.findings[0].severity == "high"


@pytest.mark.parametrize(
    "status",
    [None, "", "in-review", "implimented", "активна", "unconfirmed"],
    ids=["нет-узла", "пустая-строка", "in-review", "implimented", "не-из-словаря", "unconfirmed"],
)
def test_any_status_outside_the_dictionary_is_unconfirmed(status: str | None) -> None:
    """Статус не из словаря — `unconfirmed`, а не `compliant`: опечатка не завышает покрытие.

    Доказательство приложено намеренно: только с ним видно разницу между «мусорный статус —
    это недоказанность» и «мусорный статус — это выполненная мера». Без доказательства
    `unconfirmed` даёт и то, и другое, и проверка становится вакуумной.
    """
    report = only(
        "FSTEC17-IAF.1", store_of(asset(), control(status=status, evidence=("ev:policy-1",)))
    )

    row = report.checklist[0]
    assert row.status == "unconfirmed"
    assert row.score == 0.5
    assert row.ci_id == "ci:mfa-01"
    assert [(item.type, item.severity) for item in report.findings] == [
        ("unconfirmed_control", "medium")
    ]
    assert report.coverage.coverage == 0.5


def test_garbage_status_is_unconfirmed_when_evidence_is_optional() -> None:
    """Где доказательство не требуется, мусорный статус тоже не становится соответствием."""
    store = store_of(
        asset(slug="adm-01", type_name="Account", zone="zone:admin", privileges=("admin",)),
        control(
            control="ctl:UniqueAccounts",
            slug="uniq-01",
            protects="asset:adm-01",
            status="in-review",
        ),
    )

    report = only("FSTEC17-IAF.2", store)

    assert report.checklist[0].status == "unconfirmed"
    assert report.checklist[0].score == 0.5
    # у IAF.2 нет `on_partial`, поэтому находка приходит из `on_fail`
    assert [(item.type, item.severity) for item in report.findings] == [
        ("missing_control", "medium")
    ]


def test_evidence_optional_rule_is_compliant_without_evidence() -> None:
    store = store_of(
        asset(slug="adm-01", type_name="Account", zone="zone:admin", privileges=("admin",)),
        control(control="ctl:UniqueAccounts", slug="uniq-01", protects="asset:adm-01"),
    )

    report = only("FSTEC17-IAF.2", store)

    assert report.checklist[0].status == "compliant"
    assert report.checklist[0].score == 1.0


def test_ambiguous_asset_is_unknown_and_excluded_from_denominator() -> None:
    store = store_of(asset(confidence="AMBIGUOUS"), control(evidence=("ev:policy-1",)))

    report = only("FSTEC17-IAF.1", store)

    assert report.checklist[0].status == "unknown"
    assert report.coverage.coverage == 0.0
    assert report.coverage.data_coverage == 0.0
    assert report.findings == []


def test_rule_does_not_apply_outside_scope() -> None:
    store = store_of(
        asset(slug="web01", type_name="Host", categories=()),
        control(slug="mfa-02", protects="asset:web01"),
    )

    report = only("FSTEC17-IAF.1", store)

    assert report.checklist == []
    assert report.findings == []


# --- несколько внедрений --------------------------------------------------


def test_compliant_wins_and_others_are_alternatives() -> None:
    store = store_of(
        asset(),
        control(slug="mfa-01", status="planned"),
        control(slug="mfa-02", evidence=("ev:policy-2",)),
    )

    report = only("FSTEC17-IAF.1", store)

    row = report.checklist[0]
    assert row.status == "compliant"
    assert row.ci_id == "ci:mfa-02"
    assert row.alternatives == ["ci:mfa-01"]


def test_evidence_beats_the_implementation_without_it() -> None:
    """Пара «доказанное + недоказанное» — случай реального извлечения: решает доказательство."""
    store = store_of(
        asset(),
        control(slug="mfa-01", status="implemented"),
        control(slug="mfa-02", evidence=("ev:policy-2",)),
    )

    report = only("FSTEC17-IAF.1", store)

    row = report.checklist[0]
    assert row.status == "compliant"
    assert row.score == 1.0
    assert row.ci_id == "ci:mfa-02"
    assert row.alternatives == ["ci:mfa-01"]
    assert row.evidence == ["ev:policy-2"]
    assert report.findings == []


def test_unconfirmed_beats_planned() -> None:
    store = store_of(
        asset(),
        control(slug="mfa-01", status="planned"),
        control(slug="mfa-02", status="implemented"),
    )

    report = only("FSTEC17-IAF.1", store)

    row = report.checklist[0]
    assert row.status == "unconfirmed"
    assert row.ci_id == "ci:mfa-02"
    assert row.alternatives == ["ci:mfa-01"]


def test_best_implementation_wins_even_if_another_one_failed() -> None:
    """В чек-листе лучшее из внедрений актива: `planned` перекрывает `failed` того же актива.

    `PRIORITY` упорядочен от соответствия к пробелу в данных, поэтому выигрывает наименее
    плохое внедрение. То, что просроченное внедрение при этом не даёт отдельной находки,
    — вопрос к продукту (`docs/09`, Т15); тест фиксирует фактический контракт.
    """
    store = store_of(
        asset(),
        control(slug="mfa-01", status="planned"),
        control(slug="mfa-02", status="failed"),
    )

    report = only("FSTEC17-IAF.1", store)

    row = report.checklist[0]
    assert row.status == "planned"
    assert row.score == 0.5
    assert row.ci_id == "ci:mfa-01"
    assert row.alternatives == ["ci:mfa-02"]
    assert [(item.type, item.severity) for item in report.findings] == [
        ("unconfirmed_control", "medium")
    ]


# --- правило без on_partial ------------------------------------------------

#: Боевое правило без `on_partial` (таких в каталоге 7 из 10): частичные статусы обязаны
#: получать находку из `on_fail`, иначе внедрение попадёт в отчёт без находки.
FALLBACK_RULE = "FSTEC17-UPD.1"


@pytest.mark.parametrize(
    ("status", "expected"),
    [("planned", "planned"), ("implemented", "unconfirmed"), ("in-review", "unconfirmed")],
    ids=["planned", "без-доказательства", "не-из-словаря"],
)
def test_rule_without_on_partial_falls_back_to_on_fail(
    compiled, status: str, expected: str
) -> None:
    """Частичный статус правила без `on_partial` даёт находку из `on_fail`, а не пустоту."""
    rule = next(item.rule for item in compiled if item.id == FALLBACK_RULE)
    assert rule.on_partial is None, (
        f"{FALLBACK_RULE} обзавелось on_partial — тест проверяет уже не фолбэк"
    )

    report = only(
        FALLBACK_RULE,
        store_of(asset(), control(control="ctl:LeastPrivilege", slug="lp-01", status=status)),
    )

    assert report.checklist[0].status == expected
    assert [(item.type, item.severity) for item in report.findings] == [("missing_control", "high")]
    assert [item.status for item in report.findings] == [expected]
    assert [item.id for item in report.findings] == [f"fnd:{FALLBACK_RULE}-db01"]


# --- только одно правило --------------------------------------------------


def test_only_rule_filters_catalog() -> None:
    report = only("FSTEC17-IAF.1", store_of(asset()))

    assert {row.rule_id for row in report.checklist} == {"FSTEC17-IAF.1"}


def test_only_rule_unknown_raises(compiled) -> None:
    with pytest.raises(AssessError):
        assess(store_of(asset()), compiled, only_rule="FSTEC17-NOPE")


def test_only_rule_meta_returns_meta_findings(compiled) -> None:
    report = assess(store_of(asset(), control()), compiled, only_rule="X-UNCONFIRMED")

    assert report.checklist == []
    assert [item.rule_id for item in report.findings] == ["X-UNCONFIRMED"]


def test_meta_rules_do_not_create_checklist_rows(compiled) -> None:
    report = assess(store_of(asset()), compiled, scenario_id="S9")

    assert "X-UNCONFIRMED" not in {row.rule_id for row in report.checklist}
    assert "X-UNCONFIRMED" not in {item.rule_id for item in report.findings}


# --- покрытие -------------------------------------------------------------


def row(
    rule_id: str,
    asset_id: str = "asset:a",
    *,
    status: str = "compliant",
    weight: int = 3,
    score: float = 1.0,
) -> ChecklistRow:
    return ChecklistRow(
        rule_id=rule_id,
        asset_id=asset_id,
        status=status,
        severity_weight=weight,
        score=score,
    )


def test_coverage_known_numbers() -> None:
    rows = [
        row("R1"),
        row("R2", status="missing", score=0.0),
        row("R3", asset_id="asset:b", status="unconfirmed", weight=2, score=0.5),
        row("R4", asset_id="asset:b", status="unknown", weight=1, score=0.0),
    ]

    result = coverage(rows)

    assert result.coverage == 0.5
    assert result.coverage_by_severity == {"high": 0.5, "medium": 0.5}
    assert result.data_coverage == 0.75  # 3 scored / 4 total rows
    assert result.assessed_rows == 3
    assert result.top_gaps == ["R2", "R3"]


def test_coverage_without_rows_is_zero() -> None:
    result = coverage([])

    assert result.coverage == 0.0
    assert result.data_coverage == 0.0
    assert result.top_gaps == []


def test_coverage_without_gaps_has_empty_top_gaps() -> None:
    assert coverage([row("R1"), row("R2")]).top_gaps == []


# --- детерминизм и интеграция --------------------------------------------


def test_checklist_is_sorted_by_rule_and_asset(compiled) -> None:
    store = store_of(
        asset(),
        asset(slug="web01", type_name="Host", categories=()),
    )

    report = assess(store, compiled, scenario_id="S9")

    keys = [(item.rule_id, item.asset_id) for item in report.checklist]
    assert keys == sorted(keys)


def test_two_runs_give_identical_json(compiled) -> None:
    store = store_of(asset(), control(status="planned"))

    first = assess(store, compiled, scenario_id="S9").model_dump_json()
    second = assess(store, compiled, scenario_id="S9").model_dump_json()

    assert first == second


def test_golden_s9_is_assessed_without_controls(compiled) -> None:
    # S9 has no ControlImplementation nodes → every row is unknown + no_data
    store = open_store(backend="memory")
    store.load(GOLDEN.read_text(encoding="utf-8"))

    report = assess(store, compiled, scenario_id="S9")

    row = next(item for item in report.checklist if item.rule_id == "FSTEC17-IAF.1")
    assert row.asset_id == "asset:db-pdn-s2"
    assert row.status == "unknown"
    assert row.reason == "no_data"
    assert report.findings == []


def test_golden_s9_matches_expected_findings(compiled) -> None:
    # S9 has no ControlImplementation nodes → no_data for every rule → no findings.
    store = open_store(backend="memory")
    store.load(GOLDEN.read_text(encoding="utf-8"))
    report = assess(store, compiled, scenario_id="S9")

    assert report.findings == []


# --- CLI ------------------------------------------------------------------


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "data" / "graph").mkdir(parents=True)
    (tmp_path / "data" / "graph" / "S9.ttl").write_text(
        GOLDEN.read_text(encoding="utf-8"), encoding="utf-8"
    )
    return tmp_path


def test_cli_writes_json_and_prints_table(workspace: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(workspace)

    code = main(["--scenario", "S9", "--only-rule", "FSTEC17-IAF.1"])

    out = workspace / "eval" / "results" / "S9-assess" / "assess.json"
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0
    assert payload["scenario_id"] == "S9"
    assert payload["checklist"][0]["status"] == "unknown"
    printed = capsys.readouterr().out
    assert "FSTEC17-IAF.1" in printed
    assert "asset:db-pdn-s2" in printed


def test_cli_missing_graph_exits_2(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)

    code = main(["--scenario", "S1"])

    assert code == 2
    assert "S1" in capsys.readouterr().err
