"""Сквозная проверка сценария S2: корпус → граф → оценка по эталону находок."""

from __future__ import annotations

from pathlib import Path

import yaml

from agent.assess import assess
from agent.build import build_scenario
from agent.llm.client import RecordedClient
from agent.settings import Settings
from agent.store import open_store
from rules.compile import compile_file

ROOT = Path(__file__).resolve().parents[1]
S2 = ROOT / "data" / "scenarios" / "S2"
EXTRACT = ROOT / "data" / "fixtures" / "llm" / "extract-v1"
FIXTURES = EXTRACT / "S2"
CATALOG = ROOT / "rules" / "fstec17-core.yaml"
RUN_DATE = "2026-12-09"


def settings_for(tmp_path: Path) -> Settings:
    return Settings(
        llm_backend="recorded",
        extractor_model="recorded",
        explainer_model="recorded",
        fixtures_dir=EXTRACT,
        prompt_version="v1",
        graph_dir=tmp_path / "data" / "graph",
        runs_dir=tmp_path / "eval" / "results",
    )


def expected() -> list[dict]:
    return yaml.safe_load((S2 / "expected" / "findings.yaml").read_text(encoding="utf-8"))


def built(tmp_path: Path):
    summary = build_scenario(
        S2, settings_for(tmp_path), RecordedClient(FIXTURES), run_date=RUN_DATE
    )
    store = open_store(backend="memory")
    store.load(summary.graph_path.read_text(encoding="utf-8"))
    return summary, store, assess(store, compile_file(CATALOG), scenario_id="S2")


def test_s2_builds_without_quarantine(tmp_path: Path) -> None:
    summary, _, _ = built(tmp_path)

    assert summary.scenario_id == "S2"
    assert summary.quarantined_chunks == []
    assert summary.conforms is True
    assert summary.quarantined_nodes == []
    assert summary.statements >= 20


def test_s2_findings_match_expected(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    found = {item.id for item in result.findings}
    wanted = {item["id"] for item in expected() if not item.get("forbidden")}
    forbidden = {item["id"] for item in expected() if item.get("forbidden")}

    assert found == wanted
    assert found.isdisjoint(forbidden)


def test_s2_no_findings_on_covered_assets(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    # ad-s2 и cicd-s2 покрыты документами полностью: находок по ним быть не должно.
    clean = {"asset:ad-s2", "asset:cicd-s2"}
    assert not [item for item in result.findings if item.subject in clean]
    compliant = {
        (row.rule_id, row.asset_id) for row in result.checklist if row.status == "compliant"
    }
    assert ("FSTEC17-RSB.2", "asset:ad-s2") in compliant


def test_s2_proven_implementation_covers_the_unproven_one(tmp_path: Path) -> None:
    """Два внедрения одной меры: чек-лист закрывает доказанное, недоказанное видно отдельно."""
    _, _, result = built(tmp_path)
    findings = {item.id for item in result.findings}

    row = next(
        item
        for item in result.checklist
        if item.rule_id == "FSTEC17-RSB.2" and item.asset_id == "asset:ad-s2"
    )
    assert row.status == "compliant"
    assert row.score == 1.0
    assert row.ci_id == "ci:logs-ad-01"
    assert row.evidence == ["ev:siem-export-2025"]
    assert row.alternatives == ["ci:logs-ad-02"]
    assert "fnd:FSTEC17-RSB.2-ad-s2" not in findings
    assert "fnd:X-UNCONFIRMED-logs-ad-02" in findings


def test_s2_warnings_are_attributed_and_do_not_block_build(tmp_path: Path) -> None:
    summary, _, result = built(tmp_path)

    # Пробелы в документах фиксируются с привязкой к чанку, но сборку не роняют.
    assert summary.warnings
    assert all(item.startswith("doc:") for item in summary.warnings)
    assert any("empty_extraction" in item for item in summary.warnings)
    assert result.coverage.data_coverage == 0.6923


def test_s2_coverage_and_data_coverage(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    assert result.coverage.data_coverage == 0.6923
    assert 0.5 <= result.coverage.coverage <= 0.7
    assert result.coverage.top_gaps


def test_s2_is_deterministic(tmp_path: Path) -> None:
    """Повтор прогона даёт те же байты; межпроцессная проверка — в test_determinism.py."""
    first, _, first_result = built(tmp_path)
    graph = first.graph_path.read_bytes()
    assessment = first_result.model_dump_json(indent=2)
    second, _, second_result = built(tmp_path)

    assert first.canonical_hash == second.canonical_hash
    assert second.graph_path.read_bytes() == graph, "граф собрался другими байтами"
    assert second_result.model_dump_json(indent=2) == assessment, "оценка собралась другими байтами"
