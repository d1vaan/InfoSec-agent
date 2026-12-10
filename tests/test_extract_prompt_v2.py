"""Контракт СП-3 (T-35): промпт extract-v2 собирается из ontology/core.ttl и fstec17-core.yaml."""

from __future__ import annotations

from pathlib import Path

import yaml

from agent.extract import PROMPT_VERSION, build_prompt, prompt_catalog
from agent.ingest import Chunk

ROOT = Path(__file__).resolve().parents[1]
RULES_PATH = ROOT / "rules" / "fstec17-core.yaml"

_PREDICATES = [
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
]
_STATUSES = ["planned", "implemented", "failed", "unconfirmed"]


def chunk() -> Chunk:
    return Chunk(
        id="doc:registry#c00",
        doc_id="doc:registry",
        text="Портал с ПДн размещён в DMZ. MFA не внедрена.",
        span=(0, 46),
    )


def test_prompt_version_is_v2() -> None:
    assert PROMPT_VERSION == "extract-v2"


def test_all_12_predicates_with_definitions_in_prompt() -> None:
    catalog = prompt_catalog()
    _, user = build_prompt(chunk())
    combined = catalog.predicates_doc + "\n" + user

    for predicate in _PREDICATES:
        assert predicate in combined, f"предикат {predicate!r} не найден в промпте"
        # Определение есть: каждая строка предиката содержит описание (не просто имя)
        line = next(
            (line for line in catalog.predicates_doc.splitlines() if f"- {predicate} " in line),
            None,
        )
        assert line is not None, f"нет строки определения для {predicate!r}"
        assert len(line) > len(predicate) + 10, (
            f"определение {predicate!r} слишком короткое: {line!r}"
        )


def test_4_statuses_and_unconfirmed_definition() -> None:
    catalog = prompt_catalog()
    _, user = build_prompt(chunk())
    combined = catalog.statuses_doc + "\n" + user

    for status in _STATUSES:
        assert status in combined, f"статус {status!r} не найден в промпте"

    # unconfirmed должен содержать смысловое определение
    unconfirmed_line = next(
        (line for line in catalog.statuses_doc.splitlines() if "unconfirmed" in line),
        None,
    )
    assert unconfirmed_line is not None
    assert (
        "доказательств" in unconfirmed_line.lower() or "не подтверждено" in unconfirmed_line.lower()
    ), f"определение unconfirmed не раскрывает смысл: {unconfirmed_line!r}"


def test_control_codes_match_catalog_require_control() -> None:
    catalog = prompt_catalog()
    _, user = build_prompt(chunk())

    # Собрать коды из правил напрямую
    rules_data = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    expected_codes: set[str] = set()
    for rule in rules_data.get("rules", []):
        code = (rule.get("require") or {}).get("control")
        if code:
            expected_codes.add(code)

    assert set(catalog.control_codes) == expected_codes, (
        f"коды мер не совпадают с каталогом:\n"
        f"  только в catalog: {set(catalog.control_codes) - expected_codes}\n"
        f"  только в yaml: {expected_codes - set(catalog.control_codes)}"
    )
    # Все коды присутствуют в тексте промпта
    for code in expected_codes:
        assert code in user, f"код меры {code!r} отсутствует в промпте"


def test_adding_control_to_catalog_changes_prompt(tmp_path: Path) -> None:
    # Скопировать каталог, добавить новый код, убедиться что промпт изменился
    import copy

    rules_data = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    new_rule = copy.deepcopy(rules_data["rules"][0])
    new_rule["id"] = "TEST-TST.99"
    new_rule["require"] = {"control": "ctl:TestControl99", "status": ["implemented"]}
    rules_data["rules"].append(new_rule)

    new_rules_path = tmp_path / "fstec17-core.yaml"
    new_rules_path.write_text(yaml.dump(rules_data, allow_unicode=True), encoding="utf-8")

    from agent.extract import ONTOLOGY_PATH

    catalog_new = prompt_catalog.__wrapped__(ONTOLOGY_PATH, new_rules_path)
    catalog_orig = prompt_catalog()

    assert "ctl:TestControl99" in catalog_new.control_codes
    assert "ctl:TestControl99" not in catalog_orig.control_codes


def test_entity_types_with_definitions_in_prompt() -> None:
    catalog = prompt_catalog()

    # 15 типов должны быть в entity_types_doc
    expected_types = [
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
    ]
    for et in expected_types:
        assert et in catalog.entity_types_doc, f"тип {et!r} отсутствует в entity_types_doc"
