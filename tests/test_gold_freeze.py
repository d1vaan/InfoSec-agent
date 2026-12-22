"""Замороженный датасет (`gold-v3`): состав зафиксирован манифестом с хэшами (T-22).

Смысл манифеста — сделать заморозку проверяемой: правка эталона после тега
должна ронять тест, а не проходить незамеченной. Поэтому здесь сверяются состав,
содержимое и заявленные объёмы.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
import yaml
from rdflib import Graph, URIRef
from rdflib.namespace import RDF

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "gold" / "manifest.yaml"
PROTOCOL = ROOT / "docs" / "12-protocol.md"
SEC = "https://uniit.ru/ontology/sec#"

RELATION_PREDICATES = {
    "inZone",
    "hosts",
    "runsOn",
    "processes",
    "instanceOf",
    "protects",
    "evidencedBy",
}


def manifest() -> dict:
    assert MANIFEST.is_file(), f"нет манифеста датасета: {MANIFEST}"
    return yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))


def dataset_files() -> set[str]:
    """Все файлы датасета: gold-граф и файлы ожидаемых находок."""
    files = {path.relative_to(ROOT).as_posix() for path in (ROOT / "data" / "gold").glob("*.ttl")}
    files |= {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "data" / "scenarios").glob("*/expected/findings.yaml")
    }
    return files


def expected_asserts() -> tuple[int, int]:
    """(положительные, запрещающие) по всем файлам ожидаемых находок."""
    positive = forbidden = 0
    for path in (ROOT / "data" / "scenarios").glob("*/expected/findings.yaml"):
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        items = payload["findings"] if isinstance(payload, dict) else payload
        for item in items:
            if item.get("forbidden"):
                forbidden += 1
            else:
                positive += 1
    return positive, forbidden


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_manifest_covers_exactly_the_dataset_files() -> None:
    listed = {item["path"] for item in manifest()["files"]}

    assert listed == dataset_files(), (
        f"не совпадает: только в манифесте {sorted(listed - dataset_files())}, "
        f"только в данных {sorted(dataset_files() - listed)}"
    )


def test_manifest_hashes_match_files() -> None:
    for item in manifest()["files"]:
        path = ROOT / item["path"]
        assert path.is_file(), f"файл датасета пропал: {item['path']}"
        assert sha256(path) == item["sha256"], (
            f"{item['path']}: содержимое изменено после заморозки — это новая версия датасета"
        )


def test_manifest_counts_match_the_graph() -> None:
    payload = manifest()
    graph = Graph()
    graph.parse(ROOT / "data" / "gold" / "S1.ttl", format="turtle")

    entities = {node for node in graph.subjects(RDF.type, None) if isinstance(node, URIRef)}
    relations = [
        triple
        for triple in graph
        if str(triple[1]).startswith(SEC) and str(triple[1])[len(SEC) :] in RELATION_PREDICATES
    ]

    assert payload["composition"]["entities"] == len(entities) == 45
    assert payload["composition"]["relations"] == len(relations) == 54
    assert payload["composition"]["triples"] == len(graph) == 144


def test_manifest_counts_match_expected_findings() -> None:
    composition = manifest()["composition"]
    positive, forbidden = expected_asserts()

    assert composition["asserts_positive"] == positive == 14
    assert composition["asserts_forbidden"] == forbidden == 28
    assert composition["asserts"] == positive + forbidden == 42


def test_manifest_version_matches_protocol() -> None:
    payload = manifest()

    assert payload["version"] == payload["tag"] == "gold-v3"
    match = re.search(r"^Версия (\S+)", PROTOCOL.read_text(encoding="utf-8"), re.MULTILINE)
    assert match is not None, "в протоколе нет строки «Версия …»"
    assert payload["protocol"] == match.group(1), "датасет заморожен против другой версии протокола"


def test_manifest_declares_the_known_limits() -> None:
    """Ограничения датасета — часть контракта, а не пожелание в отчёте."""
    limits = "\n".join(manifest()["limits"])

    for expected in ("один аннотатор", "только у S1", "синтетический", "14 правил"):
        assert expected in limits, f"не названо ограничение: {expected}"


@pytest.mark.parametrize("scenario", ["S1", "S2", "S3"])
def test_every_scenario_reference_is_frozen(scenario: str) -> None:
    """Сценарий, у которого есть ожидаемые находки, обязан быть в манифесте."""
    path = ROOT / "data" / "scenarios" / scenario / "expected" / "findings.yaml"
    listed = {item["path"] for item in manifest()["files"]}

    assert path.relative_to(ROOT).as_posix() in listed
