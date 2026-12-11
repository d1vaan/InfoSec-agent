"""Контракт U-04: дисковый кэш ответов LLM."""

from __future__ import annotations

import json
from pathlib import Path

from agent.llm.cache import CachedClient, JsonCache
from agent.llm.client import LlmResponse


def test_key_depends_on_model_and_version() -> None:
    base = {"model": "qwen3", "prompt_version": "extract-v1", "payload": "текст"}

    key = JsonCache.key(**base)

    assert len(key) == 32
    assert key == JsonCache.key(**base)
    assert key != JsonCache.key(**{**base, "model": "glm4"})
    assert key != JsonCache.key(**{**base, "prompt_version": "extract-v2"})
    assert key != JsonCache.key(**{**base, "payload": "другой"})


def test_miss_returns_none(tmp_path: Path) -> None:
    cache = JsonCache(tmp_path)

    assert cache.get("a" * 32) is None


def test_put_then_get(tmp_path: Path) -> None:
    cache = JsonCache(tmp_path)

    cache.put("b" * 32, {"entities": [1, 2]})

    assert cache.get("b" * 32) == {"entities": [1, 2]}


def test_put_leaves_no_tmp_files(tmp_path: Path) -> None:
    cache = JsonCache(tmp_path)

    cache.put("c" * 32, {"x": 1})

    assert list(tmp_path.glob("*.tmp")) == []


def test_corrupted_file_is_a_miss(tmp_path: Path) -> None:
    cache = JsonCache(tmp_path)
    (tmp_path / f"{'d' * 32}.json").write_text("{ broken", encoding="utf-8")

    assert cache.get("d" * 32) is None


def test_cache_survives_new_instance(tmp_path: Path) -> None:
    JsonCache(tmp_path).put("e" * 32, {"persisted": True})

    assert JsonCache(tmp_path).get("e" * 32) == {"persisted": True}


class _CountingClient:
    def __init__(self) -> None:
        self.calls = 0

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls += 1
        return LlmResponse(
            data={"n": self.calls},
            model="qwen3",
            tokens_in=1,
            tokens_out=1,
            usd=0.0,
            seconds=0.0,
        )


def test_cached_client_hits_inner_once(tmp_path: Path) -> None:
    inner = _CountingClient()
    client = CachedClient(inner, JsonCache(tmp_path), model="qwen3", prompt_version="extract-v1")

    first = client.json(system="s", user="u", schema={}, request_id="r1")
    second = client.json(system="s", user="u", schema={}, request_id="r1")

    assert inner.calls == 1
    assert first.data == second.data == {"n": 1}


def test_cached_client_distinguishes_prompts(tmp_path: Path) -> None:
    inner = _CountingClient()
    client = CachedClient(inner, JsonCache(tmp_path), model="qwen3", prompt_version="extract-v1")

    first = client.json(system="s", user="первый", schema={}, request_id="r1")
    second = client.json(system="s", user="второй", schema={}, request_id="r1")

    assert inner.calls == 2
    assert first.data != second.data


def test_cache_payload_includes_schema(tmp_path: Path) -> None:
    inner = _CountingClient()
    client = CachedClient(inner, JsonCache(tmp_path), model="qwen3", prompt_version="extract-v1")

    client.json(system="s", user="u", schema={"type": "object"}, request_id="r1")
    client.json(system="s", user="u", schema={"type": "array"}, request_id="r1")

    assert inner.calls == 2


def test_generation_params_split_the_cache(tmp_path: Path) -> None:
    """Ответ, полученный с `reasoning_effort`, не достаётся прогону без него (ADR-0017)."""
    inner = _CountingClient()
    common = {"model": "qwen3", "prompt_version": "extract-v1"}

    low = CachedClient(
        inner,
        JsonCache(tmp_path),
        **common,
        generation={"temperature": 0, "max_output_tokens": 8192, "reasoning_effort": "low"},
    )
    plain = CachedClient(
        inner,
        JsonCache(tmp_path),
        **common,
        generation={"temperature": 0, "max_output_tokens": 8192},
    )

    low.json(system="s", user="u", schema={}, request_id="r1")
    plain.json(system="s", user="u", schema={}, request_id="r1")

    assert inner.calls == 2


def test_unset_generation_param_is_the_same_request(tmp_path: Path) -> None:
    """`None` — параметр не отправляли: это тот же запрос, кэш обязан попадать."""
    inner = _CountingClient()
    common = {"model": "qwen3", "prompt_version": "extract-v1"}

    with_none = CachedClient(
        inner,
        JsonCache(tmp_path),
        **common,
        generation={"temperature": 0, "reasoning_effort": None},
    )
    without = CachedClient(inner, JsonCache(tmp_path), **common, generation={"temperature": 0})

    with_none.json(system="s", user="u", schema={}, request_id="r1")
    without.json(system="s", user="u", schema={}, request_id="r1")

    assert inner.calls == 1


def test_cache_file_is_valid_json(tmp_path: Path) -> None:
    cache = JsonCache(tmp_path)
    cache.put("f" * 32, {"a": "б"})

    raw = (tmp_path / f"{'f' * 32}.json").read_text(encoding="utf-8")

    assert json.loads(raw) == {"a": "б"}
