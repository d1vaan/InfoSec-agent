"""Чанк → ExtractionResult с проверенными цитатами. Единственное место, где LLM читает текст."""

from __future__ import annotations

import copy
import json
from collections.abc import Collection
from functools import lru_cache
from pathlib import Path
from typing import Any, get_args

import jsonschema
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import ValidationError
from rdflib import RDFS, Graph, URIRef

from agent.admission import check_admission
from agent.llm.client import LLMClient, LLMResponseError
from agent.models import Chunk, EntityType, ExtractionResult, Predicate

PROMPT_VERSION = "extract-v2"
_MAX_ATTEMPTS = 2

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "extraction.schema.json"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
ONTOLOGY_PATH = ROOT / "ontology" / "core.ttl"
RULES_PATH = ROOT / "rules" / "fstec17-core.yaml"

_RETRY_HEADER = """

Предыдущий ответ отклонён валидатором со следующими ошибками:
{errors}

Верни исправленный JSON-объект, устранив эти ошибки. Требования схемы остаются
в силе.
"""

_SEC = "https://uniit.ru/ontology/sec#"
# Порядок здесь — порядок в промпте. Это должны быть кортежи, а не множества:
# обход `set` зависит от PYTHONHASHSEED, из-за чего промпт менялся между процессами
# и ни кэш, ни повтор прогона не совпадали (см. tests/test_extract.py).
_PREDICATE_IRIS = (
    "hosts",
    "runsOn",
    "inZone",
    "processes",
    "requires",
    "applicableTo",
    "implements",
    "mitigates",
    "instanceOf",
    "protects",
    "evidencedBy",
    "derivedFrom",
)
_ENTITY_TYPE_IRI_NAMES = (
    "System",
    "Zone",
    "Host",
    "Service",
    "Application",
    "Database",
    "Account",
    "NetworkDevice",
    "DataCategory",
    "Requirement",
    "Threat",
    "Control",
    "ControlImplementation",
    "Evidence",
    "Risk",
)
_STATUS_DEFINITIONS = {
    "implemented": "мера внедрена и подтверждена доказательством",
    "planned": "мера запланирована, но ещё не реализована",
    "failed": "мера внедрена, но не выполняет свою функцию",
    "unconfirmed": "мера объявлена внедрённой, но доказательство в документах отсутствует",
}


class PromptCatalog:
    """Словарь онтологии и кодов мер для подстановки в шаблон extract-v2."""

    entity_types_doc: str  # блок «Типы сущностей»
    predicates_doc: str  # блок «Предикаты»
    statuses_doc: str  # блок «Статусы»
    control_codes: list[str]  # ["ctl:MFA", ...]

    def __init__(
        self,
        entity_types_doc: str,
        predicates_doc: str,
        statuses_doc: str,
        control_codes: list[str],
    ) -> None:
        self.entity_types_doc = entity_types_doc
        self.predicates_doc = predicates_doc
        self.statuses_doc = statuses_doc
        self.control_codes = control_codes


@lru_cache(maxsize=1)
def prompt_catalog(
    ontology_path: Path = ONTOLOGY_PATH,
    rules_path: Path = RULES_PATH,
) -> PromptCatalog:
    """Собрать словарь для extract-v2 из core.ttl и fstec17-core.yaml (кэшируется)."""
    g = Graph()
    g.parse(str(ontology_path), format="turtle")

    # Типы сущностей
    entity_lines: list[str] = []
    for name in _ENTITY_TYPE_IRI_NAMES:
        iri = URIRef(f"{_SEC}{name}")
        label = str(g.value(iri, RDFS.label) or name)
        comment = str(g.value(iri, RDFS.comment) or "")
        entity_lines.append(f"- {name} ({label}): {comment}" if comment else f"- {name} ({label})")
    entity_types_doc = "\n".join(entity_lines)

    # Предикаты с доменом, диапазоном и описанием
    predicate_lines: list[str] = []
    for local in _PREDICATE_IRIS:
        iri = URIRef(f"{_SEC}{local}")
        label = str(g.value(iri, RDFS.label) or local)
        comment = str(g.value(iri, RDFS.comment) or "")
        domain_iri = g.value(iri, URIRef("http://www.w3.org/2000/01/rdf-schema#domain"))
        range_iri = g.value(iri, URIRef("http://www.w3.org/2000/01/rdf-schema#range"))
        domain_name = str(domain_iri).split("#")[-1] if domain_iri else "?"
        range_name = str(range_iri).split("#")[-1] if range_iri else "?"
        line = f"- {local} ({label}): {comment} [домен: {domain_name} → диапазон: {range_name}]"
        predicate_lines.append(line)
    predicates_doc = "\n".join(predicate_lines)

    # Статусы
    status_lines = [f"- {k}: {v}" for k, v in _STATUS_DEFINITIONS.items()]
    statuses_doc = "\n".join(status_lines)

    # Коды мер из каталога правил
    catalog = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    control_codes: list[str] = []
    seen: set[str] = set()
    for rule in catalog.get("rules", []):
        require = rule.get("require") or {}
        code = require.get("control")
        if code and code not in seen:
            seen.add(code)
            control_codes.append(code)

    return PromptCatalog(
        entity_types_doc=entity_types_doc,
        predicates_doc=predicates_doc,
        statuses_doc=statuses_doc,
        control_codes=control_codes,
    )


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
    catalog = prompt_catalog()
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
            entity_types_doc=catalog.entity_types_doc,
            predicates_doc=catalog.predicates_doc,
            statuses_doc=catalog.statuses_doc,
            control_codes=catalog.control_codes,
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
        try:
            response = llm.json(system=system, user=prompt, schema=schema, request_id=chunk.id)
        except LLMResponseError as exc:
            # Битый/обрезанный JSON — повтор с указанием ошибки, затем отказ.
            errors = [f"ответ не является корректным JSON: {exc.reason}"]
            continue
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
