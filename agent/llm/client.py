"""Вызов языковой модели: сырой JSON и стоимость. Без ретраев и валидации схемы."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import litellm

from agent.settings import Settings

_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


class LlmError(Exception):
    """Базовая ошибка клиента LLM."""


class LLMUnavailable(LlmError):
    """Модель недоступна: сеть, таймаут, отсутствующая фикстура."""


class LLMResponseError(LlmError):
    """Провайдер вернул данные, которые не являются JSON-объектом."""

    def __init__(self, raw: str, reason: str) -> None:
        super().__init__(f"{reason}: {raw[:200]!r}")
        self.raw = raw
        self.reason = reason


@dataclass(frozen=True)
class LlmResponse:
    data: dict[str, Any]
    model: str
    tokens_in: int
    tokens_out: int
    usd: float
    seconds: float


class LLMClient(Protocol):
    def json(
        self, *, system: str, user: str, schema: dict[str, Any], request_id: str
    ) -> LlmResponse: ...


def fixture_path(root: Path, request_id: str) -> Path:
    """Путь к файлу записанного ответа; имя очищено от небезопасных символов."""
    stem = _UNSAFE.sub("_", request_id).strip("_") or "response"
    return root / f"{stem}.json"


def _strip_fence(text: str) -> str:
    return _FENCE.sub("", text).strip()


def _parse_object(content: str) -> dict[str, Any]:
    try:
        value = json.loads(_strip_fence(content))
    except json.JSONDecodeError as exc:
        raise LLMResponseError(content, f"не JSON: {exc.msg}") from exc
    if not isinstance(value, dict):
        raise LLMResponseError(content, f"ожидался JSON-объект, получено {type(value).__name__}")
    return value


class RecordedClient:
    """Читает записанные ответы из каталога фикстур. Сеть не используется."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def json(
        self, *, system: str, user: str, schema: dict[str, Any], request_id: str
    ) -> LlmResponse:
        path = fixture_path(self._root, request_id)
        if not path.is_file():
            raise LLMUnavailable(f"нет фикстуры {path}")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise LLMResponseError(
                path.read_text(encoding="utf-8"), f"битая фикстура: {exc.msg}"
            ) from exc

        recorded = payload.get("request_id")
        if recorded is not None and recorded != request_id:
            raise LLMResponseError(str(recorded), f"фикстура {path.name} записана для {recorded!r}")
        return LlmResponse(
            data=payload.get("data", {}),
            model=str(payload.get("model", "recorded")),
            tokens_in=int(payload.get("tokens_in", 0)),
            tokens_out=int(payload.get("tokens_out", 0)),
            usd=float(payload.get("usd", 0.0)),
            seconds=float(payload.get("seconds", 0.0)),
        )


class RecordingClient:
    """Живой ответ записывается фикстурой; первый ответ остаётся, как в `data/gold/`."""

    def __init__(self, inner: LLMClient, root: Path) -> None:
        self._inner = inner
        self._root = root

    def json(
        self, *, system: str, user: str, schema: dict[str, Any], request_id: str
    ) -> LlmResponse:
        response = self._inner.json(system=system, user=user, schema=schema, request_id=request_id)
        path = fixture_path(self._root, request_id)
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {
                        "request_id": request_id,
                        "data": response.data,
                        "model": response.model,
                        "tokens_in": response.tokens_in,
                        "tokens_out": response.tokens_out,
                        "usd": response.usd,
                        "seconds": response.seconds,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        return response


def provider_model(model: str, base_url: str | None) -> str:
    """Имя модели для litellm: у OpenAI-совместимого эндпоинта нужен префикс `openai/`."""
    if base_url and "/" not in model:
        return f"openai/{model}"
    return model


class LiteLLMClient:
    """Один вызов модели через litellm. Ретраи — снаружи, в `extract`."""

    def __init__(self, settings: Settings, model: str) -> None:
        self._settings = settings
        self._model = model

    def _response_format(self, schema: dict[str, Any]) -> dict[str, Any]:
        if self._settings.llm_backend == "cloud":
            return {
                "type": "json_schema",
                "json_schema": {"name": "extraction", "schema": schema, "strict": False},
            }
        return {"type": "json_object"}

    def json(
        self, *, system: str, user: str, schema: dict[str, Any], request_id: str
    ) -> LlmResponse:
        started = time.monotonic()
        kwargs: dict[str, Any] = {
            "model": provider_model(self._model, self._settings.base_url),
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self._settings.temperature,
            "timeout": self._settings.timeout_s,
            "max_tokens": self._settings.max_output_tokens,
            "response_format": self._response_format(schema),
        }
        if self._settings.base_url:
            kwargs["api_base"] = self._settings.base_url
        if self._settings.api_key is not None:
            kwargs["api_key"] = self._settings.api_key.get_secret_value()

        try:
            response = litellm.completion(**kwargs)
        except Exception as exc:  # noqa: BLE001 — любая причина недоступности
            raise LLMUnavailable(f"{self._model}: {exc}") from exc

        seconds = time.monotonic() - started
        content = response.choices[0].message.content or ""
        data = _parse_object(content)
        usage = getattr(response, "usage", None)
        return LlmResponse(
            data=data,
            model=self._model,
            tokens_in=int(getattr(usage, "prompt_tokens", 0) or 0),
            tokens_out=int(getattr(usage, "completion_tokens", 0) or 0),
            usd=_cost(response),
            seconds=seconds,
        )


def _cost(response: Any) -> float:
    try:
        return float(litellm.completion_cost(completion_response=response))
    except Exception:  # noqa: BLE001 — локальные модели часто без цены
        return 0.0


__all__ = [
    "LLMClient",
    "LLMResponseError",
    "LLMUnavailable",
    "LiteLLMClient",
    "LlmError",
    "LlmResponse",
    "RecordedClient",
    "RecordingClient",
    "fixture_path",
    "provider_model",
]
