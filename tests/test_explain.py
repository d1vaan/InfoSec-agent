"""Контракт U-13: подграф обоснования и объяснение с проверкой ссылок."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from agent import explain as explain_module
from agent.build import build_scenario
from agent.explain import (
    PROMPT_VERSION,
    ExplainError,
    build_prompt,
    build_subgraph,
    explain,
    main,
    postcheck,
    unsupported_claim_rate,
)
from agent.llm.client import LlmResponse, LLMResponseError, RecordedClient
from agent.models import Claim, Explanation, Finding
from agent.settings import Settings
from agent.store import compact_iri, open_store

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "data" / "fixtures" / "graph" / "S9.expected.ttl"
FIXTURES = ROOT / "data" / "fixtures" / "llm" / "explain-v1" / "S9"
CATALOG = ROOT / "rules" / "fstec17-core.yaml"

FINDING = Finding(
    id="fnd:FSTEC17-IAF.1-db-pdn-s2",
    rule_id="FSTEC17-IAF.1",
    subject="asset:db-pdn-s2",
    type="missing_control",
    severity="high",
    status="missing",
    justified_by=[
        "asset:db-pdn-s2",
        "stmt:ac8fd2f6b074f124",
        "stmt:f34e03385b62b38b",
        "req:FSTEC17-IAF.1",
    ],
)


@pytest.fixture(scope="module")
def golden():
    store = open_store(backend="memory")
    store.load(GOLDEN.read_text(encoding="utf-8"))
    return store


class StubClient:
    """Клиент, отдающий заранее заданные ответы по порядку."""

    def __init__(self, *answers: dict) -> None:
        self._answers = list(answers)
        self.calls = 0
        self.last_user = ""

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls += 1
        self.last_user = user
        data = self._answers[min(self.calls - 1, len(self._answers) - 1)]
        return LlmResponse(data=data, model="stub", tokens_in=0, tokens_out=0, usd=0.0, seconds=0.0)


def claim(text: str, *cites: str) -> Claim:
    return Claim.model_validate({"text": text, "cites": list(cites)})


# --- подграф --------------------------------------------------------------


def test_subgraph_contains_asset_facts(golden) -> None:
    triples = build_subgraph(golden, FINDING)

    assert (
        "https://uniit.ru/id/asset/db-pdn-s2",
        "https://uniit.ru/ontology/sec#inZone",
        "https://uniit.ru/ontology/zone#dmz",
    ) in triples
    assert any("db-pdn-s2" in subject for subject, _, _ in triples)


def test_subgraph_reaches_statements_of_finding(golden) -> None:
    triples = build_subgraph(golden, FINDING)

    subjects = {subject for subject, _, _ in triples}
    assert "https://uniit.ru/id/stmt/ac8fd2f6b074f124" in subjects
    assert "https://uniit.ru/id/stmt/f34e03385b62b38b" in subjects


def test_subgraph_skips_unrelated_asset(golden) -> None:
    triples = build_subgraph(golden, FINDING)

    assert not any("web-pay-01" in " ".join(triple) for triple in triples)


def test_subgraph_is_deterministic(golden) -> None:
    assert build_subgraph(golden, FINDING) == build_subgraph(golden, FINDING)


def test_subgraph_stops_at_max_triples(golden) -> None:
    triples = build_subgraph(golden, FINDING, max_triples=3)

    assert len(triples) == 3
    assert triples == sorted(triples)


def test_subgraph_rejects_non_positive_limit(golden) -> None:
    with pytest.raises(ValueError):
        build_subgraph(golden, FINDING, max_triples=0)


def test_subgraph_of_missing_node_is_empty(golden) -> None:
    stranger = FINDING.model_copy(update={"subject": "asset:ghost-01"})

    assert build_subgraph(golden, stranger) == []


def test_prompt_lists_only_graph_ids(golden) -> None:
    subgraph = build_subgraph(golden, FINDING)

    system, user = build_prompt(FINDING, subgraph)

    assert "asset:db-pdn-s2" in user
    assert "stmt:ac8fd2f6b074f124" in user
    assert "zone:dmz" in user
    assert "asset:web-pay-01" not in user
    assert "JSON" in system


# --- постпроверка ---------------------------------------------------------


def allowed_of(store, finding) -> set[str]:
    return {
        compact_iri(value)
        for triple in build_subgraph(store, finding)
        for value in (triple[0], triple[2])
        if value.startswith("https://uniit.ru/id/")
    }


def test_postcheck_keeps_valid_claims() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        summary="Мера отсутствует",
        claims=[claim("База в демилитаризованной зоне", "asset:db-pdn-s2", "zone:dmz")],
    )

    result = postcheck(explanation, {"asset:db-pdn-s2", "zone:dmz"})

    assert result.claims == explanation.claims
    assert result.dropped == []


def test_postcheck_drops_foreign_citation() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        claims=[
            claim("База в демилитаризованной зоне", "asset:db-pdn-s2"),
            claim("Политика требует MFA", "doc:policy-2025"),
        ],
    )

    result = postcheck(explanation, {"asset:db-pdn-s2"})

    assert [item.text for item in result.claims] == ["База в демилитаризованной зоне"]
    assert result.dropped == ["Политика требует MFA"]


def test_postcheck_drops_empty_cites() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        claims=[claim("Мера не внедрена"), claim("Зона — dmz", "zone:dmz")],
    )

    result = postcheck(explanation, {"zone:dmz"})

    assert [item.text for item in result.claims] == ["Зона — dmz"]
    assert result.dropped == ["Мера не внедрена"]


def test_postcheck_drops_claim_with_one_bad_cite() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        claims=[claim("База в зоне", "asset:db-pdn-s2", "doc:policy-2025")],
    )

    result = postcheck(explanation, {"asset:db-pdn-s2"})

    assert result.claims == []
    assert result.dropped == ["База в зоне"]


def test_postcheck_preserves_total_claims() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        claims=[claim("а", "asset:db-pdn-s2"), claim("б", "doc:ghost"), claim("в")],
        dropped=["старое"],
    )

    result = postcheck(explanation, {"asset:db-pdn-s2"})

    before = len(explanation.claims) + len(explanation.dropped)
    after = len(result.claims) + len(result.dropped)
    assert before == after == 4


def test_unsupported_rate_is_share_of_dropped() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        claims=[claim("а", "asset:db-pdn-s2")],
        dropped=["б", "в"],
    )

    assert unsupported_claim_rate(explanation) == round(2 / 3, 4)


def test_unsupported_rate_without_claims_is_zero() -> None:
    assert unsupported_claim_rate(Explanation(finding_id=FINDING.id)) == 0.0


# --- вызов модели ---------------------------------------------------------


def test_explain_uses_fixture_and_drops_broken_claim() -> None:
    subgraph = build_subgraph(_golden_store(), FINDING)

    result = explain(FINDING, subgraph, RecordedClient(FIXTURES))

    assert result.finding_id == FINDING.id
    assert result.status == "ok"
    assert len(result.claims) == 2
    assert result.dropped == ["Политика 2025 требует MFA для всех баз с ПДн"]
    assert all(item.cites for item in result.claims)


def test_explain_passes_allowed_ids_to_prompt() -> None:
    client = StubClient({"summary": "", "claims": [{"text": "Зона — dmz", "cites": ["zone:dmz"]}]})

    explain(FINDING, build_subgraph(_golden_store(), FINDING), client)

    assert "zone:dmz" in client.last_user


def test_explain_retries_once_on_invalid_answer() -> None:
    client = StubClient(
        {"summary": 1, "claims": []},
        {"summary": "ok", "claims": [{"text": "Зона — dmz", "cites": ["zone:dmz"]}]},
    )

    result = explain(FINDING, build_subgraph(_golden_store(), FINDING), client)

    assert client.calls == 2
    assert len(result.claims) == 1


def test_explain_gives_up_after_retry() -> None:
    client = StubClient({"summary": 1, "claims": []})

    with pytest.raises(ExplainError) as exc:
        explain(FINDING, build_subgraph(_golden_store(), FINDING), client)

    assert client.calls == 2
    assert FINDING.id in str(exc.value)


def test_explain_wraps_unavailable_model(tmp_path: Path) -> None:
    with pytest.raises(ExplainError):
        explain(FINDING, build_subgraph(_golden_store(), FINDING), RecordedClient(tmp_path))


def _golden_store():
    store = open_store(backend="memory")
    store.load(GOLDEN.read_text(encoding="utf-8"))
    return store


# --- CLI ------------------------------------------------------------------


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "data" / "graph").mkdir(parents=True)
    (tmp_path / "data" / "graph" / "S9.ttl").write_text(
        GOLDEN.read_text(encoding="utf-8"), encoding="utf-8"
    )
    target = tmp_path / "data" / "fixtures" / "llm" / "explain-v1" / "S9"
    target.mkdir(parents=True)
    for item in FIXTURES.glob("*.json"):
        (target / item.name).write_text(item.read_text(encoding="utf-8"), encoding="utf-8")
    return tmp_path


def test_cli_explains_every_finding(workspace: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(workspace)

    code = main(["--scenario", "S9"])

    out = workspace / "eval" / "results" / "S9-explain" / "explain.json"
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0
    assert payload["scenario_id"] == "S9"
    # СП-2: в S9 ни одна требуемая мера не заявлена — все строки no_data,
    # находок нет, объяснять нечего.
    assert payload["explanations"] == []
    assert payload["unsupported_claim_rate"] == 0
    assert "S9" in capsys.readouterr().out


def test_cli_missing_graph_exits_2(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)

    code = main(["--scenario", "S1"])

    assert code == 2
    assert "S1" in capsys.readouterr().err


def test_cli_live_and_record_conflict_exits_2(tmp_path: Path, monkeypatch, capsys) -> None:
    """`--record` сам объясняет живым вызовом, `--live` рядом с ним — ошибка конфига."""
    (tmp_path / "data" / "graph").mkdir(parents=True)
    (tmp_path / "data" / "graph" / "S9.ttl").write_text(
        GOLDEN.read_text(encoding="utf-8"), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)

    code = main(["--scenario", "S9", "--live", "--record"])

    assert code == 2
    assert "--record" in capsys.readouterr().err


class StubLiveClient:
    """«Живой» объяснитель: отдаёт один и тот же ответ, сеть не трогает."""

    def __init__(self, settings: Any = None, model: str = "stub") -> None:
        self.model = model

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        return LlmResponse(
            data={
                "summary": "Мера не подтверждена доказательством.",
                "claims": [{"text": "Документов, подтверждающих меру, нет.", "cites": []}],
            },
            model=self.model,
            tokens_in=10,
            tokens_out=5,
            usd=0.0,
            seconds=0.1,
        )


def s2_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Граф S2 и «живой» объяснитель в песочнице: ответы записываются в песочницу."""
    s2 = ROOT / "data" / "scenarios" / "S2"
    s2_fixtures = ROOT / "data" / "fixtures" / "llm" / "extract-v1" / "S2"
    settings = Settings(
        llm_backend="recorded",
        extractor_model="recorded",
        explainer_model="stub",
        fixtures_dir=s2_fixtures,
        prompt_version="v1",
        graph_dir=tmp_path / "data" / "graph",
        runs_dir=tmp_path / "eval" / "results",
    )
    summary = build_scenario(s2, settings, RecordedClient(s2_fixtures), run_date=date(2026, 12, 9))
    assert summary.graph_path.is_file()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(explain_module, "load_settings", lambda **_: settings)
    monkeypatch.setattr(explain_module, "LiteLLMClient", StubLiveClient)


