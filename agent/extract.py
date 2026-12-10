"""Чанк → ExtractionResult с проверенными цитатами. Единственное место, где LLM читает текст."""

from __future__ import annotations

import copy
import json
from collections.abc import Collection
from functools import lru_cache
from pathlib import Path
from typing import Any, get_args

import jsonschema
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import ValidationError

from agent.admission import check_admission
from agent.llm.client import LLMClient
from agent.models import Chunk, EntityType, ExtractionResult, Predicate

PROMPT_VERSION = "extract-v1"
_MAX_ATTEMPTS = 2

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "extraction.schema.json"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

_RETRY_HEADER = """

Предыдущий ответ отклонён валидатором со следующими ошибками:
{errors}

Верни исправленный JSON-объект, устранив эти ошибки. Требования схемы остаются
в силе.
"""


class ExtractionError(Exception):
    """Ответ модели не прошёл валидацию после повтора."""

    def __init__(self, chunk_id: str, errors: list[str]) -> None:
        super().__init__(f"{chunk_id}: {'; '.join(errors[:5])}")
        self.chunk_id = chunk_id
        self.errors = errors


@lru_cache(maxsize=1)
def _schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def extraction_schema() -> dict[str, Any]:
    """Копия JSON-схемы ответа экстрактора."""
    return copy.deepcopy(_schema())


@lru_cache(maxsize=1)
def _environment() -> Environment:
    return Environment(
        loader=FileSystemLoader(PROMPTS_DIR),
        undefined=StrictUndefined,
        keep_trailing_newline=False,
        autoescape=False,
    )


def _render(template: str, **context: Any) -> str:
    return _environment().get_template(template).render(**context).strip()


def build_prompt(chunk: Chunk, *, prompt_version: str = PROMPT_VERSION) -> tuple[str, str]:
    """Пара (system, user) для извлечения фактов из чанка."""
    return (
        _render("extract.system.j2"),
        _render(
            "extract.user.j2",
            doc_id=chunk.doc_id,
            chunk_id=chunk.id,
            prompt_version=prompt_version,
            chunk_text=chunk.text.strip(),
            entity_types=", ".join(get_args(EntityType)),
            predicates=", ".join(get_args(Predicate)),
            schema_json=json.dumps(extraction_schema(), ensure_ascii=False, indent=2),
        ),
    )


def _jsonschema_message(error: jsonschema.ValidationError) -> str:
    path = "/".join(str(part) for part in error.absolute_path) or "<корень>"
    return f"{path}: {error.message}"


def _pydantic_message(error: Any) -> str:
    path = ".".join(str(part) for part in error["loc"]) or "<корень>"
    return f"{path}: {error['msg']}"


def _format_errors(errors: list[str]) -> str:
    return "\n".join(f"- {item}" for item in errors)


def validate_response(raw: Any, chunk: Chunk) -> ExtractionResult:
    """Проверить сырой ответ модели по JSON-схеме и pydantic; ID взять из чанка."""
    if not isinstance(raw, dict):
        raise ExtractionError(
            chunk.id, [f"<корень>: ожидался JSON-объект, получено {type(raw).__name__}"]
        )

    schema_errors = sorted(
        jsonschema.Draft202012Validator(extraction_schema()).iter_errors(raw),
        key=lambda error: [str(part) for part in error.absolute_path],
    )
    if schema_errors:
        raise ExtractionError(chunk.id, [_jsonschema_message(error) for error in schema_errors])

    try:
        result = ExtractionResult.model_validate(raw)
    except ValidationError as exc:
        raise ExtractionError(chunk.id, [_pydantic_message(item) for item in exc.errors()]) from exc

    warnings = list(result.warnings)
    if result.document_id != chunk.doc_id:
        warnings.append(f"id_mismatch:document_id={result.document_id}")
    if result.chunk_id != chunk.id:
        warnings.append(f"id_mismatch:chunk_id={result.chunk_id}")
    if chunk.text.strip() and not result.entities:
        warnings.append("empty_extraction")

    return result.model_copy(
        update={"document_id": chunk.doc_id, "chunk_id": chunk.id, "warnings": warnings}
    )


_CHEVRONS = str.maketrans({"«": '"', "»": '"', "„": '"', "“": '"', "”": '"', "‘": "'", "’": "'"})


def _normalize(text: str) -> str:
    return " ".join(text.translate(_CHEVRONS).split())


def check_quotes(result: ExtractionResult, chunk: Chunk) -> ExtractionResult:
    """Понизить до AMBIGUOUS факты, чья цитата не найдена в чанке. Регистр значим."""
    haystack = _normalize(chunk.text)
    warnings = list(result.warnings)

    entities = []
    for item in result.entities:
        if _normalize(item.source.quote) in haystack:
            entities.append(item)
            continue
        warnings.append(f"quote_not_found:{item.local_id}")
        entities.append(item.model_copy(update={"confidence": "AMBIGUOUS"}))

    relations = []
    for item in result.relations:
        if _normalize(item.source.quote) in haystack:
            relations.append(item)
            continue
        warnings.append(f"quote_not_found:rel:{item.from_}:{item.predicate}:{item.to}")
        relations.append(item.model_copy(update={"confidence": "AMBIGUOUS"}))

    return result.model_copy(
        update={"entities": entities, "relations": relations, "warnings": warnings}
    )


def extract_chunk(
    chunk: Chunk,
    llm: LLMClient,
    *,
    schema: dict[str, Any],
    prompt_version: str = PROMPT_VERSION,
    known_controls: Collection[str] | None = None,
) -> ExtractionResult:
    """Извлечь факты из чанка; при нарушении контракта — один повтор, затем отказ."""
    system, user = build_prompt(chunk, prompt_version=prompt_version)
    errors: list[str] = []
    retried_admission = False

    for attempt in range(_MAX_ATTEMPTS):
        prompt = (
            user if attempt == 0 else f"{user}{_RETRY_HEADER.format(errors=_format_errors(errors))}"
        )
        response = llm.json(system=system, user=prompt, schema=schema, request_id=chunk.id)
        try:
            result = validate_response(response.data, chunk)
        except ExtractionError as exc:
            errors = exc.errors
            continue

        report = check_admission(result, known_controls=known_controls)
        if report.refused:
            errors = [item.message for item in report.violations if item.level == 1]
            continue
        if report.violations and attempt + 1 < _MAX_ATTEMPTS:
            errors = [report.retry_hint]
            retried_admission = True
            continue

        accepted = report.result
        if retried_admission:
            accepted = accepted.model_copy(
                update={"warnings": [*accepted.warnings, "admission_retried"]}
            )
        return check_quotes(accepted, chunk)

    raise ExtractionError(chunk.id, errors)


__all__ = [
    "PROMPT_VERSION",
    "ExtractionError",
    "build_prompt",
    "check_quotes",
    "extract_chunk",
    "extraction_schema",
    "validate_response",
]
