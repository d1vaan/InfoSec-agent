"""Контракт U-18: ожидаемые находки, загрузка и сопоставление с выданными."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent.models import Finding
from eval.dataset import (
    DatasetError,
    MatchReport,
    load_expected,
    match,
)

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "data" / "scenarios"


def finding(
    rule: str,
    subject: str,
    *,
    severity: str = "high",
    status: str | None = None,
    fid: str | None = None,
) -> Finding:
    slug = subject.removeprefix("asset:").removeprefix("ci:")
    return Finding(
        id=fid or f"fnd:{rule}-{slug}",
        rule_id=rule,
        subject=subject,
        type="missing_control",
        severity=severity,
        status=status,
        justified_by=["asset:any"],
    )


def expected_s2():
    return load_expected("S2")


def test_expected_counts_match_the_frozen_manifest() -> None:
    """42 ассерта: 14 положительных и 28 запрещающих (`data/gold/manifest.yaml`)."""
    total = [item for scenario in ("S1", "S2", "S3") for item in load_expected(scenario)]

    assert len(total) == 42
    assert sum(1 for item in total if not item.forbidden) == 14
    assert sum(1 for item in total if item.forbidden) == 28


def test_s1_is_a_control_group_without_positive_asserts() -> None:
    items = load_expected("S1")

    assert len(items) == 14
    assert all(item.forbidden for item in items)


def test_s2_has_nine_positive_and_seven_forbidden() -> None:
    items = expected_s2()

    assert len(items) == 16
    assert sum(1 for item in items if item.forbidden) == 7
    assert {item.asset for item in items if item.id == "fnd:X-UNCONFIRMED-backup-db-01"} == {
        "ci:backup-db-01"
    }


def test_s2_pins_the_pair_of_implementations() -> None:
    """Пара внедрений одной меры (ADR-0018): недоказанное видно, строка актива закрыта."""
    pair = {
        item.id: item.forbidden
        for item in expected_s2()
        if item.id in {"fnd:X-UNCONFIRMED-logs-ad-02", "fnd:FSTEC17-RSB.2-ad-s2"}
    }

    assert pair == {
        "fnd:X-UNCONFIRMED-logs-ad-02": False,
        "fnd:FSTEC17-RSB.2-ad-s2": True,
    }


def test_expected_ids_are_unique_and_keys_do_not_collide() -> None:
    items = expected_s2()

    assert len({item.id for item in items}) == len(items)
    assert len({(item.rule, item.asset) for item in items}) == len(items)


def test_load_expected_accepts_a_directory() -> None:
    assert len(load_expected(SCENARIOS / "S3")) == 12


def test_missing_scenario_names_the_path(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="S404"):
        load_expected("S404", scenarios_dir=tmp_path)


def test_duplicate_key_is_rejected(tmp_path: Path) -> None:
    scenario = tmp_path / "S1" / "expected"
    scenario.mkdir(parents=True)
    (scenario / "findings.yaml").write_text(
        "- id: fnd:A-a\n"
        "  rule: FSTEC17-IAF.1\n"
        "  asset: asset:a\n"
        "  severity: high\n"
        "- id: fnd:A-a-2\n"
        "  rule: FSTEC17-IAF.1\n"
        "  asset: asset:a\n"
        "  severity: high\n",
        encoding="utf-8",
    )

    with pytest.raises(DatasetError, match="дважд"):
        load_expected(scenario)


def test_invalid_record_is_rejected_with_context(tmp_path: Path) -> None:
    scenario = tmp_path / "S1" / "expected"
    scenario.mkdir(parents=True)
    (scenario / "findings.yaml").write_text(
        "- id: fnd:A-a\n  rule: FSTEC17-IAF.1\n  asset: asset:a\n  severity: huge\n",
        encoding="utf-8",
    )

    with pytest.raises(DatasetError, match="findings.yaml"):
        load_expected(scenario)


def test_perfect_cell_matches_every_positive() -> None:
    expected = expected_s2()
    report = match(
        [
            finding(item.rule, item.asset, severity=item.severity)
            for item in expected
            if not item.forbidden
        ],
        expected,
    )

    assert isinstance(report, MatchReport)
    assert len(report.matched) == 9
    assert report.missed == []
    assert report.unexpected == []
    assert report.forbidden_hits == []
    assert report.expected_positive == 9
    assert report.produced == 9


def test_forbidden_assert_is_a_false_positive_not_a_match() -> None:
    expected = expected_s2()
    report = match([finding("FSTEC17-RSB.1", "asset:admws-s2")], expected)

    assert report.matched == []
    assert report.forbidden_hits == ["fnd:FSTEC17-RSB.1-admws-s2"]
    assert report.unexpected == []
    assert report.produced == 1


def test_unknown_pair_is_unexpected_and_duplicate_counts_once() -> None:
    expected = expected_s2()
    items = [
        finding("FSTEC17-RSB.2", "asset:bkp-s2"),
        finding("FSTEC17-RSB.2", "asset:bkp-s2", fid="fnd:FSTEC17-RSB.2-bkp-s2-dup"),
        finding("FSTEC17-ZNI.1", "asset:db-pdn-s2"),
    ]

    report = match(items, expected)

    assert len(report.matched) == 1
    assert report.unexpected == ["fnd:FSTEC17-RSB.2-bkp-s2-dup", "fnd:FSTEC17-ZNI.1-db-pdn-s2"]
    assert report.produced == 3


def test_missed_expectation_is_reported_by_id() -> None:
    expected = [item for item in expected_s2() if not item.forbidden]
    produced = [
        finding(item.rule, item.asset, severity=item.severity)
        for item in expected
        if item.id != "fnd:FSTEC17-ANZ.1-portal-s2"
    ]

    report = match(produced, expected)

    assert report.missed == ["fnd:FSTEC17-ANZ.1-portal-s2"]
    assert len(report.matched) == 8


def test_severity_and_status_are_compared_only_where_asserted() -> None:
    expected = load_expected("S3")
    positives = [item for item in expected if not item.forbidden]
    produced = [
        finding(
            item.rule,
            item.asset,
            severity="critical" if item.id == "fnd:FSTEC17-IAF.1-portal-kadry" else item.severity,
            status=item.status or "missing",
        )
        for item in positives
    ]

    report = match(produced, expected)
    by_id = {item.expected_id: item for item in report.matched}

    assert by_id["fnd:FSTEC17-IAF.1-portal-kadry"].severity_ok is False
    assert by_id["fnd:X-CONTRADICTION-portal-kadry-processes"].status_ok is None
    assert by_id["fnd:FSTEC17-RSB.2-bkp-kadry"].status_ok is True


def test_control_group_without_findings_is_clean() -> None:
    report = match([], load_expected("S1"))

    assert report.matched == []
    assert report.missed == []
    assert report.unexpected == []
    assert report.forbidden_hits == []
    assert report.expected_positive == 0
    assert report.produced == 0
