"""Контракт U-06: чанк → валидированный ExtractionResult с проверенными цитатами."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from agent.extract import (
    PROMPT_VERSION,
    ExtractionError,
    build_prompt,
    check_quotes,
    extract_chunk,
    extraction_schema,
    validate_response,
)
from agent.ingest import ingest_scenario
from agent.llm.client import LlmResponse, LLMUnavailable
from agent.models import Chunk, ExtractionResult

ROOT = Path(__file__).resolve().parents[1]
S9 = ROOT / "data" / "scenarios" / "S9"
FIXTURE = ROOT / "data" / "fixtures" / "llm" / "extract-v1" / "S9" / "doc_registry_c00.json"

TEXT = (
    "База данных `db-pdn-s2` размещена в демилитаризованной зоне `zone:dmz`.\n\n"
    "СУБД хранит персональные данные получателей: ФИО, СНИЛС, номер счёта.\n"
)
ZONE_QUOTE = "База данных `db-pdn-s2` размещена в демилитаризованной зоне `zone:dmz`."
PDN_QUOTE = "СУБД хранит персональные данные получателей: ФИО, СНИЛС, номер счёта."


def chunk(text: str = TEXT) -> Chunk:
    return Chunk(id="doc:registry#c00", doc_id="doc:registry", text=text, span=(0, len(text)))


def entity(local_id: str, *, quote: str = ZONE_QUOTE, **overrides) -> dict:
    payload = {
        "local_id": local_id,
        "type": "Database",
        "name": "База данных db-pdn-s2",
        "source": {"doc": "doc:registry", "quote": quote},
    }
    payload.update(overrides)
    return payload


def relation(from_: str, predicate: str, to: str, *, quote: str = ZONE_QUOTE) -> dict:
    return {
        "from": from_,
        "predicate": predicate,
        "to": to,
        "source": {"doc": "doc:registry", "quote": quote},
    }


def payload(**overrides) -> dict:
    base = {
        "document_id": "doc:registry",
        "chunk_id": "doc:registry#c00",
        "entities": [
            entity("db_pdn_s2"),
            entity("zone_dmz", type="Zone", name="Демилитаризованная зона"),
            entity("cat_pdn", type="DataCategory", name="Персональные данные", quote=PDN_QUOTE),
        ],
        "relations": [
            relation("db_pdn_s2", "inZone", "zone_dmz"),
            relation("db_pdn_s2", "processes", "cat_pdn", quote=PDN_QUOTE),
        ],
        "warnings": [],
    }
    base.update(overrides)
    return base


class StubClient:
    """Подставной клиент: отдаёт заранее заданные ответы и считает вызовы."""

    def __init__(self, *responses: dict | Exception) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls.append(
            {"system": system, "user": user, "schema": schema, "request_id": request_id}
        )
        item = self._responses[min(len(self.calls) - 1, len(self._responses) - 1)]
        if isinstance(item, Exception):
            raise item
        return LlmResponse(
            data=copy.deepcopy(item),
            model="stub",
            tokens_in=10,
            tokens_out=5,
            usd=0.0,
            seconds=0.0,
        )


def test_prompt_version_is_fixed() -> None:
    assert PROMPT_VERSION == "extract-v2"


def test_build_prompt_contains_chunk_and_schema() -> None:
    system, user = build_prompt(chunk())

    assert "JSON" in system
    assert "doc:registry#c00" in user
    assert TEXT.strip() in user
    assert "inZone" in user
    assert '"maxItems": 60' in user


def test_build_prompt_mentions_quote_requirement() -> None:
    _, user = build_prompt(chunk())

    assert "подстрока" in user.lower()


def test_extract_returns_validated_result() -> None:
    client = StubClient(payload())

    result = extract_chunk(chunk(), client, schema=extraction_schema())

    assert isinstance(result, ExtractionResult)
    assert result.document_id == "doc:registry"
    assert result.chunk_id == "doc:registry#c00"
    assert [e.local_id for e in result.entities] == ["db_pdn_s2", "zone_dmz", "cat_pdn"]
    assert len(result.relations) == 2


def test_extract_passes_chunk_id_as_request_id() -> None:
    client = StubClient(payload())

    extract_chunk(chunk(), client, schema=extraction_schema())

    assert client.calls[0]["request_id"] == "doc:registry#c00"
    assert client.calls[0]["schema"] == extraction_schema()


def test_bad_payload_retried_once_then_raises() -> None:
    broken = payload()
    del broken["entities"][0]["source"]
    client = StubClient(broken, broken)

    with pytest.raises(ExtractionError) as info:
        extract_chunk(chunk(), client, schema=extraction_schema())

    assert len(client.calls) == 2
    assert info.value.chunk_id == "doc:registry#c00"
    assert info.value.errors


def test_retry_prompt_reports_previous_errors() -> None:
    broken = payload()
    del broken["entities"][0]["source"]
    client = StubClient(broken, payload())

    result = extract_chunk(chunk(), client, schema=extraction_schema())

    assert len(result.entities) == 3
    assert "source" in client.calls[1]["user"]
    assert client.calls[1]["user"] != client.calls[0]["user"]


def test_valid_answer_after_failure_is_accepted() -> None:
    broken = payload(entities=[entity("db_pdn_s2", name="")])
    client = StubClient(broken, payload())

    result = extract_chunk(chunk(), client, schema=extraction_schema())

    assert len(result.entities) == 3


def test_unavailable_model_is_not_retried() -> None:
    client = StubClient(LLMUnavailable("нет сети"))

    with pytest.raises(LLMUnavailable):
        extract_chunk(chunk(), client, schema=extraction_schema())

    assert len(client.calls) == 1


def test_bad_json_response_is_retried_once_then_raises() -> None:
    """LLMResponseError (битый/обрезанный JSON) даёт ровно 1 retry, затем ExtractionError."""
    from agent.llm.client import LLMResponseError

    bad_json = LLMResponseError('{"incomplete": true', "не JSON: Expecting ',' delimiter")
    client = StubClient(bad_json, bad_json)

    with pytest.raises(ExtractionError) as info:
        extract_chunk(chunk(), client, schema=extraction_schema())

    assert len(client.calls) == 2
    assert info.value.errors


def test_bad_json_response_succeeds_on_retry() -> None:
    """LLMResponseError на первой попытке, корректный ответ на второй — успех."""
    from agent.llm.client import LLMResponseError

    bad_json = LLMResponseError('{"incomplete": true', "не JSON: Expecting ',' delimiter")
    client = StubClient(bad_json, payload())

    result = extract_chunk(chunk(), client, schema=extraction_schema())

    assert len(client.calls) == 2
    assert len(result.entities) == 3


def test_quote_not_in_chunk_becomes_ambiguous() -> None:
    bad = payload(entities=[entity("db_pdn_s2", quote="база данных находится в облаке AWS")])
    client = StubClient(bad)

    result = extract_chunk(chunk(), client, schema=extraction_schema())

    assert result.entities[0].confidence == "AMBIGUOUS"
    assert any("quote_not_found:db_pdn_s2" in w for w in result.warnings)


def test_relation_quote_checked_too() -> None:
    bad = payload(
        relations=[relation("db_pdn_s2", "inZone", "zone_dmz", quote="зона внешнего периметра")]
    )
    client = StubClient(bad)

    result = extract_chunk(chunk(), client, schema=extraction_schema())

    assert result.relations[0].confidence == "AMBIGUOUS"
    assert any("quote_not_found" in w and "inZone" in w for w in result.warnings)


def test_whitespace_difference_is_forgiven() -> None:
    spaced = payload(entities=[entity("db_pdn_s2", quote="База   данных `db-pdn-s2`")])
    client = StubClient(spaced)

    result = extract_chunk(chunk(), client, schema=extraction_schema())

    assert result.entities[0].confidence == "EXTRACTED"
    assert result.warnings == []


def test_chevron_quotes_are_forgiven() -> None:
    text = "Актив «db-pdn-s2» расположен в зоне dmz.\n"
    quoted = payload(
        entities=[entity("db_pdn_s2", quote='Актив "db-pdn-s2" расположен в зоне dmz.')],
        relations=[],
    )
    result = check_quotes(ExtractionResult.model_validate(quoted), chunk(text))

    assert result.entities[0].confidence == "EXTRACTED"
    assert result.warnings == []


def test_case_difference_is_not_forgiven() -> None:
    shouted = payload(entities=[entity("db_pdn_s2", quote=ZONE_QUOTE.upper())])
    client = StubClient(shouted)

    result = extract_chunk(chunk(), client, schema=extraction_schema())

    assert result.entities[0].confidence == "AMBIGUOUS"


def test_document_id_is_forced_from_chunk() -> None:
    wrong = payload(document_id="doc:someone-else", chunk_id="doc:other#c07")
    client = StubClient(wrong)

    result = extract_chunk(chunk(), client, schema=extraction_schema())

    assert result.document_id == "doc:registry"
    assert result.chunk_id == "doc:registry#c00"
    assert any(w.startswith("id_mismatch") for w in result.warnings)


def test_empty_extraction_is_reported() -> None:
    client = StubClient(payload(entities=[], relations=[]))

    result = extract_chunk(chunk(), client, schema=extraction_schema())

    assert result.entities == []
    assert "empty_extraction" in result.warnings


def test_too_many_entities_rejected() -> None:
    many = [entity(f"e{i:02d}") for i in range(61)]
    client = StubClient(payload(entities=many, relations=[]), payload(entities=many, relations=[]))

    with pytest.raises(ExtractionError):
        extract_chunk(chunk(), client, schema=extraction_schema())


def test_unknown_predicate_rejected() -> None:
    client = StubClient(
        payload(relations=[relation("db_pdn_s2", "hacks", "zone_dmz")]),
        payload(relations=[relation("db_pdn_s2", "hacks", "zone_dmz")]),
    )

    with pytest.raises(ExtractionError):
        extract_chunk(chunk(), client, schema=extraction_schema())


def test_validate_response_rejects_non_object() -> None:
    with pytest.raises(ExtractionError):
        validate_response([1, 2, 3], chunk())


def test_fixture_is_valid_for_both_validators() -> None:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))["data"]

    jsonschema.validate(instance=data, schema=extraction_schema())
    restored = ExtractionResult.model_validate(data)

    assert len(restored.entities) == 3
    assert len(restored.relations) == 2
    assert restored.warnings


def test_fixture_and_schema_agree_on_rejection() -> None:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))["data"]
    broken = copy.deepcopy(data)
    del broken["entities"][0]["source"]

    with pytest.raises(ValidationError):
        ExtractionResult.model_validate(broken)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=broken, schema=extraction_schema())


def test_fixture_quotes_exist_in_real_s9_chunk() -> None:
    if not S9.is_dir():
        pytest.skip("фикстура S9 отсутствует")
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))["data"]
    real = next(c for c in ingest_scenario(S9).chunks if c.id == data["chunk_id"])

    result = ExtractionResult.model_validate(data)

    assert result.document_id == real.doc_id
    for item in [*result.entities, *result.relations]:
        assert item.source.quote in real.text


def test_extract_on_real_s9_chunk_with_recorded_client() -> None:
    from agent.llm.client import RecordedClient

    if not S9.is_dir():
        pytest.skip("фикстура S9 отсутствует")
    real = next(c for c in ingest_scenario(S9).chunks if c.id == "doc:registry#c00")

    result = extract_chunk(real, RecordedClient(FIXTURE.parent), schema=extraction_schema())

    assert result.chunk_id == "doc:registry#c00"
    assert len(result.entities) == 3


LIVE_S1 = ROOT / "data" / "scenarios" / "S1"
LIVE_V2 = ROOT / "data" / "fixtures" / "llm" / "extract-v2" / "S1"
LIVE_ANSWERS = sorted(path.name for path in LIVE_V2.glob("*.json"))


@pytest.mark.parametrize("answer", LIVE_ANSWERS)
def test_live_answer_of_the_current_prompt_still_passes_the_contract(answer: str) -> None:
    """Живые ответы `extract-v2` прогоняются через валидатор: их не читал ни один тест (F-35).

    Это единственный в круге срез, где проверяется ответ настоящей модели, а не
    заготовленный: схема, цитаты и то, что запись относится к тому же чанку. Пока
    тесты читали только `extract-v1`, круг ничего не говорил о промпте, которым
    сейчас реально пользуются.
    """
    from agent.llm.client import RecordedClient

    fixture = LIVE_V2 / answer
    recorded = json.loads(fixture.read_text(encoding="utf-8"))
    assert recorded["prompt_version"] == PROMPT_VERSION
    chunks = {item.id: item for item in ingest_scenario(LIVE_S1).chunks}
    chunk = chunks.get(recorded["request_id"])
    assert chunk is not None, f"{answer}: чанк {recorded['request_id']} не найден в S1"

    result = extract_chunk(
        chunk,
        RecordedClient(LIVE_V2, prompt_version=PROMPT_VERSION),
        schema=extraction_schema(),
        prompt_version=PROMPT_VERSION,
    )

    assert result.chunk_id == chunk.id
    assert result.document_id == chunk.doc_id
    lost = [word for word in result.warnings if word.startswith("quote_not_found")]
    assert lost == [], f"{answer}: цитаты не находятся в чанке: {lost}"


def test_every_live_answer_of_s1_is_covered() -> None:
    """Ни один записанный ответ v2 не должен остаться без проверки."""
    chunks = {item.id for item in ingest_scenario(LIVE_S1).chunks}
    recorded = {
        json.loads((LIVE_V2 / name).read_text(encoding="utf-8"))["request_id"]
        for name in LIVE_ANSWERS
    }

    assert len(LIVE_ANSWERS) == 12
    assert recorded == chunks, "записанные ответы и чанки S1 разошлись"


def test_relations_limit_rejected() -> None:
    many = [relation("db_pdn_s2", "inZone", "zone_dmz") for _ in range(121)]
    client = StubClient(payload(relations=many), payload(relations=many))

    with pytest.raises(ExtractionError):
        extract_chunk(chunk(), client, schema=extraction_schema())


def test_empty_chunk_is_not_a_warning() -> None:
    blank = Chunk(id="doc:registry#c09", doc_id="doc:registry", text="   \n", span=(0, 4))
    client = StubClient(payload(entities=[], relations=[]))

    result = extract_chunk(blank, client, schema=extraction_schema())

    assert "empty_extraction" not in result.warnings


_PROMPT_HASH_SNIPPET = """
import hashlib, pathlib, sys
from agent.extract import build_prompt
from agent.ingest import ingest_scenario
chunk = next(iter(ingest_scenario(pathlib.Path("data/scenarios/S9")).chunks))
system, user = build_prompt(chunk, prompt_version="extract-v2")
print(hashlib.sha256((system + "\\n" + user).encode()).hexdigest())
"""


def test_prompt_is_the_same_bytes_in_every_process() -> None:
    """Промпт не зависит от PYTHONHASHSEED: иначе кэш и повтор прогона не совпадают.

    Словарь онтологии в `extract-v2` собирается обходом коллекций; пока это были
    множества, порядок строк менялся между процессами, ключ кэша — тоже.
    """
    digests = set()
    for seed in ("0", "1", "7"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        proc = subprocess.run(
            [sys.executable, "-c", _PROMPT_HASH_SNIPPET],
            check=True,
            capture_output=True,
            text=True,
            cwd=ROOT,
            env=env,
        )
        digests.add(proc.stdout.strip())

    assert len(digests) == 1
