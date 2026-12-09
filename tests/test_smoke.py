"""Дымовой тест: контракты репозитория целы, окружение соответствует pyproject."""

import json
import tomllib
from pathlib import Path

import jsonschema
import yaml
from rdflib import Graph


def test_python_version_floor(root: Path) -> None:
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))

    assert pyproject["project"]["requires-python"] == ">=3.11"


def test_json_schemas_parse(root: Path) -> None:
    for path in sorted((root / "schemas").glob("*.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert schema["$schema"].startswith("https://json-schema.org/")


def test_rules_match_meta_schema(root: Path) -> None:
    meta = yaml.safe_load((root / "rules" / "_schema.yaml").read_text(encoding="utf-8"))
    rules = yaml.safe_load((root / "rules" / "fstec17-core.yaml").read_text(encoding="utf-8"))

    jsonschema.validate(instance=rules, schema=meta)


def test_ontology_parses(root: Path) -> None:
    core = Graph().parse(root / "ontology" / "core.ttl", format="turtle")
    shapes = Graph().parse(root / "ontology" / "shapes.ttl", format="turtle")

    assert len(core) >= 200
    assert len(shapes) >= 100
