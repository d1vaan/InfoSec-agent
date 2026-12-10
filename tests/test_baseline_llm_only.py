"""Контракт ветки A (`llm_only`): рубрика в промпте, ссылки против корпуса, отказ."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from agent.llm.client import LlmResponse, LLMUnavailable
from agent.models import Chunk
from agent.settings import Settings
from eval import metrics as m
from eval.baselines import llm_only as b
from eval.dataset import load_expected, match

ROOT = Path(__file__).resolve().parents[1]
S9 = ROOT / "data" / "scenarios" / "S9"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


class Stub:
    """Ответы по очереди; последний повторяется, чтобы не считать вызовы вручную."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.calls: list[str] = []

    def json(self, *, system: str, user: str, schema: dict[str, Any], request_id: str):
        self.calls.append(request_id)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return LlmResponse(
            data=answer, model="stub", tokens_in=120, tokens_out=40, usd=0.0, seconds=0.75
        )


def settings_for(tmp_path: Path) -> Settings:
    return Settings(
        llm_backend="recorded",
        extractor_model="deepseek-flash",
        explainer_model="deepseek-flash",
        runs_dir=tmp_path / "results",
        prompt_version="v1",
    )


def chunk(chunk_id: str, text: str = "текст") -> Chunk:
    return Chunk(id=chunk_id, doc_id=chunk_id.split("#")[0], text=text, span=(0, len(text)))


def answer(*findings: dict[str, Any]) -> dict[str, Any]:
    return {"findings": list(findings), "notes": []}


def finding(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "rule": "FSTEC17-IAF.1",
        "asset": "asset:db-pdn-s2",
        "severity": "high",
        "status": "failed",
        "text": "Второй фактор для удалённого доступа к базе ПДн не подтверждён.",
        "cites": ["doc:policy-2025#c00"],
    }
    payload.update(overrides)
    return payload


# --- промпт ---------------------------------------------------------------


def test_prompt_carries_every_rule_and_every_chunk() -> None:
    from rules.compile import load_rules

    rubric = load_rules(ROOT / "rules" / "fstec17-core.yaml").rules
    chunks = [
        chunk("doc:policy-2025#c00", "Первый фрагмент"),
        chunk("doc:x#c01", "Второй фрагмент"),
    ]

    system, user = b.build_prompt(rubric, chunks, scenario_id="S2", title="Портал")

    for rule in rubric:
        assert rule.id in user
    assert "doc:policy-2025#c00" in user and "Второй фрагмент" in user
    assert "LLM-экстрактор" not in system
    embedded = user.split("JSON-схема ответа:", 1)[1]
    embedded = embedded[embedded.index("{") : embedded.index("\n\nОдна находка")]
    assert json.loads(embedded)["$id"].endswith("llm-only.schema.json")


def test_prompt_keeps_meta_rules_so_both_branches_get_one_rubric() -> None:
    from rules.compile import load_rules

    rubric = load_rules(ROOT / "rules" / "fstec17-core.yaml").rules

    _, user = b.build_prompt(rubric, [chunk("doc:x#c00")], scenario_id="S2", title="Портал")

    assert "X-CONTRADICTION" in user
    assert "on_partial" not in user  # поле подписано по-русски, а не именем из YAML


def test_rule_block_names_both_severities() -> None:
    from rules.compile import load_rules

    rule = next(item for item in load_rules().rules if item.id == "FSTEC17-IAF.1")

    block = b.rule_block(rule)

    assert "severity=high" in block and "severity=medium" in block
    assert "ctl:MFA" in block


# --- валидация ответа -----------------------------------------------------


def test_valid_answer_becomes_findings_with_stable_ids() -> None:
    parsed = b.validate_response(
        answer(finding(), finding(rule="FSTEC17-RSB.2", asset="asset:bkp-s2"))
    )

    findings, kept, dropped = b.postcheck(parsed, {"doc:policy-2025#c00"})

    assert [item.id for item in findings] == [
        "fnd:FSTEC17-IAF.1-db-pdn-s2",
        "fnd:FSTEC17-RSB.2-bkp-s2",
    ]
    assert (kept, dropped) == (2, 0)


