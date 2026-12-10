"""Контракт СП-1: приёмка ответа модели по онтологии (`docs/14`, ADR-0013)."""

from __future__ import annotations

from pathlib import Path

import jsonschema
import pytest

from agent.admission import (
    STATUS_VALUES,
    check_admission,
    hints_for,
    predicate_types,
)
from agent.extract import ExtractionError, extract_chunk, extraction_schema
from agent.llm.client import LlmResponse
from agent.models import Chunk, ExtractionResult

ROOT = Path(__file__).resolve().parents[1]

TEXT = (
    "Антивирусная защита портала `asset:portal-s2` запланирована на третий квартал 2025 года.\n\n"
    "Мера «Антивирус» относится к классу средств антивирусной защиты.\n"
)

QUOTE = "Антивирусная защита портала `asset:portal-s2` запланирована на третий квартал 2025 года."


def chunk() -> Chunk:
    return Chunk(id="doc:policy#c00", doc_id="doc:policy", text=TEXT, span=(0, len(TEXT)))


def ent(local_id: str, type_name: str, *, name: str | None = None, **attributes) -> dict:
    return {
        "local_id": local_id,
        "type": type_name,
        "name": name or local_id,
        "attributes": attributes,
        "source": {"doc": "doc:policy", "quote": QUOTE},
    }


def rel(from_: str, predicate: str, to: str) -> dict:
    return {
        "from": from_,
        "predicate": predicate,
        "to": to,
        "source": {"doc": "doc:policy", "quote": QUOTE},
    }


def result(*entities: dict, relations: list[dict] | None = None) -> ExtractionResult:
    return ExtractionResult.model_validate(
        {
            "document_id": "doc:policy",
            "chunk_id": "doc:policy#c00",
            "entities": list(entities),
            "relations": relations or [],
        }
    )


def impl(*, status: str | None = "planned", extra: list[dict] | None = None) -> ExtractionResult:
    """Внедрение меры с типом меры и активом — минимальный корректный ответ."""
    attributes = {} if status is None else {"status": status}
    entities = [
        ent("impl_av", "ControlImplementation", **attributes),
        ent("ctl_av", "Control", name="Антивирус", code="ctl:Antivirus"),
        ent("host_portal", "Host", name="Портал"),
        *(extra or []),
    ]
    relations = [
        rel("impl_av", "instanceOf", "ctl_av"),
        rel("impl_av", "protects", "host_portal"),
    ]
    return result(*entities, relations=relations)


def swap_predicate(
    extraction: ExtractionResult, *, from_: str, predicate: str, to_: str
) -> ExtractionResult:
    return extraction.model_copy(
        update={
            "relations": [
                item.model_copy(update={"predicate": predicate})
                if (item.from_, item.predicate, item.to) == (from_, "protects", to_)
                else item
                for item in extraction.relations
            ]
        }
    )


def with_relation(extraction: ExtractionResult, *extra: dict) -> ExtractionResult:
    payload = extraction.model_dump(by_alias=True)
    payload["relations"] = [*payload["relations"], *extra]
    return ExtractionResult.model_validate(payload)


class StubClient:
    """Подставной клиент: отдаёт заранее заданные ответы и считает вызовы."""

    def __init__(self, *responses: dict) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls.append(
            {"system": system, "user": user, "schema": schema, "request_id": request_id}
        )
        item = self._responses[min(len(self.calls) - 1, len(self._responses) - 1)]
        return LlmResponse(
            data=item, model="stub", tokens_in=10, tokens_out=5, usd=0.0, seconds=0.0
        )


def test_predicate_types_follow_ontology() -> None:
    types = predicate_types()

    assert types["protects"] == ("ControlImplementation", "Asset")
    assert types["instanceOf"] == ("ControlImplementation", "Control")
    assert types["applicableTo"] == ("Requirement", "owl:Class")


def test_hints_offer_protects_for_implementation_and_asset() -> None:
    assert hints_for("ControlImplementation", "Host") == ["protects"]
    assert hints_for("ControlImplementation", "Zone") == []


