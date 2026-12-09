"""Компиляция YAML-каталога правил в SPARQL."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import jsonschema
import yaml
from pydantic import BaseModel, ConfigDict, Field

AssetType = Literal["Host", "Service", "Application", "Database", "Account", "NetworkDevice"]
Severity = Literal["critical", "high", "medium", "low", "info"]
FindingType = Literal[
    "missing_control",
    "unconfirmed_control",
    "failed_control",
    "contradiction",
    "data_gap",
    "orphan_asset",
]
Privilege = Literal["admin", "user", "service"]
DataCategory = Literal["cat:PDn", "cat:KII", "cat:ST"]

_SCHEMA_PATH = Path(__file__).parent / "_schema.yaml"

PREFIX_HEADER = """\
PREFIX sec: <https://uniit.ru/ontology/sec#>
PREFIX ctl: <https://uniit.ru/ontology/ctl#>
PREFIX cat: <https://uniit.ru/ontology/cat#>
PREFIX zone: <https://uniit.ru/ontology/zone#>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
"""


class RuleSchemaError(Exception):
    """Нарушение мета-схемы либо несогласованный каталог."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Selector(_Strict):
    all: list[Selector] = Field(default_factory=list)
    any: list[Selector] = Field(default_factory=list)
    not_: Selector | None = Field(default=None, alias="not")
    asset_in_zone: list[str] = Field(default_factory=list, alias="asset.inZone")
    asset_processes: list[DataCategory] = Field(default_factory=list, alias="asset.processes")
    asset_has_privilege: list[Privilege] = Field(default_factory=list, alias="asset.hasPrivilege")


class Scope(_Strict):
    asset_types: list[AssetType] = Field(default_factory=list)


class Require(_Strict):
    control: str = Field(pattern=r"^ctl:[A-Za-z]+$")
    status: list[Literal["planned", "implemented", "failed", "unconfirmed"]] = Field(
        default_factory=list
    )
    evidence: Literal["required", "optional", "forbidden"] = "required"


class FindingSpec(_Strict):
    severity: Severity
    type: FindingType


class CheckSpec(_Strict):
    function: Literal["unconfirmed", "contradiction", "unclassified", "orphan"]


class Rule(_Strict):
    id: str = Field(pattern=r"^[A-Z][A-Za-z0-9.-]*$")
    kind: Literal["control", "meta"]
    description: str = Field(min_length=10)
    ref: str | None = None
    rationale: str | None = None
    scope: Scope | None = None
    when: Selector | None = None
    require: Require | None = None
    on_fail: FindingSpec | None = None
    on_partial: FindingSpec | None = None
    check: CheckSpec | None = None


class RuleFile(_Strict):
    version: Literal[1]
    rules: list[Rule] = Field(min_length=1)


@dataclass(frozen=True)
class CompiledRule:
    id: str
    kind: Literal["control", "meta"]
    sparql: str
    rule: Rule


def _schema() -> dict:
    return yaml.safe_load(_SCHEMA_PATH.read_text(encoding="utf-8"))


def _validate(data: dict) -> None:
    try:
        jsonschema.validate(instance=data, schema=_schema())
    except jsonschema.ValidationError as exc:
        raise RuleSchemaError(f"каталог не соответствует _schema.yaml: {exc.message}") from exc


def load_rules(path: Path = Path("rules/fstec17-core.yaml")) -> RuleFile:
    """Загрузить и провалидировать каталог правил."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuleSchemaError(f"{path}: ожидался объект с полями version/rules")
    _validate(data)
    return RuleFile.model_validate(data)


def _values(items: list[str]) -> str:
    return " ".join(items)


def _compile_selector(selector: Selector, asset: str, counter: itertools.count[int]) -> list[str]:
    parts: list[str] = []
    for child in selector.all:
        parts.extend(_compile_selector(child, asset, counter))
    if selector.any:
        branches = [
            "{\n" + "\n".join(_compile_selector(child, asset, counter)) + "\n}"
            for child in selector.any
        ]
        parts.append(" UNION ".join(branches))
    if selector.not_ is not None:
        inner = "\n".join(_compile_selector(selector.not_, asset, counter))
        parts.append(f"FILTER NOT EXISTS {{\n{inner}\n}}")
    if selector.asset_in_zone:
        var = f"?zone_{next(counter)}"
        parts.append(
            f"{asset} sec:inZone {var} .\nVALUES {var} {{ {_values(selector.asset_in_zone)} }}"
        )
    if selector.asset_processes:
        var = f"?proc_{next(counter)}"
        parts.append(
            f"{asset} sec:processes {var} .\nVALUES {var} {{ {_values(selector.asset_processes)} }}"
        )
    if selector.asset_has_privilege:
        var = f"?priv_{next(counter)}"
        literals = " ".join(f'"{level}"' for level in selector.asset_has_privilege)
        parts.append(f"{asset} sec:hasPrivilege {var} .\nVALUES {var} {{ {literals} }}")
    return parts


def compile_rule(rule: Rule) -> CompiledRule:
    """Скомпилировать одно правило в SPARQL `SELECT`."""
    if rule.kind == "meta":
        # Логику выполняет U-16; здесь валидный no-op запрос-заглушка.
        return CompiledRule(
            rule.id, "meta", "SELECT ?asset WHERE { ?asset ?p ?o . FILTER(false) }", rule
        )

    if rule.require is None:
        raise RuleSchemaError(f"{rule.id}: control-правило без require")

    counter = itertools.count(0)
    asset = "?asset"
    body: list[str] = []
    types = rule.scope.asset_types if rule.scope else []
    if types:
        body.append(
            f"{asset} a ?type_ .\nVALUES ?type_ {{ {_values([f'sec:{t}' for t in types])} }}"
        )
    else:
        body.append(f"{asset} a ?type_ .")
    if rule.when is not None:
        body.extend(_compile_selector(rule.when, asset, counter))

    body.append(
        "OPTIONAL {\n"
        f"    ?ci a sec:ControlImplementation ;\n"
        f"        sec:instanceOf {rule.require.control} ;\n"
        f"        sec:protects {asset} .\n"
        "    OPTIONAL { ?ci sec:status ?status }\n"
        "    OPTIONAL { ?ci sec:evidencedBy ?evidence }\n"
        "}"
    )

    sparql = "SELECT ?asset ?ci ?status ?evidence WHERE {\n" + "\n".join(body) + "\n}"
    return CompiledRule(rule.id, "control", PREFIX_HEADER + sparql, rule)


def compile_file(path: Path) -> list[CompiledRule]:
    """Загрузить каталог и скомпилировать все правила."""
    return [compile_rule(rule) for rule in load_rules(path).rules]


__all__ = [
    "CompiledRule",
    "Rule",
    "RuleFile",
    "RuleSchemaError",
    "compile_file",
    "compile_rule",
    "load_rules",
]
