"""Сценарий → манифест, документы и чанки. Смысл текста не интерпретируется."""

from __future__ import annotations

import bisect
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import jsonschema
import yaml
from pydantic import ValidationError

from agent.models import Chunk, Document, DocumentSpec, Manifest

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_SCHEMA = ROOT / "schemas" / "scenario.schema.json"
NOISE_MANIFEST = "manifest.yaml"

_MARKDOWN = {".md", ".markdown"}
_PLAIN = {".txt", ".log", ""}
_DELIMITED = {".csv"}
_DOCX = {".docx"}
_SENTENCE_END = re.compile(r"(?<=[.!?;:])\s+")


class IngestError(Exception):
    """Документ не прочитан или манифест некорректен."""

    def __init__(self, path: str | Path, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = str(path)
        self.reason = reason


@dataclass(frozen=True)
class IngestResult:
    manifest: Manifest
    documents: list[Document] = field(default_factory=list)
    chunks: list[Chunk] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    noise_dir: Path | None = None


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "document"


def doc_id_for(path: str) -> str:
    """ID документа из имени файла: `docs/registry.md` → `doc:registry`."""
    return f"doc:{_slug(Path(path).stem)}"


def load_manifest(scenario_dir: Path) -> Manifest:
    """Прочитать `manifest.yaml` и провалидировать по JSON-схеме."""
    path = scenario_dir / "manifest.yaml"
    if not path.is_file():
        raise IngestError(path, "манифест не найден")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise IngestError(path, f"не разобран YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise IngestError(path, "ожидался объект с полями манифеста")

    schema = json.loads(SCENARIO_SCHEMA.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(instance=data, schema=schema)
    except jsonschema.ValidationError as exc:
        raise IngestError(path, f"не соответствует схеме: {exc.message}") from exc

    try:
        return Manifest.model_validate(data)
    except ValidationError as exc:
        raise IngestError(path, f"не соответствует модели: {exc.errors()[0]['msg']}") from exc


def default_noise_dir(scenario_dir: Path) -> Path | None:
    """Общий каталог шума рядом с каталогом сценариев: `data/scenarios/S1` → `data/noise`."""
    candidate = Path(scenario_dir).parent.parent / "noise"
    return candidate if candidate.is_dir() else None


def _document_validator() -> jsonschema.Draft202012Validator:
    """Валидатор одного документа: `$defs/document` схемы сценария."""
    root = json.loads(SCENARIO_SCHEMA.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator({"$ref": "#/$defs/document", "$defs": root["$defs"]})


def load_noise_manifest(noise_dir: Path) -> list[DocumentSpec]:
    """Прочитать манифест общего каталога шума: только документы `kind: noise`."""
    path = Path(noise_dir) / NOISE_MANIFEST
    if not path.is_file():
        raise IngestError(path, "манифест шума не найден")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise IngestError(path, f"не разобран YAML: {exc}") from exc
    if not isinstance(data, dict) or set(data) != {"documents"}:
        raise IngestError(path, "ожидался объект с единственным полем documents")
    items = data["documents"]
    if not isinstance(items, list) or not items:
        raise IngestError(path, "documents должен быть непустым списком")

    validator = _document_validator()
    specs: list[DocumentSpec] = []
    for item in items:
        errors = sorted(validator.iter_errors(item), key=lambda error: list(error.path))
        if errors:
            raise IngestError(path, f"документ шума не соответствует схеме: {errors[0].message}")
        spec = DocumentSpec.model_validate(item)
        if spec.kind != "noise":
            raise IngestError(path, f"{spec.path}: в каталоге шума допустим только kind: noise")
        specs.append(spec)
    return specs


def _reject_duplicate_documents(scenario_dir: Path, specs: list[DocumentSpec]) -> None:
    """Один ID документа — один файл: иначе чанки двух документов неразличимы."""
    seen: dict[str, str] = {}
    for spec in specs:
        doc_id = doc_id_for(spec.path)
        known = seen.get(doc_id)
        if known is not None:
            raise IngestError(
                scenario_dir, f"документ {doc_id} объявлен дважды: {known} и {spec.path}"
            )
        seen[doc_id] = spec.path


def _read_csv(path: Path) -> str:
    import csv

    with path.open(encoding="utf-8", newline="") as handle:
        rows = [" | ".join(cell.strip() for cell in row) for row in csv.reader(handle)]
    return "\n".join(rows)


def _read_docx(path: Path) -> str:
    try:
        from docx import Document as DocxDocument
    except ImportError as exc:  # pragma: no cover — зависимость объявлена в pyproject
        raise IngestError(path, "python-docx не установлен") from exc
    try:
        parsed = DocxDocument(str(path))
    except Exception as exc:  # noqa: BLE001 — битый файл
        raise IngestError(path, f"docx не разобран: {exc}") from exc
    return "\n".join(paragraph.text for paragraph in parsed.paragraphs)


def load_document(scenario_dir: Path, spec: DocumentSpec) -> Document:
    """Прочитать документ сценария в `Document`."""
    path = scenario_dir / spec.path
    if not path.is_file():
        raise IngestError(path, "файл из манифеста не найден")

    suffix = path.suffix.lower()
    try:
        if suffix in _MARKDOWN or suffix in _PLAIN:
            text = path.read_text(encoding="utf-8")
        elif suffix in _DELIMITED:
            text = _read_csv(path)
        elif suffix in _DOCX:
            text = _read_docx(path)
        else:
            raise IngestError(path, f"расширение {suffix or '<нет>'} не поддерживается")
    except UnicodeDecodeError as exc:
        raise IngestError(path, f"не UTF-8: {exc}") from exc
    except OSError as exc:
        raise IngestError(path, f"не прочитан: {exc}") from exc

    return Document(
        id=doc_id_for(spec.path),
        path=spec.path,
        kind=spec.kind,
        date=spec.date,
        text=text,
        meta={},
    )


def _breakpoints(text: str) -> tuple[list[int], list[int]]:
    """Границы разрыва: сначала концы предложений и строк, затем концы слов."""
    primary = {match.end() for match in _SENTENCE_END.finditer(text)}
    primary.update(index + 1 for index, char in enumerate(text) if char == "\n")
    secondary = {index + 1 for index, char in enumerate(text) if char.isspace()}
    return sorted(primary), sorted(secondary)


def _largest_at_most(points: list[int], low: int, high: int) -> int | None:
    """Наибольшая точка в интервале (low, high]; `None`, если такой нет."""
    index = bisect.bisect_right(points, high) - 1
    if index < 0 or points[index] <= low:
        return None
    return points[index]


def chunk_document(doc: Document, *, max_chars: int = 1800) -> list[Chunk]:
    """Разбить документ на непрерывные чанки не длиннее `max_chars`."""
    if max_chars < 1:
        raise ValueError(f"max_chars должен быть положительным, получено {max_chars}")
    text = doc.text
    if not text.strip():
        return []

    primary, secondary = _breakpoints(text)
    cuts: list[int] = []
    cursor = 0
    total = len(text)
    while cursor < total:
        limit = min(cursor + max_chars, total)
        if limit == total:
            cuts.append(total)
            break
        cut = (
            _largest_at_most(primary, cursor, limit)
            or _largest_at_most(secondary, cursor, limit)
            or limit
        )
        cuts.append(cut)
        cursor = cut

    chunks: list[Chunk] = []
    previous = 0
    for index, cut in enumerate(cuts):
        chunks.append(
            Chunk(
                id=f"{doc.id}#c{index:02d}",
                doc_id=doc.id,
                text=text[previous:cut],
                span=(previous, cut),
            )
        )
        previous = cut
    return chunks


def ingest_scenario(scenario_dir: Path, *, noise_dir: Path | None = None) -> IngestResult:
    """Прочитать сценарий целиком: манифест, общий шум, документы, чанки."""
    directory = Path(scenario_dir)
    manifest = load_manifest(directory)
    noise = Path(noise_dir) if noise_dir is not None else default_noise_dir(directory)

    plan: list[tuple[Path, DocumentSpec]] = [(directory, spec) for spec in manifest.documents]
    if noise is not None:
        plan.extend((noise, spec) for spec in load_noise_manifest(noise))
    _reject_duplicate_documents(directory, [spec for _, spec in plan])

    documents: list[Document] = []
    chunks: list[Chunk] = []
    warnings: list[str] = []

    for root, spec in plan:
        doc = load_document(root, spec)
        documents.append(doc)
        doc_chunks = chunk_document(doc)
        if not doc_chunks:
            warnings.append(f"empty_document:{doc.id}")
        chunks.extend(doc_chunks)

    return IngestResult(
        manifest=manifest,
        documents=documents,
        chunks=chunks,
        warnings=warnings,
        noise_dir=noise,
    )


__all__ = [
    "IngestError",
    "IngestResult",
    "chunk_document",
    "default_noise_dir",
    "doc_id_for",
    "ingest_scenario",
    "load_document",
    "load_manifest",
    "load_noise_manifest",
]
