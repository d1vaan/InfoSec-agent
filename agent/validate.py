"""SHACL-прогон графа и карантин нарушителей (U-10).

Отчёт валидации — вход для оценки: узел с `sh:Violation` выпадает из графа
вместе со связями, `sh:Warning` остаётся как риск качества данных.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pyshacl import validate as shacl_validate
from rdflib import RDF, Graph, URIRef
from rdflib import Literal as RdfLiteral
from rdflib.namespace import RDFS, SH, XSD

from agent.store import NAMESPACES, GraphStore, StoreError, compact_iri, expand_iri, open_store

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SHAPES = ROOT / "ontology" / "shapes.ttl"
DEFAULT_ONTOLOGY = ROOT / "ontology" / "core.ttl"

SEC = NAMESPACES["sec"]

Severity = Literal["Violation", "Warning"]

# Наша онтология использует только два уровня; `sh:Info` считаем предупреждением,
# чтобы новые формы не роняли контракт отчёта.
_SEVERITY: dict[str, Severity] = {
    str(SH.Violation): "Violation",
    str(SH.Warning): "Warning",
    str(SH.Info): "Warning",
}


class ValidateError(Exception):
    """Не удалось загрузить формы или онтологию."""


class Violation(BaseModel):
    """Одно нарушение SHACL в терминах отчёта."""

    model_config = ConfigDict(extra="forbid")

    focus_node: str
    path: str | None = None
    message: str
    severity: Severity


class ValidationReport(BaseModel):
    """Результат прогона: что нарушено и кого изолировать."""

    model_config = ConfigDict(extra="forbid")

    conforms: bool
    violations: list[Violation] = Field(default_factory=list)
    warnings: list[Violation] = Field(default_factory=list)
    quarantined: list[str] = Field(default_factory=list)


def _graph_of(store: GraphStore) -> Graph:
    """Снимок хранилища в `rdflib.Graph`; любой бэкенд отдаёт один и тот же TTL."""
    ttl = store.serialize()
    graph = Graph()
    if ttl.strip():
        graph.parse(data=ttl, format="turtle")
    _untag_strings(graph)
    return graph


def _untag_strings(graph: Graph) -> None:
    """Снимает явный `^^xsd:string`: в RDF 1.1 это тот же литерал, что простой.

    Oxigraph при сериализации пишет тип явно, memory — нет. `sh:in` в pyshacl
    сравнивает литералы с учётом дататипа и на `"implemented"^^xsd:string`
    не находит совпадения, поэтому снимок приводится к одному виду.
    """
    for subject, predicate, obj in list(graph):
        if isinstance(obj, RdfLiteral) and obj.datatype == XSD.string and not obj.language:
            graph.remove((subject, predicate, obj))
            graph.add((subject, predicate, RdfLiteral(str(obj))))


def _add_ontology_types(data: Graph, ontology: Graph) -> None:
    """Достроить типы узлов данными онтологии: только классы, без `domain`/`range`.

    Два источника типа узла. Первый — сам узел объявлен в `core.ttl`
    (`ctl:MFA a sec:Control`): такой тип в графе не записан, но `sh:class`
    ищет его именно в данных. Второй — `rdfs:subClassOf`: без надклассов
    `sh:targetClass sec:Asset` не видит ни одного `sec:Database`.

    `rdfs:domain`/`rdfs:range` из онтологии типы не достраивают: иначе объект
    `sec:implements` (range `sec:Requirement`) становится требованием, и форма
    требует у актива `sec:code`.
    """
    nodes = set(data.subjects()) | set(data.objects(None, None))
    for node in nodes:
        for cls in ontology.objects(node, RDF.type):
            data.add((node, RDF.type, cls))

    parents: dict[URIRef, set[URIRef]] = {}
    for child, parent in ontology.subject_objects(RDFS.subClassOf):
        if isinstance(child, URIRef) and isinstance(parent, URIRef):
            parents.setdefault(child, set()).add(parent)

    def closure(cls: URIRef) -> set[URIRef]:
        seen: set[URIRef] = set()
        stack = [cls]
        while stack:
            for parent in parents.get(stack.pop(), ()):
                if parent not in seen:
                    seen.add(parent)
                    stack.append(parent)
        return seen

    for node, cls in list(data.subject_objects(RDF.type)):
        for parent in closure(cls):
            data.add((node, RDF.type, parent))


def _load(path: Path, what: str) -> Graph:
    if not path.exists():
        raise ValidateError(f"нет файла {what}: {path}")
    try:
        return Graph().parse(path, format="turtle")
    except Exception as exc:  # noqa: BLE001 — любая ошибка разбора Turtle
        raise ValidateError(f"не разобрался {what} {path}: {exc}") from exc


def _node(value: str) -> URIRef:
    try:
        return expand_iri(value)
    except StoreError:
        return URIRef(value)


def _parse(results: Graph) -> tuple[list[Violation], list[Violation]]:
    violations: list[Violation] = []
    warnings: list[Violation] = []
    for result in results.subjects(RDF.type, SH.ValidationResult):
        focus = results.value(result, SH.focusNode)
        path = results.value(result, SH.resultPath)
        severity = results.value(result, SH.resultSeverity)
        messages = [str(item) for item in results.objects(result, SH.resultMessage)]
        item = Violation(
            focus_node=compact_iri(str(focus)) if focus is not None else "",
            path=compact_iri(str(path)) if path is not None else None,
            message="; ".join(sorted(messages)),
            severity=_SEVERITY.get(str(severity), "Warning"),
        )
        (violations if item.severity == "Violation" else warnings).append(item)

    key = lambda item: (item.focus_node, item.path or "", item.message)  # noqa: E731
    return sorted(violations, key=key), sorted(warnings, key=key)


def validate(
    store: GraphStore,
    shapes: Path = DEFAULT_SHAPES,
    *,
    ontology: Path = DEFAULT_ONTOLOGY,
    inference: str | None = None,
) -> ValidationReport:
    """Прогнать формы по графу и вернуть нарушения с карантинным списком."""
    data = _graph_of(store)
    shapes_graph = _load(Path(shapes), "формы")
    ontology_graph = _load(Path(ontology), "онтологию")

    # Без `rdfs:subClassOf` из core.ttl `sh:targetClass sec:Asset` не видит ни
    # одного `sec:Database`, поэтому надклассы проставляются явно. Встроенный
    # вывод pyshacl (`inference="rdfs"`) сюда не годится: он тянет за собой
    # `domain`/`range` и перетипизирует узлы (ADR-0012).
    _add_ontology_types(data, ontology_graph)
    _, results, _ = shacl_validate(
        data,
        shacl_graph=shapes_graph,
        ont_graph=ontology_graph,
        inference=inference,
        allow_warnings=True,
    )
    violations, warnings = _parse(results)
    quarantined = sorted({item.focus_node for item in violations})

    return ValidationReport(
        conforms=not violations,
        violations=violations,
        warnings=warnings,
        quarantined=quarantined,
    )


def apply_quarantine(store: GraphStore, report: ValidationReport) -> GraphStore:
    """Копия графа без карантинных узлов, их связей и утверждений о них."""
    graph = _graph_of(store)
    doomed = {_node(node) for node in report.quarantined}

    for subject, predicate, obj in list(graph):
        if subject in doomed or obj in doomed:
            graph.remove((subject, predicate, obj))

    # Утверждение без субъекта или объекта — половина записи; оставлять её
    # значит получить в графе висячую ссылку, которую не объяснить читателю.
    for statement in list(graph.subjects(RDF.type, SEC.Statement)):
        if (statement, RDF.subject, None) not in graph or (
            statement,
            RDF.object,
            None,
        ) not in graph:
            for triple in list(graph.triples((statement, None, None))):
                graph.remove(triple)

    clean = open_store(backend="memory")
    clean.load(graph.serialize(format="turtle"))
    return clean


__all__ = [
    "DEFAULT_ONTOLOGY",
    "DEFAULT_SHAPES",
    "ValidateError",
    "ValidationReport",
    "Violation",
    "apply_quarantine",
    "validate",
]