def test_wrong_severity_is_rejected_with_path() -> None:
    with pytest.raises(b._InvalidAnswer) as excinfo:
        b.validate_response(answer(finding(severity="very-high")))

    assert "severity" in str(excinfo.value)


def test_asset_must_be_an_asset() -> None:
    with pytest.raises(b._InvalidAnswer):
        b.validate_response(answer(finding(asset="doc:policy-2025")))


def test_answer_without_findings_is_valid() -> None:
    findings, kept, dropped = b.postcheck(b.validate_response({"findings": []}), set())

    assert (findings, kept, dropped) == ([], 0, 0)


# --- ссылки ---------------------------------------------------------------


def test_cite_outside_corpus_drops_the_claim_but_keeps_the_finding() -> None:
    parsed = b.validate_response(answer(finding(cites=["doc:ghost#c07"])))

    findings, kept, dropped = b.postcheck(parsed, {"doc:policy-2025#c00"})

    assert len(findings) == 1
    assert (kept, dropped) == (0, 1)
    assert m.claims_metrics(kept, dropped) == {"citation_cov": 0.0, "unsupported_rate": 1.0}


def test_finding_without_cites_counts_as_unsupported() -> None:
    parsed = b.validate_response(answer(finding(cites=[])))

    _, kept, dropped = b.postcheck(parsed, {"doc:policy-2025#c00"})

    assert (kept, dropped) == (0, 1)


def test_one_bad_cite_drops_the_whole_claim() -> None:
    parsed = b.validate_response(answer(finding(cites=["doc:policy-2025#c00", "doc:ghost#c07"])))

    _, kept, dropped = b.postcheck(parsed, {"doc:policy-2025#c00"})

    assert (kept, dropped) == (0, 1)


# --- прогон ---------------------------------------------------------------


def test_run_returns_findings_and_writes_run_meta(tmp_path: Path) -> None:
    stub = Stub(answer(finding()))

    run = b.run_llm_only(S9, settings_for(tmp_path), stub, now=NOW)

    assert run.scenario_id == "S9"
    assert len(run.findings) == 1
    assert run.run_id.startswith("20261210T120000Z__deepseek-flash__llm_only__t0")
    assert run_records(run)["architecture"] == "llm_only"
    assert run_records(run)["prompt_version"] == "llm-only-v1"
    assert stub.calls == ["llm-only:S9"]


def run_records(run: b.BaselineRun) -> dict[str, Any]:
    assert run.run_meta_path is not None
    return json.loads(run.run_meta_path.read_text(encoding="utf-8"))


def test_run_retries_once_after_schema_error(tmp_path: Path) -> None:
    stub = Stub(answer(finding(severity="nope")), answer(finding()))

    run = b.run_llm_only(S9, settings_for(tmp_path), stub, now=NOW)

    assert [item.id for item in run.findings] == ["fnd:FSTEC17-IAF.1-db-pdn-s2"]
    assert len(stub.calls) == 2


def test_run_gives_up_after_two_bad_answers(tmp_path: Path) -> None:
    stub = Stub(answer(finding(severity="nope")))

    with pytest.raises(b.BaselineError, match="не прошёл схему"):
        b.run_llm_only(S9, settings_for(tmp_path), stub, now=NOW)

    assert len(stub.calls) == 2


def test_missing_model_is_a_baseline_error_not_a_crash(tmp_path: Path) -> None:
    stub = Stub(LLMUnavailable("нет фикстуры llm-only_S9.json"))

    with pytest.raises(b.BaselineError, match="нет фикстуры"):
        b.run_llm_only(S9, settings_for(tmp_path), stub, now=NOW)


def test_unknown_scenario_is_a_baseline_error(tmp_path: Path) -> None:
    with pytest.raises(b.BaselineError):
        b.run_llm_only(tmp_path / "S404", settings_for(tmp_path), Stub(answer()), now=NOW)


