"""Контракт U-03: клиент LLM без ретраев и без валидации схемы."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from agent.llm.client import (
    LiteLLMClient,
    LlmResponse,
    LLMResponseError,
    LLMUnavailable,
    RecordedClient,
    fixture_path,
)
from agent.settings import Settings

SCHEMA = {"type": "object", "properties": {"entities": {"type": "array"}}}

PAYLOAD = {
    "document_id": "doc:registry",
    "chunk_id": "doc:registry#c00",
    "entities": [],
    "relations": [],
    "warnings": [],
}


def settings(**overrides) -> Settings:
    values = {
        "extractor_model": "qwen3",
        "explainer_model": "qwen3",
        "llm_backend": "recorded",
    }
    values.update(overrides)
    return Settings(**values)


def write_fixture(root: Path, request_id: str, payload: dict) -> Path:
    path = fixture_path(root, request_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "request_id": request_id,
                "data": payload,
                "model": "qwen3",
                "tokens_in": 100,
                "tokens_out": 50,
                "usd": 0.0001,
                "seconds": 1.5,
            }
        ),
        encoding="utf-8",
    )
    return path


def test_recorded_client_returns_fixture(tmp_path: Path) -> None:
    write_fixture(tmp_path, "doc:registry#c00", PAYLOAD)
    client = RecordedClient(tmp_path)

    response = client.json(system="s", user="u", schema=SCHEMA, request_id="doc:registry#c00")

    assert response.data == PAYLOAD
    assert response.model == "qwen3"
    assert response.tokens_in == 100
    assert response.usd == pytest.approx(0.0001)


def test_recorded_client_missing_fixture_raises(tmp_path: Path) -> None:
    client = RecordedClient(tmp_path)

    with pytest.raises(LLMUnavailable) as info:
        client.json(system="s", user="u", schema=SCHEMA, request_id="missing")

    assert "missing" in str(info.value)


def test_recorded_client_broken_json_raises(tmp_path: Path) -> None:
    path = fixture_path(tmp_path, "broken")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(LLMResponseError):
        RecordedClient(tmp_path).json(system="s", user="u", schema=SCHEMA, request_id="broken")


def test_recorded_client_rejects_request_id_mismatch(tmp_path: Path) -> None:
    path = fixture_path(tmp_path, "chunk-a")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"request_id": "chunk-b", "data": PAYLOAD}),
        encoding="utf-8",
    )

    with pytest.raises(LLMResponseError):
        RecordedClient(tmp_path).json(system="s", user="u", schema=SCHEMA, request_id="chunk-a")


def test_fixture_path_is_filesystem_safe(tmp_path: Path) -> None:
    path = fixture_path(tmp_path, "doc:registry#c00")

    assert path.parent == tmp_path
    assert "/" not in path.name
    assert path.name.endswith(".json")


def test_litellm_client_maps_exception_to_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    def boom(**_: object) -> None:
        raise RuntimeError("connection refused")

    monkeypatch.setattr(litellm, "completion", boom)
    client = LiteLLMClient(settings(llm_backend="local"), model="qwen3")

    with pytest.raises(LLMUnavailable) as info:
        client.json(system="s", user="u", schema=SCHEMA, request_id="r1")

    assert "connection refused" in str(info.value)


def test_litellm_client_calls_once_without_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    calls: list[int] = []

    def boom(**_: object) -> None:
        calls.append(1)
        raise RuntimeError("timeout")

    monkeypatch.setattr(litellm, "completion", boom)

    with pytest.raises(LLMUnavailable):
        LiteLLMClient(settings(), model="qwen3").json(
            system="s", user="u", schema=SCHEMA, request_id="r1"
        )

    assert len(calls) == 1


class _FakeChoice:
    def __init__(self, content: str) -> None:
        self.message = type("M", (), {"content": content})()


class _FakeUsage:
    prompt_tokens = 120
    completion_tokens = 30


class _FakeResponse:
    def __init__(self, content: str) -> None:
        self.choices = [_FakeChoice(content)]
        self.usage = _FakeUsage()


def test_litellm_client_parses_json_content(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    monkeypatch.setattr(
        litellm,
        "completion",
        lambda **_: _FakeResponse(json.dumps(PAYLOAD)),
    )
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.002, raising=False)

    response = LiteLLMClient(settings(), model="qwen3").json(
        system="s", user="u", schema=SCHEMA, request_id="r1"
    )

    assert response.data == PAYLOAD
    assert response.tokens_in == 120
    assert response.tokens_out == 30
    assert response.usd == pytest.approx(0.002)


def test_litellm_client_strips_code_fence(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    fenced = "```json\n" + json.dumps(PAYLOAD) + "\n```"
    monkeypatch.setattr(litellm, "completion", lambda **_: _FakeResponse(fenced))

    response = LiteLLMClient(settings(), model="qwen3").json(
        system="s", user="u", schema=SCHEMA, request_id="r1"
    )

    assert response.data == PAYLOAD


def test_litellm_client_non_json_content_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    monkeypatch.setattr(litellm, "completion", lambda **_: _FakeResponse("я не JSON"))

    with pytest.raises(LLMResponseError):
        LiteLLMClient(settings(), model="qwen3").json(
            system="s", user="u", schema=SCHEMA, request_id="r1"
        )


def test_litellm_client_json_array_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    monkeypatch.setattr(litellm, "completion", lambda **_: _FakeResponse("[1, 2, 3]"))

    with pytest.raises(LLMResponseError):
        LiteLLMClient(settings(), model="qwen3").json(
            system="s", user="u", schema=SCHEMA, request_id="r1"
        )


class _FakeDelta:
    def __init__(self, content: str | None = None) -> None:
        self.content = content
        self.reasoning_content = "рассуждение, которое в ответ не входит"


class _FakeStreamChoice:
    def __init__(self, content: str | None = None, finish_reason: str | None = None) -> None:
        self.delta = _FakeDelta(content)
        self.finish_reason = finish_reason


class _FakeChunk:
    def __init__(self, choice: _FakeStreamChoice | None = None, usage: object = None) -> None:
        self.choices = [choice] if choice else []
        self.usage = usage


def _stream(*pieces: str, finish: str = "stop") -> Iterator[_FakeChunk]:
    """Поток как у провайдера: части ответа, затем чанк с причиной и счётчиками."""
    chunks = [_FakeChunk(_FakeStreamChoice(content=piece)) for piece in pieces]
    chunks.append(_FakeChunk(_FakeStreamChoice(finish_reason=finish)))
    chunks.append(_FakeChunk(usage=_FakeUsage()))
    return iter(chunks)


def test_litellm_client_reads_a_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    """Шлюз обрывает молчаливый безстримовый ответ — клиент читает поток (ADR-0017)."""
    import litellm

    seen: dict[str, object] = {}

    def stream(**kwargs: object) -> Iterator[_FakeChunk]:
        seen.update(kwargs)
        half = len(json.dumps(PAYLOAD)) // 2
        return _stream(json.dumps(PAYLOAD)[:half], json.dumps(PAYLOAD)[half:])

    monkeypatch.setattr(litellm, "completion", stream)
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.002, raising=False)

    response = LiteLLMClient(settings(reasoning_effort="low"), model="qwen3").json(
        system="s", user="u", schema=SCHEMA, request_id="r1"
    )

    assert response.data == PAYLOAD
    assert seen["stream"] is True
    assert seen["stream_options"] == {"include_usage": True}
    assert seen["reasoning_effort"] == "low"
    assert (response.tokens_in, response.tokens_out) == (120, 30)


def test_litellm_client_omits_reasoning_effort_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    """Параметр рассуждения отправляется только если он задан: не все модели его знают."""
    import litellm

    seen: dict[str, object] = {}

    def capture(**kwargs: object) -> Iterator[_FakeChunk]:
        seen.update(kwargs)
        return _stream(json.dumps(PAYLOAD))

    monkeypatch.setattr(litellm, "completion", capture)
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.0, raising=False)

    LiteLLMClient(settings(), model="qwen3").json(
        system="s", user="u", schema=SCHEMA, request_id="r1"
    )

    assert "reasoning_effort" not in seen


def test_litellm_client_stream_dying_midway_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Шлюз рвёт поток на середине генерации — это недоступность, а не битый вывод."""
    import litellm

    def dying_stream(**kwargs: object) -> Iterator[_FakeChunk]:
        def parts() -> Iterator[_FakeChunk]:
            yield _FakeChunk(_FakeStreamChoice(content='{"entities": ['))
            raise ConnectionError("OpenAIException - Connection error")

        return parts()

    monkeypatch.setattr(litellm, "completion", dying_stream)
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.0, raising=False)

    with pytest.raises(LLMUnavailable):
        LiteLLMClient(settings(), model="qwen3").json(
            system="s", user="u", schema=SCHEMA, request_id="r1"
        )


