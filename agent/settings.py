"""Конфигурация из окружения. Больше ничего."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr

_ENV_KEYS = (
    "LLM_BACKEND",
    "EXTRACTOR_MODEL",
    "EXPLAINER_MODEL",
    "BASE_URL",
    "API_KEY",
    "TEMPERATURE",
    "TIMEOUT_S",
    "MAX_OUTPUT_TOKENS",
    "REASONING_EFFORT",
    "GRAPH_DIR",
    "RUNS_DIR",
    "FIXTURES_DIR",
    "PROMPT_VERSION",
)
_REQUIRED = ("EXTRACTOR_MODEL", "EXPLAINER_MODEL")


class SettingsError(Exception):
    """Ошибка конфигурации: список пропущенных ключей либо причина."""

    def __init__(self, message: str, *, missing: list[str] | None = None) -> None:
        super().__init__(message)
        self.missing: list[str] = missing or []


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    llm_backend: Literal["cloud", "local", "recorded"] = "local"
    extractor_model: str
    explainer_model: str
    base_url: str | None = None
    api_key: SecretStr | None = None
    temperature: float = 0.0
    timeout_s: float = 120.0
    max_output_tokens: int = 8192
    # для reasoning-моделей: minimal | low | medium | high. Без него модель тратит
    # весь бюджет ответа на рассуждение и до JSON не доходит (ADR-0017)
    reasoning_effort: str | None = None
    graph_dir: Path = Path("data/graph")
    runs_dir: Path = Path("eval/results")
    fixtures_dir: Path = Path("data/fixtures/llm")
    prompt_version: str = "v2"


def _read_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        values[key.strip()] = value
    return values


def _opt(value: str | None) -> str | None:
    return value if value else None


def load_settings(
    env: Mapping[str, str] | None = None,
    env_file: Path | None = Path(".env"),
) -> Settings:
    """Прочитать `.env`, наложить окружение и собрать `Settings`."""
    file_vars = _read_env_file(env_file) if env_file is not None else {}
    environ = dict(os.environ) if env is None else dict(env)
    merged = {**file_vars, **environ}

    missing = [key for key in _REQUIRED if not merged.get(key)]
    if missing:
        raise SettingsError(
            f"не заданы обязательные переменные: {', '.join(missing)}",
            missing=missing,
        )

    backend = merged.get("LLM_BACKEND") or "local"
    if backend not in ("cloud", "local", "recorded"):
        raise SettingsError(f"LLM_BACKEND={backend!r}: допустимо cloud|local|recorded")

    try:
        settings = Settings(
            llm_backend=backend,
            extractor_model=merged["EXTRACTOR_MODEL"],
            explainer_model=merged["EXPLAINER_MODEL"],
            base_url=_opt(merged.get("BASE_URL")),
            api_key=_opt(merged.get("API_KEY")),
            temperature=float(merged.get("TEMPERATURE") or 0.0),
            timeout_s=float(merged.get("TIMEOUT_S") or 120.0),
            max_output_tokens=int(merged.get("MAX_OUTPUT_TOKENS") or 8192),
            reasoning_effort=_opt(merged.get("REASONING_EFFORT")),
            graph_dir=Path(merged.get("GRAPH_DIR") or "data/graph"),
            runs_dir=Path(merged.get("RUNS_DIR") or "eval/results"),
            fixtures_dir=Path(merged.get("FIXTURES_DIR") or "data/fixtures/llm"),
            prompt_version=merged.get("PROMPT_VERSION") or "v1",
        )
    except (TypeError, ValueError) as exc:
        raise SettingsError(f"некорректная конфигурация: {exc}") from exc

    if settings.llm_backend == "recorded" and not settings.fixtures_dir.is_dir():
        raise SettingsError(
            f"LLM_BACKEND=recorded, но каталог фикстур не найден: {settings.fixtures_dir}"
        )
    if settings.max_output_tokens < 1:
        raise SettingsError(
            f"MAX_OUTPUT_TOKENS должен быть положительным: {settings.max_output_tokens}"
        )
    return settings


__all__ = ["Settings", "SettingsError", "load_settings"]