def test_repeat_suffix_and_distinct_directories(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)

    first = b.run_llm_only(S9, settings, Stub(answer(finding())), now=NOW, repeat=1)
    second = b.run_llm_only(S9, settings, Stub(answer(finding())), now=NOW, repeat=2)

    assert first.run_id.endswith("__r1") and second.run_id.endswith("__r2")
    assert first.run_meta_path != second.run_meta_path
    assert first.run_meta_path.parent.is_dir() and second.run_meta_path.parent.is_dir()


def test_zero_repeat_is_refused(tmp_path: Path) -> None:
    with pytest.raises(Exception, match="repeat"):
        b.run_llm_only(S9, settings_for(tmp_path), Stub(answer()), now=NOW, repeat=0)


# --- сопоставление с датасетом -------------------------------------------


def test_findings_match_expected_by_rule_and_asset(tmp_path: Path) -> None:
    expected = load_expected("S2", scenarios_dir=ROOT / "data" / "scenarios")
    wanted = expected[0]

    stub = Stub(
        answer(finding(rule=wanted.rule, asset=wanted.asset, severity=wanted.severity or "high"))
    )
    run = b.run_llm_only(ROOT / "data" / "scenarios" / "S2", settings_for(tmp_path), stub, now=NOW)

    report = match(run.findings, expected)

    assert report.true_positives == 1
    assert report.missed and len(report.missed) == report.expected_positive - 1


def test_unknown_rule_stays_visible_as_false_positive(tmp_path: Path) -> None:
    expected = load_expected("S2", scenarios_dir=ROOT / "data" / "scenarios")

    stub = Stub(answer(finding(rule="ISO-A.99", asset="asset:legacy-s2")))
    run = b.run_llm_only(ROOT / "data" / "scenarios" / "S2", settings_for(tmp_path), stub, now=NOW)

    report = match(run.findings, expected)

    assert report.true_positives == 0
    assert report.unexpected == ["fnd:ISO-A.99-legacy-s2"]


# --- схема ответа ---------------------------------------------------------


def test_schema_is_the_single_source_for_links() -> None:
    schema = b.response_schema()

    finding_schema = schema["$defs"]["finding"]

    assert "cites" in finding_schema["properties"]
    assert "cites" not in finding_schema["required"], (
        "ссылка не обязана быть — иначе нечем мерить её отсутствие"
    )
    assert schema["$id"].endswith("llm-only.schema.json")


def test_schema_matches_pydantic_strictness() -> None:
    with pytest.raises(ValidationError):
        b.LlmOnlyFinding.model_validate({"rule_id": "FSTEC17-IAF.1", "subject": "asset:x"})


def test_duplicate_cites_collapse_without_changing_the_verdict() -> None:
    parsed = b.validate_response(
        answer(finding(cites=["doc:policy-2025#c00", "doc:policy-2025#c00"]))
    )

    findings, kept, dropped = b.postcheck(parsed, {"doc:policy-2025#c00"})

    assert findings[0].cites == ["doc:policy-2025#c00"]
    assert (kept, dropped) == (1, 0)


# --- словарь статусов -----------------------------------------------------


def test_schema_status_vocabulary_is_the_assessment_one() -> None:
    from agent.models import CheckStatus

    allowed = set(CheckStatus.__args__)  # type: ignore[attr-defined]
    schema = b.response_schema()["$defs"]["finding"]["properties"]["status"]["enum"]

    assert set(schema) == allowed, "схема и модель не должны расходиться по словарю"
    assert "implemented" not in schema, "implemented — статус меры в правилах, не находки"


def test_rule_text_speaks_the_answer_vocabulary() -> None:
    from rules.compile import load_rules

    rule = next(item for item in load_rules().rules if item.id == "FSTEC17-IAF.1")

    block = b.rule_block(rule)

    assert "implemented" not in block, "модель не должна видеть слово, которого нет в схеме"
    assert "compliant" in block


def test_system_prompt_lists_allowed_statuses() -> None:
    system, _ = b.build_prompt([], [], scenario_id="S2", title="Портал")

    for status in ("compliant", "unconfirmed", "planned", "failed", "missing", "unknown"):
        assert status in system
