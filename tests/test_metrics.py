"""Контракт метрик T-23: чистые функции, «не определено» — это не ноль."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from agent.build import build_scenario
from agent.llm.client import RecordedClient
from agent.models import (
    Claim,
    Explanation,
    ExtractedEntity,
    ExtractionResult,
    Finding,
    SourceRef,
)
from agent.settings import Settings
from agent.store import open_store
from eval import metrics as m
from eval.dataset import ExpectedFinding, match

ROOT = Path(__file__).resolve().parents[1]
S1 = ROOT / "data" / "scenarios" / "S1"
FIXTURES = ROOT / "data" / "fixtures" / "llm" / "extract-v1" / "S1"
GOLD = ROOT / "data" / "gold" / "S1.ttl"
RUN_DATE = "2026-12-09"
STMT = "stmt:8f3a2c1d0b9e4f70"


def store_of(*triples: tuple[str, str, str]):
    store = open_store(backend="memory")
    store.add(triples)
    return store


def finding(
    rule: str = "FSTEC17-IAF.1",
    asset: str = "asset:db-1",
    *,
    severity: str = "high",
    status: str | None = None,
) -> Finding:
    return Finding(
        id=f"fnd:{rule}-{asset.split(':')[1]}",
        rule_id=rule,
        subject=asset,
        type="missing_control",
        severity=severity,
        status=status,
        justified_by=[asset],
    )


# --- PRF ------------------------------------------------------------------


def test_scores_are_exact_fractions() -> None:
    scores = m.scores(tp=3, produced=4, expected=6)

    assert scores.precision == 0.75
    assert scores.recall == 0.5
    assert scores.f1 == 0.6


def test_scores_are_undefined_when_there_is_nothing_to_divide() -> None:
    empty = m.scores(tp=0, produced=0, expected=0)

    assert empty.precision is None
    assert empty.recall is None
    assert empty.f1 is None


def test_silent_run_has_zero_recall_and_undefined_precision() -> None:
    silent = m.scores(tp=0, produced=0, expected=4)

    assert silent.precision is None
    assert silent.recall == 0.0
    assert silent.f1 == 0.0


def test_negative_counts_are_rejected() -> None:
    with pytest.raises(ValueError, match="отрицательн"):
        m.scores(tp=-1, produced=1, expected=1)


def test_true_positives_above_produced_are_rejected() -> None:
    with pytest.raises(ValueError, match="tp"):
        m.scores(tp=3, produced=2, expected=5)


# --- множества графа ------------------------------------------------------


def test_entity_set_keeps_types_and_drops_provenance() -> None:
    store = store_of(
        ("asset:db-1", "rdf:type", "sec:Database"),
        ("asset:db-1", "sec:name", '"БД портала"'),
        ("zone:dmz", "rdf:type", "sec:Zone"),
        (STMT, "rdf:type", "sec:Statement"),
        ("doc:policy", "rdf:type", "sec:Document"),
    )

    assert m.entity_set(store) == {
        ("sec:Database", "asset:db-1"),
        ("sec:Zone", "zone:dmz"),
    }


def test_relation_set_keeps_only_the_six_gold_predicates() -> None:
    store = store_of(
        ("asset:db-1", "sec:inZone", "zone:dmz"),
        ("asset:db-1", "sec:processes", "cat:PDn"),
        ("ci:mfa-1", "sec:protects", "asset:db-1"),
        ("asset:db-1", "sec:status", "planned"),
        (STMT, "rdf:subject", "asset:db-1"),
        (STMT, "sec:assertedBy", "doc:policy"),
    )

    assert m.relation_set(store) == {
        ("asset:db-1", "inZone", "zone:dmz"),
        ("asset:db-1", "processes", "cat:PDn"),
        ("ci:mfa-1", "protects", "asset:db-1"),
    }


def test_extraction_scores_are_undefined_without_gold() -> None:
    built = store_of(("asset:db-1", "rdf:type", "sec:Database"))
    empty_gold = store_of()

    scores = m.extraction_scores(empty_gold, built)

    assert scores["entity_f1"] is None
    assert scores["entity_precision"] is None
    assert scores["relation_f1"] is None


def test_extraction_scores_on_frozen_gold_s1(tmp_path: Path) -> None:
    """Главный контракт T-23: собранный S1 совпадает с gold-v1 по сущностям и связям."""
    settings = Settings(
        llm_backend="recorded",
        extractor_model="recorded",
        explainer_model="recorded",
        fixtures_dir=ROOT / "data" / "fixtures" / "llm",
        prompt_version="v1",
        graph_dir=tmp_path / "graph",
        runs_dir=tmp_path / "runs",
    )
    summary = build_scenario(S1, settings, RecordedClient(FIXTURES), run_date=RUN_DATE)
    built = open_store(backend="memory")
    built.load(summary.graph_path.read_text(encoding="utf-8"))
    gold = open_store(backend="memory")
    gold.load(GOLD.read_text(encoding="utf-8"))

    scores = m.extraction_scores(gold, built)

    assert len(m.entity_set(gold)) == 45
    assert len(m.relation_set(gold)) == 54
    assert scores["entity_f1"] == 1.0
    assert scores["relation_f1"] == 1.0


# --- извлечение -----------------------------------------------------------


def extraction(warnings: list[str], *, entities: int = 1, relations: int = 0) -> ExtractionResult:
    return ExtractionResult(
        document_id="doc:registry",
        chunk_id="doc:registry#c01",
        entities=[
            ExtractedEntity(
                local_id=f"db-{index}",
                type="Database",
                name="БД портала",
                source=SourceRef(doc="doc:registry", quote="БД портала"),
            )
            for index in range(entities)
        ],
        relations=[],
        warnings=warnings,
    )


def test_source_accuracy_counts_facts_without_a_quote() -> None:
    good = extraction([])
    bad = extraction(["quote_not_found:db-0"])

    assert m.source_accuracy([good, bad]) == 0.5


def test_source_accuracy_is_undefined_without_facts() -> None:
    assert m.source_accuracy([]) is None
    assert m.source_accuracy([extraction([], entities=0)]) is None


def test_schema_validity_is_share_of_answers_without_a_retry() -> None:
    assert m.schema_validity(answers=4, retried=1) == 0.75


def test_schema_validity_is_undefined_without_answers() -> None:
    assert m.schema_validity(answers=0, retried=0) is None


@pytest.mark.parametrize("answers,retried", [(-1, 0), (2, 3)])
def test_schema_validity_rejects_impossible_counts(answers: int, retried: int) -> None:
    with pytest.raises(ValueError):
        m.schema_validity(answers=answers, retried=retried)


# --- оценка ---------------------------------------------------------------


def expected_items() -> list[ExpectedFinding]:
    return [
        ExpectedFinding(
            id="fnd:FSTEC17-IAF.1-db-1",
            rule="FSTEC17-IAF.1",
            asset="asset:db-1",
            severity="high",
            status="unconfirmed",
        ),
        ExpectedFinding(
            id="fnd:FSTEC17-IAF.2-app-1",
            rule="FSTEC17-IAF.2",
            asset="asset:app-1",
            severity="medium",
        ),
        ExpectedFinding(
            id="fnd:FSTEC17-ANZ.1-portal-1",
            rule="FSTEC17-ANZ.1",
            asset="asset:portal-1",
            forbidden=True,
        ),
    ]


def test_assessment_scores_separate_recall_precision_and_severity() -> None:
    produced = [
        finding(status="unconfirmed"),
        finding(rule="FSTEC17-IAF.2", asset="asset:app-1", severity="high"),
        finding(rule="FSTEC17-ANZ.1", asset="asset:portal-1"),
    ]
    report = match(produced, expected_items())

    scores = m.assessment_scores(report, expected_items())

    assert scores["finding_recall"] == 1.0
    assert scores["finding_precision"] == round(2 / 3, 4)
    assert scores["severity_acc"] == 0.5
    assert scores["unconfirmed_recall"] == 1.0


def test_unconfirmed_recall_is_undefined_when_no_case_asks_for_it() -> None:
    expected = [item for item in expected_items() if item.status is None]
    produced = [
        finding(rule="FSTEC17-IAF.2", asset="asset:app-1", severity="medium"),
        finding(rule="FSTEC17-ANZ.1", asset="asset:portal-1"),
    ]
    report = match(produced, expected)

    scores = m.assessment_scores(report, expected)

    assert scores["unconfirmed_recall"] is None
    assert scores["severity_acc"] == 1.0


def test_assessment_scores_are_undefined_without_assertions() -> None:
    scores = m.assessment_scores(match([], []), [])

    assert scores["finding_recall"] is None
    assert scores["finding_precision"] is None
    assert scores["severity_acc"] is None


# --- объяснения -----------------------------------------------------------


def explanation(claims: int, dropped: int) -> Explanation:
    return Explanation(
        finding_id="fnd:FSTEC17-IAF.1-db-1",
        claims=[
            Claim(text=f"утверждение {index}", cites=["asset:db-1"]) for index in range(claims)
        ],
        dropped=[f"выброшено {index}" for index in range(dropped)],
    )


def test_citation_metrics_count_claims_not_links() -> None:
    scores = m.citation_metrics([explanation(1, 0), explanation(1, 1)])

    assert scores["citation_cov"] == round(2 / 3, 4)
    assert scores["unsupported_rate"] == round(1 / 3, 4)


def test_citation_metrics_are_undefined_without_claims() -> None:
    scores = m.citation_metrics([explanation(0, 0)])

    assert scores["citation_cov"] is None
    assert scores["unsupported_rate"] is None


def test_failed_explanations_do_not_lower_citation_coverage() -> None:
    failed = Explanation(
        finding_id="fnd:FSTEC17-IAF.1-db-1", summary="модель недоступна", status="failed"
    )

    scores = m.citation_metrics([failed, explanation(2, 0)])

    assert scores["citation_cov"] == 1.0


# --- трассировка ----------------------------------------------------------


def test_trace_depth_is_shortest_path_from_asset_to_document() -> None:
    store = store_of(
        ("asset:db-1", "rdf:type", "sec:Database"),
        (STMT, "rdf:subject", "asset:db-1"),
        (STMT, "sec:assertedBy", "doc:policy"),
    )

    assert m.trace_depth(store, [finding()]) == 2.0


def test_trace_depth_skips_findings_without_a_path() -> None:
    store = store_of(
        ("asset:db-1", "rdf:type", "sec:Database"),
        (STMT, "rdf:subject", "asset:db-1"),
        (STMT, "sec:assertedBy", "doc:policy"),
    )
    other = finding(rule="FSTEC17-IAF.2", asset="asset:app-1")
    assert m.trace_depth(store, [other]) is None
    assert m.trace_depth(store, [finding(), other]) == 2.0


# --- инженерия ------------------------------------------------------------


def test_stability_is_jaccard_between_repeats() -> None:
    assert m.stability([{"a", "b"}, {"a", "b"}]) == 1.0
    assert m.stability([{"a"}, {"b"}]) == 0.0
    assert m.stability([{"a", "b"}, {"b", "c"}]) == round(1 / 3, 4)


def test_stability_is_undefined_when_there_was_nothing_to_compare() -> None:
    assert m.stability([]) is None
    assert m.stability([set()]) is None


def test_percentiles_interpolate_linearly() -> None:
    assert m.percentile([1, 2, 3, 4], 50) == 2.5
    assert m.percentile([1, 2, 3, 4], 95) == 3.85
    assert m.percentile([7], 50) == 7.0


def test_percentile_of_nothing_is_undefined() -> None:
    assert m.percentile([], 50) is None


@pytest.mark.parametrize("quantile", [-1, 101])
def test_percentile_rejects_quantiles_outside_the_range(quantile: float) -> None:
    with pytest.raises(ValueError):
        m.percentile([1.0], quantile)


def test_latency_is_reported_in_milliseconds() -> None:
    assert m.latency([0.1, 0.2, 0.3, 0.4]) == {
        "latency_p50_ms": 250.0,
        "latency_p95_ms": 385.0,
    }
    assert m.latency([]) == {"latency_p50_ms": None, "latency_p95_ms": None}


def test_nan_is_not_a_metric() -> None:
    """NaN просочился бы в CSV и в сравнение как «число»; его нет."""
    assert not math.isnan(m.percentile([1.0, 2.0], 50) or 0.0)
