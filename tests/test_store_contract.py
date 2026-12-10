"""Контракт U-08: одинаковый набор тестов для памяти и Oxigraph."""

from __future__ import annotations

import pytest

from agent.store import StoreError, compact_iri, expand_iri, open_store

BACKENDS = ["memory", "oxigraph"]


@pytest.fixture(params=BACKENDS)
def store(request: pytest.FixtureRequest):
    try:
        return open_store(backend=request.param)
    except StoreError as exc:
        pytest.skip(f"бэкенд {request.param} недоступен: {exc}")


TRIPLES = [
    ("asset:db1", "rdf:type", "sec:Database"),
    ("asset:db1", "sec:inZone", "zone:dmz"),
    ("asset:db1", "sec:processes", "cat:PDn"),
]


def test_add_and_len(store) -> None:
    store.add(TRIPLES)

    assert len(store) == 3


def test_duplicate_add_is_idempotent(store) -> None:
    store.add(TRIPLES)
    store.add(TRIPLES)

    assert len(store) == 3


def test_select_returns_rows(store) -> None:
    store.add(TRIPLES)

    rows = store.query("SELECT ?asset ?zone WHERE { ?asset sec:inZone ?zone }")

    assert len(rows) == 1
    assert rows[0]["asset"].endswith("/asset/db1")
    assert rows[0]["zone"].endswith("/zone#dmz")


def test_canonical_hash_independent_of_insertion_order() -> None:
    first = open_store(backend="memory")
    second = open_store(backend="memory")
    first.add(TRIPLES)
    second.add(list(reversed(TRIPLES)))

    assert first.canonical_hash() == second.canonical_hash()


def test_canonical_hash_changes_with_content(store) -> None:
    store.add(TRIPLES)
    before = store.canonical_hash()
    store.add([("asset:db1", "sec:inZone", "zone:lan")])

    assert store.canonical_hash() != before


def test_canonical_hash_ignores_backend_literal_typing() -> None:
    """Oxigraph пишет `"x"^^xsd:string` там, где память держит простое `"x"`;
    хэш графа от этого зависеть не должен."""
    ttl = (
        "@prefix sec: <https://uniit.ru/ontology/sec#> .\n"
        "<https://uniit.ru/id/asset/db1> sec:confidence "
        '"EXTRACTED"^^<http://www.w3.org/2001/XMLSchema#string> .\n'
    )
    plain = open_store(backend="memory")
    plain.load(
        "@prefix sec: <https://uniit.ru/ontology/sec#> .\n"
        '<https://uniit.ru/id/asset/db1> sec:confidence "EXTRACTED" .\n'
    )

    typed = open_store(backend="memory")
    typed.load(ttl)

    assert typed.canonical_hash() == plain.canonical_hash()


def test_serialize_non_empty(store) -> None:
    store.add(TRIPLES)

    ttl = store.serialize()

    assert "db1" in ttl
    assert "@prefix sec:" in ttl or "sec#Database" in ttl


def test_load_turtle_roundtrip(store) -> None:
    store.add(TRIPLES)
    ttl = store.serialize()

    fresh = open_store(backend="memory")
    fresh.load(ttl)

    assert len(fresh) == len(store)


def test_unknown_prefix_rejected(store) -> None:
    with pytest.raises(StoreError):
        store.add([("bad-subject", "sec:inZone", "zone:dmz")])


def test_triples_are_sorted(store) -> None:
    store.add(TRIPLES)

    triples = list(store.triples())

    assert triples == sorted(triples)


@pytest.mark.parametrize(
    "value", ["asset:db-01", "zone:dmz", "sec:Statement", "stmt:0123456789abcdef", "ctl:MFA"]
)
def test_compact_iri_is_inverse_of_expand_iri(value: str) -> None:
    assert compact_iri(str(expand_iri(value))) == value


def test_compact_iri_keeps_unknown_iri() -> None:
    assert compact_iri("https://example.org/x") == "https://example.org/x"


# --- пробел в значении: это литерал, а не IRI ------------------------------

QUOTE = "asset:db-pdn-01 — база клиентов, доступ по паролю"


def test_value_with_space_stays_a_literal(store) -> None:
    """Цитата начинается с `asset:` и содержит пробел — IRI из неё не выйдет."""
    store.add([("stmt:0123456789abcdef", "sec:quote", QUOTE)])

    objects = [obj for _, _, obj in store.triples()]

    assert objects == [QUOTE]


def test_subject_with_space_is_rejected(store) -> None:
    with pytest.raises(StoreError):
        store.add([("doc:policy 2025", "sec:kind", "policy")])