def test_litellm_client_truncated_answer_is_a_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Обрезанный лимитом токенов ответ — отказ, а не попытка разобрать половина JSON."""
    import litellm

    monkeypatch.setattr(litellm, "completion", lambda **_: _stream('{"ents', finish="length"))
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.0, raising=False)

    with pytest.raises(LLMResponseError) as info:
        LiteLLMClient(settings(), model="qwen3").json(
            system="s", user="u", schema=SCHEMA, request_id="r1"
        )

    assert "обрезан" in str(info.value)


def test_openai_compatible_endpoint_gets_provider_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    """litellm без префикса не знает провайдера: `api_base` — это OpenAI-совместимый эндпоинт."""
    import litellm

    seen: dict[str, object] = {}

    def capture(**kwargs: object) -> _FakeResponse:
        seen.update(kwargs)
        return _FakeResponse(json.dumps(PAYLOAD))

    monkeypatch.setattr(litellm, "completion", capture)
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.0, raising=False)
    client = LiteLLMClient(
        settings(llm_backend="cloud", base_url="https://api.airub.ru/v1"),
        model="deepseek-v4.1-flash",
    )

    response = client.json(system="s", user="u", schema=SCHEMA, request_id="r1")

    assert seen["model"] == "openai/deepseek-v4.1-flash"
    assert seen["api_base"] == "https://api.airub.ru/v1"
    assert response.model == "deepseek-v4.1-flash", "логическое имя не портится префиксом"


def test_model_with_provider_prefix_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    seen: dict[str, object] = {}
    monkeypatch.setattr(
        litellm, "completion", lambda **kw: (seen.update(kw), _FakeResponse("{}"))[1]
    )
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.0, raising=False)

    LiteLLMClient(
        settings(llm_backend="local", base_url="http://localhost:8000/v1"),
        model="openai/qwen3-8b",
    ).json(system="s", user="u", schema=SCHEMA, request_id="r1")

    assert seen["model"] == "openai/qwen3-8b"


def test_no_base_url_keeps_model_as_is(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    seen: dict[str, object] = {}
    monkeypatch.setattr(
        litellm, "completion", lambda **kw: (seen.update(kw), _FakeResponse("{}"))[1]
    )
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.0, raising=False)

    LiteLLMClient(settings(llm_backend="local"), model="gpt-4o-mini").json(
        system="s", user="u", schema=SCHEMA, request_id="r1"
    )

    assert seen["model"] == "gpt-4o-mini"


# --- запись живого ответа в фикстуру ---------------------------------------


class _RecordingInner:
    def __init__(self, content: str) -> None:
        self._content = content
        self.calls = 0

    def json(self, **_kwargs: object) -> LlmResponse:
        self.calls += 1
        return LlmResponse(
            data=json.loads(self._content),
            model="qwen3",
            tokens_in=10,
            tokens_out=5,
            usd=0.001,
            seconds=0.5,
        )


def test_recording_client_writes_a_fixture_the_offline_client_reads(tmp_path: Path) -> None:
    from agent.llm.client import RecordingClient

    inner = _RecordingInner(json.dumps(PAYLOAD))
    client = RecordingClient(inner, tmp_path)

    live = client.json(system="s", user="u", schema=SCHEMA, request_id="llm-only:S2")
    replayed = RecordedClient(tmp_path).json(
        system="s", user="u", schema=SCHEMA, request_id="llm-only:S2"
    )

    assert live.data == replayed.data == PAYLOAD
    assert replayed.tokens_in == live.tokens_in


def test_recording_client_keeps_the_first_answer(tmp_path: Path) -> None:
    from agent.llm.client import RecordingClient

    RecordingClient(_RecordingInner(json.dumps(PAYLOAD)), tmp_path).json(
        system="s", user="u", schema=SCHEMA, request_id="r1"
    )
    RecordingClient(_RecordingInner(json.dumps({**PAYLOAD, "warnings": ["иное"]})), tmp_path).json(
        system="s", user="u", schema=SCHEMA, request_id="r1"
    )

    replayed = RecordedClient(tmp_path).json(system="s", user="u", schema=SCHEMA, request_id="r1")

    assert replayed.data == PAYLOAD
