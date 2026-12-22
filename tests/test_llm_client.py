"""Контракт U-03: клиент LLM без ретраев и без валидации схемы."""

from __future__ import annotations

import json
import shutil
import string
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

SAFE_NAME_CHARS = set(string.ascii_letters + string.digits + "._-")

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


@pytest.mark.parametrize(
    "request_id",
    [
        "../../evil",
        "..\\..\\evil",
        "..\\..\\../evil",
        "/etc/passwd",
        "C:\\Windows\\system32",
        "zone:dmz/../../S1",
        "….\\dots",
        "",
    ],
)
def test_fixture_path_never_leaves_the_root(tmp_path: Path, request_id: str) -> None:
    """`request_id` — это `chunk.id` или `finding.id`, каталог — аргумент CLI.

    Имя строится только из белого списка, поэтому ни `/`, ни `\\`, ни `..` не могут
    увести файл за пределы каталога фикстур: ответ модели пишется туда, где его ищут.
    """
    path = fixture_path(tmp_path, request_id)

    assert path.parent == tmp_path
    assert path.name not in {".json", "..json"}
    assert set(path.name) <= SAFE_NAME_CHARS
    assert path.resolve().is_relative_to(tmp_path.resolve())


def test_fixture_path_refuses_a_whitelist_with_a_separator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Страховка: если белый список пропустит разделитель, вызов упадёт, а не запишет файл мимо.

    Сейчас `_UNSAFE` вырезает и `/`, и `\\`, поэтому до ветки дело не доходит — тест
    расширяет белый список намеренно и проверяет, что это замечается.
    """
    import re

    from agent.llm import client as client_module

    monkeypatch.setattr(client_module, "_UNSAFE", re.compile(r"[^A-Za-z0-9._/-]+"))

    with pytest.raises(LLMUnavailable, match="не помещается"):
        fixture_path(tmp_path, "../../evil")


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


# --- версия промпта в записанном ответе ------------------------------------

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "llm"
V1_ANSWER = FIXTURE_ROOT / "extract-v1" / "S2" / "doc_access-order_c00.json"


@pytest.mark.parametrize(
    ("recorded", "expected"),
    [(None, "extract-v2"), ("extract-v1", "extract-v2"), ("extract-v2", "extract-v1")],
)
def test_recorded_client_refuses_an_answer_from_another_prompt(
    tmp_path: Path, recorded: str | None, expected: str
) -> None:
    """Ответ, записанный под другой промпт, — подмена, а не «данные для чанка» (ADR-0017).

    Содержимое такого ответа выглядит правдоподобно: отличить его можно только по
    версии промпта, которую записывающая сторона оставила рядом с `request_id`.
    """
    body = {"request_id": "chunk-a", "data": PAYLOAD}
    if recorded is not None:
        body["prompt_version"] = recorded
    path = fixture_path(tmp_path, "chunk-a")
    path.write_text(json.dumps(body), encoding="utf-8")

    with pytest.raises(LLMResponseError, match="промпт"):
        RecordedClient(tmp_path, prompt_version=expected).json(
            system="s", user="u", schema=SCHEMA, request_id="chunk-a"
        )


def test_recorded_client_accepts_the_matching_prompt_version(tmp_path: Path) -> None:
    body = {"request_id": "chunk-a", "prompt_version": "extract-v2", "data": PAYLOAD}
    path = fixture_path(tmp_path, "chunk-a")
    path.write_text(json.dumps(body), encoding="utf-8")

    response = RecordedClient(tmp_path, prompt_version="extract-v2").json(
        system="s", user="u", schema=SCHEMA, request_id="chunk-a"
    )

    assert response.data == PAYLOAD


def test_recorded_client_refuses_a_real_v1_answer_under_a_v2_prompt(tmp_path: Path) -> None:
    """Тот самый кейс батча 4: файл из каталога `extract-v1` лёг в каталог `extract-v2`."""
    if not V1_ANSWER.is_file():
        pytest.skip("записанный ответ extract-v1 отсутствует")
    shutil.copy(V1_ANSWER, fixture_path(tmp_path, "doc:access-order#c00"))

    with pytest.raises(LLMResponseError, match="extract-v1"):
        RecordedClient(tmp_path, prompt_version="extract-v2").json(
            system="s", user="u", schema=SCHEMA, request_id="doc:access-order#c00"
        )

    replayed = RecordedClient(tmp_path, prompt_version="extract-v1").json(
        system="s", user="u", schema=SCHEMA, request_id="doc:access-order#c00"
    )
    assert replayed.data["chunk_id"] == "doc:access-order#c00"


def test_recording_client_writes_the_prompt_version(tmp_path: Path) -> None:
    """Версия промпта записывается вместе с ответом: без неё фикстура ничем не подтверждена."""
    from agent.llm.client import RecordingClient

    RecordingClient(
        _RecordingInner(json.dumps(PAYLOAD)), tmp_path, prompt_version="extract-v2"
    ).json(system="s", user="u", schema=SCHEMA, request_id="r1")

    written = json.loads(fixture_path(tmp_path, "r1").read_text(encoding="utf-8"))

    assert written["prompt_version"] == "extract-v2"
    assert written["request_id"] == "r1"
    assert (
        RecordedClient(tmp_path, prompt_version="extract-v2")
        .json(system="s", user="u", schema=SCHEMA, request_id="r1")
        .data
        == PAYLOAD
    )


def test_every_recorded_answer_in_the_repository_names_its_prompt() -> None:
    """Каталог фикстур назван версией промпта — поле внутри файла обязано это подтверждать.

    Иначе каталог можно переименовать или переложить файл между каталогами, и ни один
    прогон этого не заметит: `request_id` совпадёт, потому что id чанков в сценариях общие.
    """
    if not FIXTURE_ROOT.is_dir():
        pytest.skip("каталог записанных ответов отсутствует")
    files = sorted(FIXTURE_ROOT.rglob("*.json"))
    broken = []

    for path in files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        expected = path.parent.parent.name
        if payload.get("prompt_version") != expected:
            broken.append(f"{path.relative_to(FIXTURE_ROOT)}: {payload.get('prompt_version')!r}")

    assert broken == []
    assert len(files) == 62


# --- параметры генерации в запросе (ADR-0017 § 4) ---------------------------


def test_request_carries_the_generation_parameters(monkeypatch: pytest.MonkeyPatch) -> None:
    """Бюджет ответа, температура и таймаут уходят в запрос, а не живут только в настройках.

    Числа взяты не из дефолтов: иначе тест прошёл бы и на хардкоде `8192` в клиенте,
    а расхождение «настройка ↔ запрос» — это ровно то, из-за прогон не повторяется.
    """
    import litellm

    seen: dict[str, object] = {}

    def capture(**kwargs: object) -> Iterator[_FakeChunk]:
        seen.update(kwargs)
        return _stream(json.dumps(PAYLOAD))

    monkeypatch.setattr(litellm, "completion", capture)
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.0, raising=False)

    LiteLLMClient(
        settings(max_output_tokens=1234, temperature=0.3, timeout_s=77, reasoning_effort="low"),
        model="qwen3",
    ).json(system="s", user="u", schema=SCHEMA, request_id="r1")

    assert seen["max_tokens"] == 1234
    assert seen["temperature"] == 0.3
    assert seen["timeout"] == 77
    assert seen["reasoning_effort"] == "low"
