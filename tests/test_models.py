"""Контракты U-01: модели отвергают то, что отвергает схема."""

from datetime import date

import pytest
from pydantic import ValidationError

from agent.models import (
    ChecklistRow,
    Chunk,
    Claim,
    Coverage,
    Document,
    Entity,
    Explanation,
    ExtractedRelation,
    ExtractionResult,
    Finding,
    Manifest,
    RunResult,
    ScenarioResult,
    SourceRef,
    Statement,
)


def source_payload() -> dict:
    return {
        "doc": "doc:registry",
        "page": None,
        "span": [0, 42],
        "quote": "База данных портала PostgreSQL 15",
    }


def extraction_payload() -> dict:
    return {
        "document_id": "doc:registry",
        "chunk_id": "doc:registry#c00",
        "entities": [
            {
                "local_id": "db01",
                "type": "Database",
                "name": "PostgreSQL портала",
                "attributes": {"dbms": "PostgreSQL 15", "internet_facing": False},
                "confidence": "EXTRACTED",
                "source": source_payload(),
            }
        ],
        "relations": [
            {
                "from": "db01",
                "predicate": "inZone",
                "to": "dmz",
                "confidence": "EXTRACTED",
                "source": source_payload(),
            }
        ],
        "warnings": [],
    }


def manifest_payload() -> dict:
    return {
        "id": "S9",
        "title": "Техническая фикстура",
        "system": {"id": "sys-fixture", "name": "Фикстура"},
        "assets": [
            {
                "id": "asset:db-pdn-s2",
                "type": "Database",
                "name": "БД портала",
                "zone": "zone:dmz",
                "data_categories": ["cat:PDn"],
            }
        ],
        "documents": [{"path": "docs/registry.md", "kind": "registry", "date": "2025-02-01"}],
    }


def test_extraction_round_trip() -> None:
    payload = extraction_payload()
    result = ExtractionResult.model_validate(payload)

    assert result.model_dump(mode="json", by_alias=True) == payload


def test_extra_field_is_forbidden() -> None:
    with pytest.raises(ValidationError):
        Document(
            id="doc:registry",
            path="docs/registry.md",
            kind="registry",
            date=None,
            text="текст",
            meta={},
            unexpected="поле",
        )


def test_cyrillic_id_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Entity(id="asset:бд-01", type="Database", name="БД")


def test_span_must_be_non_empty() -> None:
    with pytest.raises(ValidationError):
        Chunk(
            id="doc:registry#c00",
            doc_id="doc:registry",
            text="текст",
            span=(10, 10),
        )


def test_chunk_id_must_belong_to_document() -> None:
    with pytest.raises(ValidationError):
        Chunk(
            id="doc:policy#c00",
            doc_id="doc:registry",
            text="текст",
            span=(0, 5),
        )


def test_relation_accepts_from_alias() -> None:
    relation = ExtractedRelation.model_validate(
        {
            "from": "db01",
            "predicate": "inZone",
            "to": "dmz",
            "source": source_payload(),
        }
    )

    assert relation.from_ == "db01"
    assert relation.model_dump(by_alias=True)["from"] == "db01"


def test_extraction_entity_limit() -> None:
    payload = extraction_payload()
    entity = payload["entities"][0]
    payload["entities"] = [{**entity, "local_id": f"e{i}"} for i in range(61)]

    with pytest.raises(ValidationError):
        ExtractionResult.model_validate(payload)


def test_finding_requires_justification() -> None:
    with pytest.raises(ValidationError):
        Finding(
            id="fnd:FSTEC17-IAF.1-db-pdn-01",
            rule_id="FSTEC17-IAF.1",
            subject="asset:db-pdn-01",
            type="missing_control",
            severity="high",
            justified_by=[],
        )