def test_wrong_predicate_is_soft_violation_with_hint() -> None:
    broken = swap_predicate(impl(), from_="impl_av", predicate="applicableTo", to_="host_portal")

    report = check_admission(broken)

    assert report.refused is False
    assert len(report.violations) == 1
    violation = report.violations[0]
    assert violation.level == 2
    assert "protects" in violation.message
    assert "applicableTo" in violation.message
    assert report.dropped_relations == ("impl_av:applicableTo:host_portal",)
    assert len(report.result.relations) == 1
    assert "admission_dropped:rel:impl_av:applicableTo:host_portal" in report.warnings


def test_correct_protects_passes() -> None:
    report = check_admission(impl())

    assert report.violations == []
    assert report.dropped_entities == ()
    assert len(report.result.relations) == 2


def test_requirement_applicable_to_zone_is_allowed() -> None:
    report = check_admission(
        result(
            ent("req_iaf", "Requirement", name="ИАФ.1"),
            ent("zone_dmz", "Zone", name="ДМЗ"),
            relations=[rel("req_iaf", "applicableTo", "zone_dmz")],
        )
    )

    assert report.violations == []


def test_domain_mismatch_is_soft_violation() -> None:
    report = check_admission(
        result(
            ent("host_portal", "Host", name="Портал"),
            ent("zone_dmz", "Zone", name="ДМЗ"),
            relations=[rel("host_portal", "applicableTo", "zone_dmz")],
        )
    )

    assert len(report.violations) == 1
    assert "требование" in report.violations[0].message


def test_service_runs_on_network_device_is_allowed() -> None:
    """Шлюз на межсетевом экране (S1): носитель сервиса — не только хост (ADR-0016)."""
    report = check_admission(
        result(
            ent("vpn_s1", "Service", name="Шлюз удалённого доступа"),
            ent("fw_s1", "NetworkDevice", name="Межсетевой экран"),
            relations=[rel("vpn_s1", "runsOn", "fw_s1")],
        )
    )

    assert report.violations == []
    assert report.dropped_relations == ()


def test_runs_on_control_is_dropped() -> None:
    report = check_admission(
        result(
            ent("vpn_s1", "Service", name="Шлюз удалённого доступа"),
            ent("ctl_av", "Control", name="Антивирус"),
            relations=[rel("vpn_s1", "runsOn", "ctl_av")],
        )
    )

    assert report.dropped_relations == ("vpn_s1:runsOn:ctl_av",)


def test_status_outside_vocabulary_is_hard_violation() -> None:
    report = check_admission(impl(status="объявлен включённым"))

    assert report.refused is True
    assert report.violations[0].level == 1
    assert "статус" in report.violations[0].message


def test_status_vocabulary_is_closed() -> None:
    assert STATUS_VALUES == ("planned", "implemented", "failed", "unconfirmed")


def test_implementation_without_instance_of_is_dropped() -> None:
    broken = impl()
    broken = broken.model_copy(
        update={"relations": [item for item in broken.relations if item.predicate != "instanceOf"]}
    )

    report = check_admission(broken)

    assert report.refused is False
    assert report.dropped_entities == ("impl_av",)
    assert [item.local_id for item in report.result.entities] == ["ctl_av", "host_portal"]
    assert report.result.relations == []


def test_two_instance_of_relations_drop_the_node() -> None:
    broken = with_relation(
        impl(extra=[ent("ctl_other", "Control", name="СЗИ")]),
        rel("impl_av", "instanceOf", "ctl_other"),
    )

    report = check_admission(broken)

    assert report.dropped_entities == ("impl_av",)
    assert len(report.violations) == 1


def test_unknown_control_code_is_warning_not_drop() -> None:
    broken = impl()
    broken = broken.model_copy(
        update={
            "entities": [
                item.model_copy(
                    update={"attributes": {**item.attributes, "code": "ctl:Antivirus2"}}
                )
                if item.local_id == "ctl_av"
                else item
                for item in broken.entities
            ]
        }
    )

    report = check_admission(broken, known_controls={"ctl:Antivirus", "ctl:MFA"})

    assert report.refused is False
    assert report.dropped_entities == ()
    assert any("ctl:Antivirus2" in item for item in report.warnings)


