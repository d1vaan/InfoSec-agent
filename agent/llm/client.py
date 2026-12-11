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
    """Путь к файлу записанного ответа; имя очищено от небезопасных символов.

    `request_id` — это `chunk.id` или `finding.id`, а каталог фикстур приходит из
    аргумента командной строки, поэтому имя строится только из белого списка
    символов. Проверка после подстановки — страховка: если белый список когда-нибудь
    расширят разделителем, вызов упадёт здесь, а не запишет файл вне корня.
    """
    stem = _UNSAFE.sub("_", request_id).strip("_") or "response"
    path = root / f"{stem}.json"
    if path.name != f"{stem}.json":
        raise LLMUnavailable(f"request_id не помещается в имя файла: {request_id!r}")
    return path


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
    """Читает записанные ответы из каталога фикстур. Сеть не используется.

    `prompt_version` — какой промпт отправляет вызывающая сторона (`extract-v1`,
    `extract-v2`, `explain-v1`). Если он задан, фикстура обязана нести то же поле:
    ответ, записанный под другой промпт, — это не «данные для чанка», а подмена,
    и отличить её по содержимому нельзя.
    """

    def __init__(self, root: Path, *, prompt_version: str | None = None) -> None:
        self._root = root
        self._prompt_version = prompt_version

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
        recorded_prompt = payload.get("prompt_version")
        if self._prompt_version is not None and recorded_prompt != self._prompt_version:
            raise LLMResponseError(
                str(recorded_prompt),
                f"фикстура {path.name} записана для промпта {recorded_prompt!r}, "
                f"прогон отправляет {self._prompt_version!r}",
            )
        return LlmResponse(
            data=payload.get("data", {}),
            model=str(payload.get("model", "recorded")),
            tokens_in=int(payload.get("tokens_in", 0)),
            tokens_out=int(payload.get("tokens_out", 0)),
            usd=float(payload.get("usd", 0.0)),
            seconds=float(payload.get("seconds", 0.0)),
        )


class RecordingClient:
    """Живой ответ записывается фикстурой; первый ответ остаётся, как в `data/gold/`.

    `prompt_version` пишется в фикстуру рядом с `request_id`, чтобы ответ был
    привязан к промпту, который его породил.
    """

    def __init__(self, inner: LLMClient, root: Path, *, prompt_version: str | None = None) -> None:
        self._inner = inner
        self._root = root
        self._prompt_version = prompt_version

    def json(
        self, *, system: str, user: str, schema: dict[str, Any], request_id: str
    ) -> LlmResponse:
        response = self._inner.json(system=system, user=user, schema=schema, request_id=request_id)
        path = fixture_path(self._root, request_id)
        if not path.is_file():
            payload: dict[str, Any] = {"request_id": request_id}
            if self._prompt_version is not None:
                payload["prompt_version"] = self._prompt_version
            payload.update(
                {
                    "data": response.data,
                    "model": response.model,
                    "tokens_in": response.tokens_in,
                    "tokens_out": response.tokens_out,
                    "usd": response.usd,
                    "seconds": response.seconds,
                }
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return response


def provider_model(model: str, base_url: str | None) -> str:
    """Имя модели для litellm: у OpenAI-совместимого эндпоинта нужен префикс `openai/`."""
    if base_url and "/" not in model:
        return f"openai/{model}"
    return model


def _accumulate(result: Any, *, model: str) -> tuple[str, str | None, Any, Any]:
    """Собрать ответ модели: текст, причину остановки, счётчики токенов, объект для цены.

    Основной режим — стриминг (ADR-0017): шлюз обрывает безстримовый ответ, пока
    модель молча генерирует, а по частям соединение живёт. Рассуждение
    reasoning-моделей (`reasoning_content`) в ответ не входит: берётся только
    `content`. Один объект ответа вместо потока тоже принимается.
    """
    if hasattr(result, "choices"):
        choice = result.choices[0]
        message = getattr(choice, "message", None)
        content = str(getattr(message, "content", None) or "")
        finish = getattr(choice, "finish_reason", None)
        return content, finish, getattr(result, "usage", None), result

    pieces: list[str] = []
    finish: str | None = None
    usage: Any = None
    for chunk in result:
        if getattr(chunk, "usage", None) is not None:
            usage = chunk.usage
        if not getattr(chunk, "choices", None):
            continue
        choice = chunk.choices[0]
        finish = getattr(choice, "finish_reason", None) or finish
        piece = getattr(choice.delta, "content", None)
        if piece:
            pieces.append(piece)
    return "".join(pieces), finish, usage, _response_for_cost(model, usage)


def _response_for_cost(model: str, usage: Any) -> Any:
    """Ответ для `litellm.completion_cost`: из потока доживают только счётчики."""
    try:
        from litellm.types.utils import ModelResponse

        return ModelResponse(model=model, usage=usage)
    except Exception:  # noqa: BLE001 — цена best-effort, отсутствие объекта не ошибка прогона
        return None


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
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if self._settings.reasoning_effort:
            kwargs["reasoning_effort"] = self._settings.reasoning_effort
        if self._settings.base_url:
            kwargs["api_base"] = self._settings.base_url
        if self._settings.api_key is not None:
            kwargs["api_key"] = self._settings.api_key.get_secret_value()

        try:
            raw = litellm.completion(**kwargs)
            # Поток рвётся и во время чтения: шлюз отдаёт ошибку в середине генерации.
            # Такой отказ — недоступность, а не битый вывод: чанк уйдёт в карантин.
            content, finish, usage, priced = _accumulate(raw, model=self._model)
        except Exception as exc:  # noqa: BLE001 — любая причина недоступности
            raise LLMUnavailable(f"{self._model}: {exc}") from exc

        seconds = time.monotonic() - started
        if finish == "length":
            # Обрезанный ответ неотличим от галлюцинации: молча чинить его нельзя.
            raise LLMResponseError(
                content,
                f"ответ обрезан на лимите {self._settings.max_output_tokens} токенов",
            )
        data = _parse_object(content)
        return LlmResponse(
            data=data,
            model=self._model,
            tokens_in=int(getattr(usage, "prompt_tokens", 0) or 0),
            tokens_out=int(getattr(usage, "completion_tokens", 0) or 0),
            usd=_cost(priced),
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
