"""Дисковый кэш ответов LLM по содержимому запроса."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from agent.llm.client import LLMClient, LlmResponse

logger = logging.getLogger(__name__)


class JsonCache:
    """Каталог JSON-файлов, имя — ключ от запроса."""

    def __init__(self, root: Path) -> None:
        self._root = root

    @staticmethod
    def key(*, model: str, prompt_version: str, payload: str) -> str:
        digest = hashlib.sha256(f"{model}|{prompt_version}|{payload}".encode())
        return digest.hexdigest()[:32]

    def _path(self, key: str) -> Path:
        return self._root / f"{key}.json"

    def get(self, key: str) -> dict[str, Any] | None:
        path = self._path(key)
        if not path.is_file():
            return None
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("кэш повреждён, считаем промахом: %s (%s)", path.name, exc)
            return None
        return value if isinstance(value, dict) else None

    def put(self, key: str, value: dict[str, Any]) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        path = self._path(key)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)


class CachedClient:
    """Обёртка над клиентом: попадание в кэш не вызывает модель."""

    def __init__(
        self,
        inner: LLMClient,
        cache: JsonCache,
        *,
        model: str,
        prompt_version: str,
        generation: Mapping[str, Any] | None = None,
    ) -> None:
        self._inner = inner
        self._cache = cache
        self._model = model
        self._prompt_version = prompt_version
        # Параметры генерации входят в ключ: `reasoning_effort` и бюджет ответа
        # меняют вывод, поэтому ответ, полученный с ними, не должен доставаться
        # прогону без них (ADR-0017). `None` = параметр не отправляли = то же самое.
        self._generation = {k: v for k, v in (generation or {}).items() if v is not None}

    def _key(self, *, system: str, user: str, schema: dict[str, Any]) -> str:
        payload = json.dumps(
            {"system": system, "user": user, "schema": schema, "generation": self._generation},
            ensure_ascii=False,
            sort_keys=True,
        )
        return JsonCache.key(
            model=self._model, prompt_version=self._prompt_version, payload=payload
        )

    def json(
        self, *, system: str, user: str, schema: dict[str, Any], request_id: str
    ) -> LlmResponse:
        key = self._key(system=system, user=user, schema=schema)
        cached = self._cache.get(key)
        if cached is not None:
            return LlmResponse(
                data=cached,
                model=self._model,
                tokens_in=0,
                tokens_out=0,
                usd=0.0,
                seconds=0.0,
            )
        response = self._inner.json(system=system, user=user, schema=schema, request_id=request_id)
        self._cache.put(key, response.data)
        return response


__all__ = ["CachedClient", "JsonCache"]