def test_canonical_endpoint_is_checked_by_prefix() -> None:
    """`asset:portal-s2` вместо local_id — штатная ссылка (ADR-0012), тип берём из префикса."""
    broken = impl()
    broken = broken.model_copy(
        update={
            "entities": [item for item in broken.entities if item.local_id != "host_portal"],
            "relations": [
                item.model_copy(update={"to": "asset:portal-s2"})
                if item.predicate == "protects"
                else item
                for item in broken.relations
            ],
        }
    )

    report = check_admission(broken)

    assert report.violations == []


def test_canonical_endpoint_still_catches_wrong_predicate() -> None:
    broken = impl()
    broken = broken.model_copy(
        update={
            "entities": [item for item in broken.entities if item.local_id != "host_portal"],
            "relations": [
                item.model_copy(update={"to": "asset:portal-s2", "predicate": "applicableTo"})
                if item.predicate == "protects"
                else item
                for item in broken.relations
            ],
        }
    )

    report = check_admission(broken)

    assert len(report.violations) == 1
    assert "protects" in report.violations[0].message


def test_clean_answer_has_zero_counters() -> None:
    report = check_admission(
        result(
            ent("db_pdn", "Database", name="БД"),
            ent("zone_dmz", "Zone", name="ДМЗ"),
            relations=[rel("db_pdn", "inZone", "zone_dmz")],
        )
    )

    assert report.dropped_relations == ()
    assert report.dropped_entities == ()
    assert report.warnings == ()


def test_schema_v2_requires_status_for_control_implementation() -> None:
    validator = jsonschema.Draft202012Validator(extraction_schema())
    without_status = impl(status=None).model_dump(mode="json", by_alias=True, exclude_none=True)
    wrong_status = impl(status="включён").model_dump(mode="json", by_alias=True, exclude_none=True)
    good = impl().model_dump(mode="json", by_alias=True, exclude_none=True)

    assert list(validator.iter_errors(without_status))
    assert list(validator.iter_errors(wrong_status))
    assert list(validator.iter_errors(good)) == []


def test_schema_v2_allows_status_text() -> None:
    payload = impl(status="unconfirmed").model_dump(mode="json", by_alias=True, exclude_none=True)
    payload["entities"][0]["attributes"]["status_text"] = "объявлен включённым"

    assert list(jsonschema.Draft202012Validator(extraction_schema()).iter_errors(payload)) == []


def test_extract_drops_soft_violation_after_retry() -> None:
    broken = swap_predicate(
        impl(), from_="impl_av", predicate="applicableTo", to_="host_portal"
    ).model_dump(mode="json", by_alias=True, exclude_none=True)
    client = StubClient(broken, broken)

    extracted = extract_chunk(chunk(), client, schema=extraction_schema())

    assert len(client.calls) == 2
    assert "protects" in client.calls[1]["user"]
    assert [item.predicate for item in extracted.relations] == ["instanceOf"]
    assert any(item.startswith("admission_dropped:") for item in extracted.warnings)
    assert "admission_retried" in extracted.warnings


def test_extract_accepts_fixed_answer_without_drop() -> None:
    good = impl().model_dump(mode="json", by_alias=True, exclude_none=True)
    broken = swap_predicate(
        impl(), from_="impl_av", predicate="applicableTo", to_="host_portal"
    ).model_dump(mode="json", by_alias=True, exclude_none=True)
    client = StubClient(broken, good)

    extracted = extract_chunk(chunk(), client, schema=extraction_schema())

    assert len(extracted.relations) == 2
    assert not any(item.startswith("admission_dropped:") for item in extracted.warnings)


def test_extract_retries_hard_violation_then_raises() -> None:
    bad = impl(status="включён").model_dump(mode="json", by_alias=True, exclude_none=True)
    client = StubClient(bad, bad)

    with pytest.raises(ExtractionError) as info:
        extract_chunk(chunk(), client, schema=extraction_schema())

    assert len(client.calls) == 2
    assert info.value.chunk_id == "doc:policy#c00"