def test_cli_record_saves_explanations_that_replay_offline(tmp_path: Path, monkeypatch) -> None:
    """Живое объяснение обязано оставлять то, чем оно воспроизводится без сети (T-36)."""
    s2_workspace(tmp_path, monkeypatch)

    live = main(["--scenario", "S2", "--record"])
    recorded = sorted((tmp_path / "data" / "fixtures" / "llm" / "explain-v1" / "S2").glob("*.json"))
    live_payload = json.loads(
        (tmp_path / "eval" / "results" / "S2-explain" / "explain.json").read_text(encoding="utf-8")
    )

    assert live == 0
    assert len(recorded) == len(live_payload["explanations"]) > 0
    for item in recorded:
        body = json.loads(item.read_text(encoding="utf-8"))
        assert body["prompt_version"] == PROMPT_VERSION, "запись обязана знать свой промпт"

    replay = main(["--scenario", "S2"])
    replay_payload = json.loads(
        (tmp_path / "eval" / "results" / "S2-explain" / "explain.json").read_text(encoding="utf-8")
    )

    assert replay == 0
    assert replay_payload["explanations"] == live_payload["explanations"]


def test_cli_offline_refuses_explanations_recorded_for_another_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Объяснение, записанное под другую подсказку, офлайн не принимается (F-35).

    id находок повторяются между корпусами, поэтому чужой ответ выглядит правдоподобно:
    отличает его только версия промпта рядом с `request_id`. Прогон обязан остановиться,
    а не объяснять находки текстом из другой подсказки.
    """
    s2_workspace(tmp_path, monkeypatch)
    assert main(["--scenario", "S2", "--record"]) == 0
    for item in (tmp_path / "data" / "fixtures" / "llm" / "explain-v1" / "S2").glob("*.json"):
        body = json.loads(item.read_text(encoding="utf-8"))
        body["prompt_version"] = "explain-v9"
        item.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(LLMResponseError, match="explain-v9"):
        main(["--scenario", "S2"])
