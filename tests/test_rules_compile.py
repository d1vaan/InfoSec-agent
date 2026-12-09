"""Контракт U-11: YAML → валидный SPARQL, четыре случая из docs/04."""

from __future__ import annotations

from pathlib import Path

import pytest
from rdflib.plugins.sparql import prepareQuery

from agent.store import open_store
from rules.compile import (
    RuleSchemaError,
    compile_file,
    compile_rule,
    load_rules,
)

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "rules" / "fstec17-core.yaml"


def _base_rule(**overrides) -> dict:
    data = {
        "id": "TEST-1",
        "kind": "control",
        "description": "Тестовое правило достаточной длины",
        "scope": {"asset_types": ["Database"]},
        "when": {"all": [{"asset.inZone": ["zone:dmz"]}]},
        "require": {"control": "ctl:MFA", "status": ["implemented"], "evidence": "required"},
        "on_fail": {"severity": "high", "type": "missing_control"},
    }
    data.update(overrides)
    return data


def _rule(**overrides):
    from rules.compile import Rule

    return Rule.model_validate(_base_rule(**overrides))


def _seed(store, *, ci: list[tuple[str, str, str]]) -> None:
    store.add(
        [
            ("asset:db1", "rdf:type", "sec:Database"),
            ("asset:db1", "sec:inZone", "zone:dmz"),
            ("asset:db1", "sec:processes", "cat:PDn"),
            *ci,
        ]
    )


def _ci(name: str, status: str = "implemented", evidence: str | None = None):
    triples = [
        (name, "rdf:type", "sec:ControlImplementation"),
        (name, "sec:instanceOf", "ctl:MFA"),
        (name, "sec:protects", "asset:db1"),
        (name, "sec:status", status),
    ]
    if evidence:
        triples.append((name, "sec:evidencedBy", evidence))
    return triples


def test_empty_selector_matches_all_of_scope() -> None:
    rule = _rule(when=None)
    compiled = compile_rule(rule)
    store = open_store(backend="memory")
    store.add([("asset:db1", "rdf:type", "sec:Database")])

    rows = store.query(compiled.sparql)

    assert len(rows) == 1


def test_absent_asset_gives_no_rows() -> None:
    compiled = compile_rule(_rule())
    store = open_store(backend="memory")

    assert store.query(compiled.sparql) == []


def test_multiple_implementations_give_multiple_rows() -> None:
    compiled = compile_rule(_rule())
    store = open_store(backend="memory")
    _seed(
        store,
        ci=[
            *_ci("ci:mfa-db1-01"),
            *_ci("ci:mfa-db1-02"),
        ],
    )

    rows = store.query(compiled.sparql)

    assert len(rows) == 2
    assert all("status" in row for row in rows)


def test_evidence_bound_for_ambiguous() -> None:
    compiled = compile_rule(_rule())
    store = open_store(backend="memory")
    _seed(store, ci=[*_ci("ci:mfa-db1-01", evidence="ev:policy-01")])

    rows = store.query(compiled.sparql)

    assert len(rows) == 1
    assert rows[0]["evidence"].endswith("/ev/policy-01")


def test_whole_catalog_compiles_and_runs_on_empty_graph() -> None:
    compiled = compile_file(CATALOG)
    store = open_store(backend="memory")

    assert compiled
    for rule in compiled:
        prepareQuery(rule.sparql)
        assert store.query(rule.sparql) == []


def test_no_mutation_keywords() -> None:
    for rule in compile_file(CATALOG):
        upper = rule.sparql.upper()
        assert "INSERT" not in upper
        assert "DELETE" not in upper
        assert "LOAD" not in upper


def test_catalog_ids_unique() -> None:
    ids = [rule.id for rule in compile_file(CATALOG)]

    assert len(ids) == len(set(ids))


def test_invalid_catalog_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("version: 1\nrules: []\n", encoding="utf-8")

    with pytest.raises(RuleSchemaError):
        load_rules(bad)


def test_control_without_require_rejected() -> None:
    with pytest.raises(RuleSchemaError):
        compile_rule(_rule(require=None))


def test_meta_rule_uses_template() -> None:
    meta = _rule(
        id="X-TEST",
        kind="meta",
        scope=None,
        when=None,
        require=None,
        on_fail=None,
        check={"function": "unconfirmed"},
    )

    compiled = compile_rule(meta)

    assert compiled.kind == "meta"
    prepareQuery(compiled.sparql)
