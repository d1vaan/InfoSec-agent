"""Сквозная проверка сценария S1: зрелый контур → граф → ноль находок."""

from __future__ import annotations

from pathlib import Path

import yaml

from agent.assess import assess
from agent.build import build_scenario
from agent.explain import main as explain_main
from agent.llm.client import RecordedClient
from agent.settings import Settings
from agent.store import compact_iri, expand_iri, open_store
from rules.compile import compile_file

ROOT = Path(__file__).resolve().parents[1]
S1 = ROOT / "data" / "scenarios" / "S1"
EXTRACT = ROOT / "data" / "fixtures" / "llm" / "extract-v1"
FIXTURES = EXTRACT / "S1"
CATALOG = ROOT / "rules" / "fstec17-core.yaml"
RUN_DATE = "2026-12-10"

# Ровно те строки, которые даёт каталог правил на этом корпусе: два АРМ под
# ИАФ.2 и ЗНИ.1, БД под УПД.1 и A.8.13, приложения/сервисы в ЛВС под РСБ.2,
# веб-интерфейс под АНЗ.1, шлюз под A.8.8.
EXPECTED_CHECKLIST = {
    ("FSTEC17-IAF.2", "asset:admws-s1"),
    ("FSTEC17-IAF.2", "asset:jump-s1"),
    ("FSTEC17-ZNI.1", "asset:admws-s1"),
    ("FSTEC17-ZNI.1", "asset:jump-s1"),
    ("FSTEC17-UPD.1", "asset:db-s1"),
    ("ISO-A.8.13", "asset:db-s1"),
    ("FSTEC17-RSB.2", "asset:app-s1"),
    ("FSTEC17-ANZ.1", "asset:web-s1"),
    ("ISO-A.8.8", "asset:vpn-s1"),
}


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
    return yaml.safe_load((S1 / "expected" / "findings.yaml").read_text(encoding="utf-8"))


def built(tmp_path: Path):
    summary = build_scenario(
        S1, settings_for(tmp_path), RecordedClient(FIXTURES), run_date=RUN_DATE
    )
    store = open_store(backend="memory")
    store.load(summary.graph_path.read_text(encoding="utf-8"))
    return summary, store, assess(store, compile_file(CATALOG), scenario_id="S1")


def test_s1_builds_every_document_without_loss(tmp_path: Path) -> None:
    summary, _, _ = built(tmp_path)

    assert summary.scenario_id == "S1"
    assert summary.documents == 12
    assert summary.chunks == 12
    assert summary.extracted == 12
    assert summary.quarantined_chunks == []
    assert summary.quarantine_share == 0.0
    # Шумовые документы дают `empty_extraction` — это норма; расхождения
    # «сущность манифеста не подтверждена корпусом» быть не должно.
    assert not [w for w in summary.warnings if "manifest_absent" in w]
    assert len([w for w in summary.warnings if w.endswith(":empty_extraction")]) == 4


def test_s1_graph_conforms_and_nothing_is_quarantined(tmp_path: Path) -> None:
    summary, store, _ = built(tmp_path)

    assert summary.conforms is True
    assert summary.quarantined_nodes == []
    # Все зоны в документах совпадают, поэтому каждая сущность на месте.
    assets = sum(
        len(store.query(f"SELECT ?a WHERE {{ ?a a sec:{kind} }}"))
        for kind in ("Host", "Service", "Application", "Database", "NetworkDevice")
    )
    assert assets == 10
    assert len(store.query("SELECT ?c WHERE { ?c a sec:ControlImplementation }")) == 13


def test_s1_checklist_covers_exactly_the_applicable_rules(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    rows = {(row.rule_id, row.asset_id) for row in result.checklist}
    assert rows == EXPECTED_CHECKLIST
    assert all(row.status == "compliant" for row in result.checklist)


def test_s1_has_no_findings_at_all(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    assert result.findings == []


def test_s1_forbidden_findings_are_absent(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    forbidden = {item["id"] for item in expected() if item.get("forbidden")}
    assert forbidden, "эталон контрольной группы — это список запрещённых находок"
    assert all(item.get("forbidden") is True for item in expected())
    assert {item.id for item in result.findings}.isdisjoint(forbidden)


def test_s1_coverage_is_full_and_data_coverage_too(tmp_path: Path) -> None:
    _, _, result = built(tmp_path)

    assert result.coverage.coverage == 1.0
    assert result.coverage.coverage_by_severity == {"high": 1.0, "medium": 1.0}
    assert result.coverage.data_coverage == 1.0
    assert result.coverage.top_gaps == []


def test_s1_control_implementations_are_all_evidenced(tmp_path: Path) -> None:
    _, store, _ = built(tmp_path)

    # Ядро тезиса: «внедрено» без доказательства — находка. В зрелом контуре
    # у каждой меры есть `evidencedBy`, иначе тест выше уже упал бы на X-UNCONFIRMED.
    rows = store.query(
        "SELECT ?ci WHERE { ?ci a sec:ControlImplementation . "
        "FILTER NOT EXISTS { ?ci sec:evidencedBy ?ev } }"
    )
    assert rows == []


def test_s1_vpn_service_has_an_owner_host(tmp_path: Path) -> None:
    _, store, _ = built(tmp_path)

    rows = store.query(f"SELECT ?host WHERE {{ <{expand_iri('asset:vpn-s1')}> sec:runsOn ?host }}")
    assert [compact_iri(row["host"]) for row in rows] == ["asset:fw-s1"]


def test_s1_pdn_assets_have_exactly_one_zone(tmp_path: Path) -> None:
    _, store, _ = built(tmp_path)

    for asset in ("web-s1", "app-s1", "db-s1", "bkp-s1"):
        rows = store.query(f"SELECT ?z WHERE {{ <{expand_iri(f'asset:{asset}')}> sec:inZone ?z }}")
        assert len(rows) == 1, asset


def test_s1_is_deterministic(tmp_path: Path) -> None:
    """Повтор прогона даёт те же байты; межпроцессная проверка — в test_determinism.py."""
    first, _, first_result = built(tmp_path)
    graph = first.graph_path.read_bytes()
    assessment = first_result.model_dump_json(indent=2)
    second, _, second_result = built(tmp_path)

    assert first.canonical_hash == second.canonical_hash
    assert second.graph_path.read_bytes() == graph, "граф собрался другими байтами"
    assert second_result.model_dump_json(indent=2) == assessment, "оценка собралась другими байтами"


def test_s1_explain_runs_without_fixtures_when_there_is_nothing_to_explain(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    summary, _, _ = built(tmp_path)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data" / "graph").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "graph" / "S1.ttl").write_text(
        summary.graph_path.read_text(encoding="utf-8"), encoding="utf-8"
    )
    # Каталога explain-v1/S1 не существует: объяснять нечего — это не ошибка.
    code = explain_main(["--scenario", "S1"])

    assert code == 0
    assert "находок 0" in capsys.readouterr().out
