"""Сквозная проверка сценария S3: корпус-ловушка → граф → находки по эталону."""

from __future__ import annotations

from pathlib import Path

import yaml

from agent.assess import assess
from agent.build import build_scenario
from agent.explain import build_subgraph, explain
from agent.llm.client import RecordedClient
from agent.settings import Settings
from agent.store import compact_iri, open_store
from rules.compile import compile_file

ROOT = Path(__file__).resolve().parents[1]
S3 = ROOT / "data" / "scenarios" / "S3"
EXTRACT = ROOT / "data" / "fixtures" / "llm" / "extract-v1"
FIXTURES = EXTRACT / "S3"
EXPLAIN = ROOT / "data" / "fixtures" / "llm" / "explain-v1" / "S3"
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
    return yaml.safe_load((S3 / "expected" / "findings.yaml").read_text(encoding="utf-8"))


def built(tmp_path: Path):
    summary = build_scenario(
        S3, settings_for(tmp_path), RecordedClient(FIXTURES), run_date=RUN_DATE
    )
    store = open_store(backend="memory")
    store.load(summary.graph_path.read_text(encoding="utf-8"))
    return summary, store, assess(store, compile_file(CATALOG), scenario_id="S3")


def test_s3_builds_all_chunks_without_extraction_loss(tmp_path: Path) -> None:
    summary, _, _ = built(tmp_path)

    assert summary.scenario_id == "S3"
    assert summary.documents == 13
    assert summary.chunks == 13
    assert summary.quarantined_chunks == []
    assert summary.quarantine_share == 0.0
    assert summary.warnings, "предупреждения об отсутствующих приложениях должны дойти до отчёта"


def test_s3_conflicting_database_goes_to_quarantine(tmp_path: Path) -> None:
    summary, store, result = built(tmp_path)

    # Реестр-2023 держит БД в ЛВС, реестр-2025 и схема сети — в ДМЗ: две зоны.
    # Нарушение фиксируется формой, узел изолируется до оценки, а не «исправляется» молча.
    assert summary.conforms is False
    assert summary.quarantined_nodes == ["asset:db-kadry"]
    assert store.query("SELECT ?s WHERE { ?s a sec:Database }") == []
    assert all(row.asset_id != "asset:db-kadry" for row in result.checklist)


def test_s3_findings_match_expected(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    found = {item.id for item in result.findings}
    wanted = {item["id"] for item in expected() if not item.get("forbidden")}
    forbidden = {item["id"] for item in expected() if item.get("forbidden")}

    assert found == wanted
    assert found.isdisjoint(forbidden)


def test_s3_contradiction_keeps_both_sources(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    contradiction = [item for item in result.findings if item.rule_id == "X-CONTRADICTION"]
    assert [item.subject for item in contradiction] == ["asset:portal-kadry"]

    statements = set(contradiction[0].justified_by)
    assert len(statements) == 4, "в обосновании — субъект и по утверждению на каждый источник"
    assert contradiction[0].severity == "high"


def test_s3_same_short_name_is_not_merged(tmp_path: Path) -> None:
    _, store, result = built(tmp_path)

    hosts = {
        compact_iri(row["host"]) for row in store.query("SELECT ?host WHERE { ?host a sec:Host }")
    }
    assert {"asset:kadry-01-arm", "asset:kadry-01-print"} <= hosts
    assert not [item for item in result.findings if item.subject == "asset:kadry-01-print"]


def test_s3_noise_documents_do_not_produce_threats(tmp_path: Path) -> None:
    _, store, _ = built(tmp_path)

    assert store.query("SELECT ?threat WHERE { ?threat a sec:Threat }") == []


def test_s3_declared_but_unproven_controls_are_findings(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    unconfirmed = {item.subject for item in result.findings if item.rule_id == "X-UNCONFIRMED"}
    assert unconfirmed == {"ci:logs-bkp-kadry-01", "ci:mfa-admin-kadry-01"}

    bkp = next(
        row
        for row in result.checklist
        if row.rule_id == "FSTEC17-RSB.2" and row.asset_id == "asset:bkp-kadry"
    )
    assert bkp.status == "unconfirmed"
    assert bkp.evidence == []


def test_s3_coverage_and_data_coverage(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    assert result.coverage.data_coverage == 0.9
    assert result.coverage.coverage == 0.8913
    assert result.coverage.top_gaps


def test_s3_is_deterministic(tmp_path: Path) -> None:
    """Повтор прогона даёт те же байты; межпроцессная проверка — в test_determinism.py."""
    first, _, first_result = built(tmp_path)
    graph = first.graph_path.read_bytes()
    assessment = first_result.model_dump_json(indent=2)
    second, _, second_result = built(tmp_path)

    assert first.canonical_hash == second.canonical_hash
    assert second.graph_path.read_bytes() == graph, "граф собрался другими байтами"
    assert second_result.model_dump_json(indent=2) == assessment, "оценка собралась другими байтами"


def test_s3_explanations_drop_claims_outside_subgraph(tmp_path: Path) -> None:
    _, store, result = built(tmp_path)
    client = RecordedClient(EXPLAIN)

    explanations = [explain(item, build_subgraph(store, item), client) for item in result.findings]

    # IAF.2 ушла в no_data (СП-2): объяснений на одно меньше
    assert len(explanations) == 5
    assert all(item.status == "ok" for item in explanations)
    # Записанные ответы намеренно содержат две ссылки вне подграфа — обе отброшены
    # целиком вместе с утверждением, а остальные утверждения сохранены.
    dropped = [text for item in explanations for text in item.dropped]
    assert dropped == [
        "Многофакторная аутентификация портала внедрена приказом 2022 года.",
        "Работа сбора журналов подтверждена актом аудита 2025 года.",
    ]
    assert all(item.claims for item in explanations)
