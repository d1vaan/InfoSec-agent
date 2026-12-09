"""Материализация графа: `ResolveResult` → тройки RDF и реифицированные утверждения."""

from __future__ import annotations

import hashlib
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from agent.models import Document, Entity, Manifest
from agent.resolve import ResolvedRelation, ResolveResult
from agent.store import ID_BASE, GraphStore

# Свойства онтологии, которые разрешено переносить из атрибутов ответа
# экстрактора. Остальные — догадка модели о полях, которых в онтологии нет;
# они отбрасываются с предупреждением `unknown_attribute` (ADR-0004, п. 4).
ENTITY_ATTRIBUTES = frozenset({"status", "hasPrivilege", "kind", "code", "path"})

STATEMENT_IRI_PREFIX = f"{ID_BASE}stmt/"


class MaterializeStats(BaseModel):
    """Что попало в граф за один вызов `materialize`."""

    model_config = ConfigDict(extra="forbid")

    documents: int = 0
    entities: int = 0
    statements: int = 0
    new_statements: int = 0
    triples: int = 0
    warnings: list[str] = Field(default_factory=list)


def statement_id(subject: str, predicate: str, obj: str, doc: str, quote: str) -> str:
    """ID утверждения: хэш от его содержимого, а не счётчик."""
    payload = f"{subject}|{predicate}|{obj}|{doc}|{quote}"
    return f"stmt:{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]}"


def _literal(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _statement_iri(value: str) -> str:
    return f"{STATEMENT_IRI_PREFIX}{value.removeprefix('stmt:')}"


def _existing_statements(store: GraphStore) -> set[str]:
    rows = store.query("SELECT ?stmt WHERE { ?stmt a sec:Statement }")
    return {row["stmt"] for row in rows}


def _document_triples(document: Document) -> list[tuple[str, str, str]]:
    triples: list[tuple[str, str, str]] = [
        (document.id, "rdf:type", "sec:Document"),
        (document.id, "sec:path", document.path),
        (document.id, "sec:kind", document.kind),
    ]
    if document.date is not None:
        triples.append((document.id, "sec:date", document.date.isoformat()))
    return triples


def _entity_triples(entity: Entity, warnings: list[str]) -> list[tuple[str, str, str]]:
    triples: list[tuple[str, str, str]] = [
        (entity.id, "rdf:type", f"sec:{entity.type}"),
        (entity.id, "sec:name", entity.name),
        (entity.id, "sec:confidence", entity.confidence),
    ]
    for name in sorted(entity.attributes):
        value = entity.attributes[name]
        if name in ENTITY_ATTRIBUTES:
            triples.append((entity.id, f"sec:{name}", _literal(value)))
        else:
            warnings.append(f"unknown_attribute:{entity.id}:{name}")
    return triples


def _statement_triples(relation: ResolvedRelation, recorded_at: date) -> list[tuple[str, str, str]]:
    stmt = statement_id(
        relation.subject,
        relation.predicate,
        relation.object,
        relation.source.doc,
        relation.source.quote,
    )
    return [
        (relation.subject, f"sec:{relation.predicate}", relation.object),
        (stmt, "rdf:type", "sec:Statement"),
        (stmt, "rdf:subject", relation.subject),
        (stmt, "rdf:predicate", f"sec:{relation.predicate}"),
        (stmt, "rdf:object", relation.object),
        (stmt, "sec:recordedAt", recorded_at.isoformat()),
        (stmt, "sec:assertedBy", relation.source.doc),
        (stmt, "sec:confidence", relation.confidence),
        (stmt, "sec:quote", relation.source.quote),
    ]


def materialize(
    resolved: ResolveResult,
    documents: dict[str, Document],
    manifest: Manifest,
    store: GraphStore,
    *,
    run_date: date | None = None,
) -> MaterializeStats:
    """Записать сущности, связи и утверждения с провенансом в хранилище."""
    today = run_date or date.today()
    warnings: list[str] = []
    triples: list[tuple[str, str, str]] = []
    statement_ids: set[str] = set()

    for doc_id in sorted(documents):
        triples.extend(_document_triples(documents[doc_id]))

    for entity_id in sorted(resolved.entities):
        triples.extend(_entity_triples(resolved.entities[entity_id], warnings))

    used_docs = {relation.source.doc for relation in resolved.relations}
    for doc_id in sorted(used_docs - set(documents)):
        warnings.append(f"unknown_document:{doc_id}")
        triples.append((doc_id, "rdf:type", "sec:Document"))

    ordered = sorted(
        resolved.relations,
        key=lambda item: (
            item.subject,
            item.predicate,
            item.object,
            item.source.doc,
            item.source.quote,
        ),
    )
    for relation in ordered:
        document = documents.get(relation.source.doc)
        recorded_at = document.date if document is not None and document.date else today
        triples.extend(_statement_triples(relation, recorded_at))
        statement_ids.add(
            statement_id(
                relation.subject,
                relation.predicate,
                relation.object,
                relation.source.doc,
                relation.source.quote,
            )
        )

    absent = sorted({asset.id for asset in manifest.assets} - set(resolved.entities))
    warnings.extend(f"manifest_absent:{asset_id}" for asset_id in absent)

    known_statements = _existing_statements(store)
    before = len(store)
    store.add(triples)
    new_statements = len({_statement_iri(item) for item in statement_ids} - known_statements)

    return MaterializeStats(
        documents=len(documents),
        entities=len(resolved.entities),
        statements=len(statement_ids),
        new_statements=new_statements,
        triples=len(store) - before,
        warnings=sorted(warnings),
    )


__all__ = ["ENTITY_ATTRIBUTES", "MaterializeStats", "materialize", "statement_id"]
