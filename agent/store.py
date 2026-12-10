"""Доступ к RDF-хранилищу. Не знает про домен."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable, Iterator
from typing import Literal, Protocol

from rdflib import Graph, Namespace, URIRef
from rdflib import Literal as RDFLiteral
from rdflib.namespace import OWL, RDF, RDFS, XSD

logger = logging.getLogger(__name__)

Triple = tuple[str, str, str]

# Пространства имён онтологии. Совпадают с префиксами ontology/core.ttl.
NAMESPACES: dict[str, Namespace] = {
    "sec": Namespace("https://uniit.ru/ontology/sec#"),
    "ctl": Namespace("https://uniit.ru/ontology/ctl#"),
    "cat": Namespace("https://uniit.ru/ontology/cat#"),
    "zone": Namespace("https://uniit.ru/ontology/zone#"),
    "fstec": Namespace("https://uniit.ru/reg/fstec17/"),
    "iso": Namespace("https://uniit.ru/reg/iso27001-2022/"),
    "rdf": Namespace(str(RDF)),
    "rdfs": Namespace(str(RDFS)),
    "owl": Namespace(str(OWL)),
    "xsd": Namespace(str(XSD)),
}

# Префиксы идентификаторов сущностей (asset:, doc:, stmt: …). Свой базовый IRI.
ID_BASE = "https://uniit.ru/id/"
ID_PREFIXES = frozenset(
    {"asset", "zone", "cat", "ctl", "req", "ci", "ev", "doc", "fnd", "stmt", "sys"}
)


class StoreError(Exception):
    """Некорректная тройка либо недоступный бэкенд."""


def _is_iri_text(value: str) -> bool:
    """Пробел и управляющие символы недопустимы в IRI; такой текст — литерал."""
    return not any(char.isspace() or not char.isprintable() for char in value)


def expand_iri(value: str) -> URIRef:
    """Развернуть prefixed-name или полный IRI в `URIRef`."""
    if not _is_iri_text(value):
        raise StoreError(f"в IRI недопустимы пробелы: {value!r}")
    prefix, sep, rest = value.partition(":")
    if sep and prefix in NAMESPACES:
        return URIRef(f"{NAMESPACES[prefix]}{rest}")
    if sep and prefix in ID_PREFIXES:
        return URIRef(f"{ID_BASE}{prefix}/{rest}")
    if value.startswith(("http://", "https://", "urn:")):
        return URIRef(value)
    raise StoreError(f"не удалось развернуть IRI: {value!r}")


def compact_iri(value: str) -> str:
    """Обратное к `expand_iri`: полный IRI → prefixed-name, если он известен."""
    for prefix, namespace in NAMESPACES.items():
        base = str(namespace)
        if value.startswith(base):
            return f"{prefix}:{value[len(base) :]}"
    if value.startswith(ID_BASE):
        prefix, _, local = value[len(ID_BASE) :].partition("/")
        if prefix in ID_PREFIXES and local:
            return f"{prefix}:{local}"
    return value


def _n3(term: object) -> str:
    """Терм для канонического хэша: `xsd:string` и простой литерал — одно и то же."""
    if isinstance(term, RDFLiteral) and term.language is None and term.datatype == XSD.string:
        return RDFLiteral(str(term)).n3()
    return term.n3()


def _object(value: str) -> URIRef | RDFLiteral:
    """Объект: IRI, если разворачивается, иначе строковый литерал."""
    if not _is_iri_text(value):
        return RDFLiteral(value)
    prefix, _, _ = value.partition(":")
    if (
        value.startswith(("http://", "https://", "urn:"))
        or prefix in NAMESPACES
        or (prefix in ID_PREFIXES)
    ):
        return expand_iri(value)
    return RDFLiteral(value)


class GraphStore(Protocol):
    def add(self, triples: Iterable[Triple]) -> None: ...
    def load(self, ttl: str) -> None: ...
    def query(self, sparql: str) -> list[dict[str, str]]: ...
    def triples(self) -> Iterator[Triple]: ...
    def serialize(self) -> str: ...
    def canonical_hash(self) -> str: ...
    def __len__(self) -> int: ...


class RdflibStore:
    """Обёртка над `rdflib.Graph`; бэкенд — память или Oxigraph."""

    def __init__(self, store: str = "default") -> None:
        self._store_name = store
        self._graph = Graph(store=store)
        for prefix, namespace in NAMESPACES.items():
            self._graph.bind(prefix, namespace)

    def add(self, triples: Iterable[Triple]) -> None:
        for subject, predicate, obj in triples:
            self._graph.add((expand_iri(subject), expand_iri(predicate), _object(obj)))

    def load(self, ttl: str) -> None:
        self._graph.parse(data=ttl, format="turtle")

    def query(self, sparql: str) -> list[dict[str, str]]:
        result = self._graph.query(sparql, initNs=NAMESPACES)
        rows: list[dict[str, str]] = []
        for row in result:
            record: dict[str, str] = {}
            for var in result.vars:
                value = row[var]
                if value is not None:
                    record[str(var)] = str(value)
            rows.append(record)
        return rows

    def triples(self) -> Iterator[Triple]:
        for subject, predicate, obj in sorted(self._graph, key=_sort_key):
            yield str(subject), str(predicate), str(obj)

    def serialize(self) -> str:
        return self._graph.serialize(format="turtle")

    def canonical_hash(self) -> str:
        lines = sorted(f"{s.n3()} {p.n3()} {_n3(o)} ." for s, p, o in self._graph)
        return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()

    def __len__(self) -> int:
        return len(self._graph)


def _sort_key(triple: tuple[URIRef, URIRef, object]) -> tuple[str, str, str]:
    return (str(triple[0]), str(triple[1]), str(triple[2]))


def open_store(*, backend: Literal["auto", "oxigraph", "memory"] = "auto") -> GraphStore:
    """Открыть хранилище; `auto` деградирует до памяти без Oxigraph."""
    if backend == "memory":
        return RdflibStore("default")
    if backend == "oxigraph":
        return _open_oxigraph(strict=True)
    return _open_oxigraph(strict=False)


def _open_oxigraph(*, strict: bool) -> GraphStore:
    try:
        import oxrdflib  # noqa: F401  — регистрирует store-плагин "Oxigraph"

        store = RdflibStore("Oxigraph")
        # Проверка работоспособности: пустой запрос к живому хранилищу.
        store.query("SELECT ?s WHERE { ?s ?p ?o } LIMIT 0")
        return store
    except Exception as exc:  # noqa: BLE001 — деградация по любой причине
        if strict:
            raise StoreError(f"Oxigraph недоступен: {exc}") from exc
        logger.warning("Oxigraph недоступен, используется память: %s", exc)
        return RdflibStore("default")


__all__ = [
    "GraphStore",
    "RdflibStore",
    "StoreError",
    "Triple",
    "compact_iri",
    "expand_iri",
    "open_store",
]