def test_statement_id_shape() -> None:
    with pytest.raises(ValidationError):
        Statement(
            id="stmt:xyz",
            subject="asset:db-pdn-01",
            predicate="inZone",
            object="zone:dmz",
            recorded_at=date(2025, 2, 1),
            asserted_by="doc:registry",
            confidence="EXTRACTED",
            quote="размещена в сегменте ДМЗ",
        )

    ok = Statement(
        id="stmt:8f3a2c1d0b9e4f70",
        subject="asset:db-pdn-01",
        predicate="inZone",
        object="zone:dmz",
        recorded_at=date(2025, 2, 1),
        asserted_by="doc:registry",
        confidence="EXTRACTED",
        quote="размещена в сегменте ДМЗ",
    )
    assert ok.id == "stmt:8f3a2c1d0b9e4f70"


def test_manifest_minimal_is_valid() -> None:
    manifest = Manifest.model_validate(manifest_payload())

    assert manifest.id == "S9"
    assert manifest.assets[0].id == "asset:db-pdn-s2"


def test_manifest_id_must_match_schema() -> None:
    payload = manifest_payload()
    payload["id"] = "S1-mini"

    with pytest.raises(ValidationError):
        Manifest.model_validate(payload)


def test_claim_may_have_no_cites_for_postcheck() -> None:
    # Пустой cites допустим на уровне модели: такое утверждение отбрасывает
    # postcheck в agent/explain.py, а не валидатор.
    assert Claim(text="Мера не внедрена", cites=[]).cites == []

    explanation = Explanation(
        finding_id="fnd:FSTEC17-IAF.1-db-pdn-01",
        summary="Находка обоснована",
        claims=[Claim(text="Мера не внедрена", cites=["asset:db-pdn-01"])],
    )
    assert explanation.status == "ok"


def test_checklist_row_status_enum() -> None:
    with pytest.raises(ValidationError):
        ChecklistRow(
            rule_id="FSTEC17-IAF.1",
            asset_id="asset:db-pdn-01",
            status="done",
            severity_weight=3,
            score=0.0,
        )


def test_run_result_requires_metadata() -> None:
    payload = {
        "run_id": "20261209T1200__qwen3__graph__t0",
        "architecture": "graph",
        "model": "qwen3",
        "prompt_version": "extract-v1",
        "temperature": 0.0,
        "corpus_hash": "a" * 64,
        "rules_version": "1",
        "ontology_version": "0.1.0",
    }

    with pytest.raises(ValidationError):
        RunResult.model_validate(payload)

    payload["model_version"] = "2025-11"
    assert RunResult.model_validate(payload).model == "qwen3"


def test_run_result_records_repeat() -> None:
    payload = {
        "run_id": "20261209T1200__qwen3__graph__t0",
        "architecture": "graph",
        "model": "qwen3",
        "model_version": "2025-11",
        "prompt_version": "extract-v1",
        "temperature": 0.0,
        "corpus_hash": "a" * 64,
        "rules_version": "1",
        "ontology_version": "0.1.0",
    }

    assert RunResult.model_validate(payload).repeat == 0

    payload["repeat"] = 2
    assert RunResult.model_validate(payload).repeat == 2

    payload["repeat"] = -1
    with pytest.raises(ValidationError):
        RunResult.model_validate(payload)


def test_scenario_result_keeps_undefined_metrics_apart_from_zero() -> None:
    # Ноль означал бы измеренное отсутствие; «не определено» — отдельный список,
    # иначе оно попадёт в CSV как число и в сравнение моделей как результат.
    result = ScenarioResult(
        coverage=Coverage(coverage=1.0, data_coverage=1.0),
        metrics={"finding_recall": 1.0},
        metrics_undefined=["entity_f1"],
    )

    assert result.metrics == {"finding_recall": 1.0}
    assert result.metrics_undefined == ["entity_f1"]


def test_source_ref_requires_quote() -> None:
    with pytest.raises(ValidationError):
        SourceRef(doc="doc:registry", quote="")
