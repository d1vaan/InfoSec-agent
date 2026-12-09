"""Контракт U-07: локальные ID ответов → канонические ID и таблица алиасов."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.ingest import load_manifest
from agent.models import EntityId, ExtractionResult, Manifest, SourceRef
from agent.resolve import (
    AliasTable,
    ResolveError,
    ResolveResult,
    normalize_name,
    resolve,
)

ROOT = Path(__file__).resolve().parents[1]
S9 = ROOT / "data" / "scenarios" / "S9"
ALIASES = ROOT / "data" / "aliases.yaml"
FIXTURES = ROOT / "data" / "fixtures" / "llm" / "extract-v1" / "S9"

QUOTE = "База данных `db-pdn-s2` размещена в демилитаризованной зоне `zone:dmz`."


def extraction(
    chunk_id: str,
    entities: list[tuple[str, str, str]],
    relations: list[tuple[str, str, str]] | None = None,
) -> ExtractionResult:
    """Собрать ExtractionResult из троек (local_id, type, name)."""
    doc_id = chunk_id.split("#")[0]
    return ExtractionResult.model_validate(
        {
            "document_id": doc_id,
            "chunk_id": chunk_id,
            "entities": [
                {
                    "local_id": local,
                    "type": type_,
                    "name": name,
                    "source": {"doc": doc_id, "quote": QUOTE},
                }
                for local, type_, name in entities
            ],
            "relations": [
                {
                    "from": from_,
                    "predicate": predicate,
                    "to": to,
                    "source": {"doc": doc_id, "quote": QUOTE},
                }
                for from_, predicate, to in (relations or [])
            ],
            "warnings": [],
        }
    )


def fixture(chunk_id: str) -> ExtractionResult:
    path = FIXTURES / f"{chunk_id.replace(':', '_').replace('#', '_')}.json"
    return ExtractionResult.model_validate(json.loads(path.read_text(encoding="utf-8"))["data"])


@pytest.fixture(scope="module")
def manifest() -> Manifest:
    return load_manifest(S9)


@pytest.fixture(scope="module")
def aliases() -> AliasTable:
    return AliasTable.load(ALIASES)


def ids(result: ResolveResult) -> set[str]:
    return set(result.entities)


# --- AliasTable -----------------------------------------------------------


def test_project_alias_file_loads(aliases: AliasTable) -> None:
    # Файл общий для сценариев: проверяем записи, а не количество.
    assert aliases.canonical_for("БД портала", "Database") == "asset:db-pdn-s2"
    assert aliases.canonical_for("db-pdn-s2", "Database") == "asset:db-pdn-s2"


def test_alias_lookup_normalizes(aliases: AliasTable) -> None:
    assert aliases.canonical_for("  «БД   ПОРТАЛА»  ", "Database") == "asset:db-pdn-s2"
    assert aliases.canonical_for("ПДн", "DataCategory") == "cat:PDn"


def test_alias_lookup_is_type_aware(aliases: AliasTable) -> None:
    assert aliases.canonical_for("БД портала", "Host") is None


def test_alias_file_with_duplicate_alias_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "aliases.yaml"
    path.write_text(
        "- canonical: asset:a\n  type: Database\n  aliases: [Общее имя]\n"
        "- canonical: asset:b\n  type: Database\n  aliases: [общее  ИМЯ]\n",
        encoding="utf-8",
    )

    with pytest.raises(ResolveError) as info:
        AliasTable.load(path)

    assert "общее имя" in str(info.value)


def test_alias_file_with_duplicate_canonical_is_rejected(tmp_path: Path) -> None:
    """Один ID — одна запись: иначе у сущности два «канонических» имени."""
    path = tmp_path / "aliases.yaml"
    path.write_text(
        "- canonical: ev:report\n  aliases: [Отчёт за 2025 год]\n"
        "- canonical: ev:report\n  aliases: [Отчёт о закрытии уязвимостей]\n",
        encoding="utf-8",
    )

    with pytest.raises(ResolveError) as info:
        AliasTable.load(path)

    assert "ev:report" in str(info.value)


def test_alias_file_with_bad_canonical_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "aliases.yaml"
    path.write_text("- canonical: not-an-id\n  aliases: [x]\n", encoding="utf-8")

    with pytest.raises(ResolveError):
        AliasTable.load(path)


def test_missing_alias_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ResolveError):
        AliasTable.load(tmp_path / "нет.yaml")


# --- имена ----------------------------------------------------------------


def test_normalize_name() -> None:
    assert normalize_name("  «База   ДАННЫХ» ") == "база данных"
    assert normalize_name("Подъём ёлки") == "подъем елки"
    assert normalize_name("`portal_db`") == "portal_db"


# --- разрешение -----------------------------------------------------------


def test_manifest_asset_resolves_by_name(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [
            extraction(
                "doc:a#c00",
                [("db", "Database", "База данных сведений о получателях выплат")],
            )
        ],
        manifest,
        aliases,
    )

    assert ids(result) == {"asset:db-pdn-s2"}
    assert result.entities["asset:db-pdn-s2"].confidence == "EXTRACTED"
    assert result.local_map[("doc:a#c00", "db")] == "asset:db-pdn-s2"


def test_manifest_name_wins_over_extracted(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [extraction("doc:a#c00", [("db", "Database", "БД портала")])], manifest, aliases
    )

    entity = result.entities["asset:db-pdn-s2"]
    assert entity.name == "База данных сведений о получателях выплат"
    assert entity.aliases == ["БД портала"]


def test_alias_resolves_to_manifest_id(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [extraction("doc:a#c00", [("db", "Database", "БД портала")])], manifest, aliases
    )

    assert ids(result) == {"asset:db-pdn-s2"}
    assert result.ambiguous == []


def test_s9_chunks_merge_by_alias(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve([fixture("doc:registry#c00"), fixture("doc:registry#c01")], manifest, aliases)

    db = result.entities["asset:db-pdn-s2"]
    assert db.confidence == "EXTRACTED"
    assert len(db.sources) == 2
    assert "asset:db-pdn-s2" not in result.ambiguous

    zone = result.entities["zone:dmz"]
    assert len(zone.sources) == 2

    gateway = result.entities["asset:web-pay-01"]
    assert gateway.name == "Веб-сервер личного кабинета получателя"
    assert "Шлюз удалённого доступа" in gateway.aliases
    assert len(result.entities) == 4


def test_auto_id_is_deterministic(manifest: Manifest, aliases: AliasTable) -> None:
    data = [extraction("doc:a#c00", [("xx", "Database", "Неизвестная база")])]

    first = resolve(data, manifest, aliases)
    second = resolve(data, manifest, aliases)

    assert first.entities.keys() == second.entities.keys()
    auto = next(iter(first.entities))
    assert auto.startswith("asset:auto-")
    assert EntityId.__metadata__  # тип остаётся контрактным
    assert first.entities[auto].name == "Неизвестная база"


def test_different_names_get_different_auto_ids(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [
            extraction(
                "doc:a#c00",
                [("xx", "Database", "Первая база"), ("yy", "Database", "Вторая база")],
            )
        ],
        manifest,
        aliases,
    )

    assert len(result.entities) == 2


def test_same_name_without_alias_merges_as_ambiguous(
    manifest: Manifest, aliases: AliasTable
) -> None:
    result = resolve(
        [
            extraction("doc:a#c00", [("xx", "Database", "Сервер отчётов")]),
            extraction("doc:b#c00", [("xx", "Database", "Сервер отчётов")]),
        ],
        manifest,
        aliases,
    )

    assert len(result.entities) == 1
    only = next(iter(result.entities.values()))
    assert only.confidence == "AMBIGUOUS"
    assert len(only.sources) == 2
    assert result.ambiguous == [only.id]


def test_same_name_other_type_is_not_merged(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [
            extraction(
                "doc:a#c00",
                [("dd", "Database", "Узел обмена"), ("hh", "Host", "Узел обмена")],
            )
        ],
        manifest,
        aliases,
    )

    assert len(result.entities) == 2
    assert all(entity.confidence == "AMBIGUOUS" for entity in result.entities.values())
    assert sorted(result.ambiguous) == sorted(result.entities)


def test_unknown_zone_is_ambiguous(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [extraction("doc:a#c00", [("zz", "Zone", "Зона подрядчика")])], manifest, aliases
    )

    zone = next(iter(result.entities.values()))
    assert zone.id.startswith("zone:auto-")
    assert zone.confidence == "AMBIGUOUS"
    assert any(w.startswith(f"unmatched_canonical:{zone.id}") for w in result.warnings)


def test_unsupported_type_is_skipped(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [
            extraction(
                "doc:a#c00",
                [("ss", "System", "АИС «Выплаты»"), ("dd", "Database", "БД портала")],
            )
        ],
        manifest,
        aliases,
    )

    assert ids(result) == {"asset:db-pdn-s2"}
    assert any(w == "unsupported_type:System:ss" for w in result.warnings)
    assert ("doc:a#c00", "ss") not in result.local_map


def test_local_map_covers_every_materialized_entity(
    manifest: Manifest, aliases: AliasTable
) -> None:
    extractions = [fixture("doc:registry#c00"), fixture("doc:registry#c01")]

    result = resolve(extractions, manifest, aliases)

    assert len(result.local_map) == sum(len(item.entities) for item in extractions)


# --- связи ----------------------------------------------------------------


def test_relations_are_mapped_to_canonical_ids(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [
            extraction(
                "doc:a#c00",
                [("dd", "Database", "БД портала"), ("zz", "Zone", "Демилитаризованная зона")],
                [("dd", "inZone", "zz")],
            )
        ],
        manifest,
        aliases,
    )

    assert len(result.relations) == 1
    relation = result.relations[0]
    assert (relation.subject, relation.predicate, relation.object) == (
        "asset:db-pdn-s2",
        "inZone",
        "zone:dmz",
    )
    assert isinstance(relation.source, SourceRef)


def test_dangling_relation_is_dropped(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [
            extraction(
                "doc:a#c00",
                [("dd", "Database", "БД портала")],
                [("dd", "inZone", "нет_такого")],
            )
        ],
        manifest,
        aliases,
    )

    assert result.relations == []
    assert any(w.startswith("dangling_relation:") for w in result.warnings)


def test_self_relation_is_dropped(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [
            extraction(
                "doc:a#c00",
                [("dd", "Database", "БД портала")],
                [("dd", "derivedFrom", "dd")],
            )
        ],
        manifest,
        aliases,
    )

    assert result.relations == []
    assert any(w.startswith("self_relation:") for w in result.warnings)


def test_relation_to_skipped_entity_is_dangling(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [
            extraction(
                "doc:a#c00",
                [("ss", "System", "АИС «Выплаты»"), ("dd", "Database", "БД портала")],
                [("dd", "derivedFrom", "ss")],
            )
        ],
        manifest,
        aliases,
    )

    assert result.relations == []
    assert any(w.startswith("dangling_relation:") for w in result.warnings)


# --- атрибуты -------------------------------------------------------------


def owned(chunk_id: str, owner: str) -> ExtractionResult:
    """Один и тот же объект (по алиасу) с разным значением атрибута."""
    doc_id = chunk_id.split("#")[0]
    return ExtractionResult.model_validate(
        {
            "document_id": doc_id,
            "chunk_id": chunk_id,
            "entities": [
                {
                    "local_id": "db",
                    "type": "Database",
                    "name": "БД портала",
                    "attributes": {"owner": owner},
                    "source": {"doc": doc_id, "quote": QUOTE},
                }
            ],
            "relations": [],
            "warnings": [],
        }
    )


def test_attribute_conflict_keeps_first_and_reports(
    manifest: Manifest, aliases: AliasTable
) -> None:
    result = resolve(
        [owned("doc:a#c00", "ИБ"), owned("doc:b#c00", "служба сопровождения")],
        manifest,
        aliases,
    )

    entity = result.entities["asset:db-pdn-s2"]
    assert entity.attributes["owner"] == "ИБ"
    assert result.conflicts == [
        {
            "entity": "asset:db-pdn-s2",
            "attribute": "owner",
            "kept": "ИБ",
            "dropped": "служба сопровождения",
            "doc": "doc:b",
        }
    ]


def test_same_attribute_value_is_not_a_conflict(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve([owned("doc:a#c00", "ИБ"), owned("doc:b#c00", "ИБ")], manifest, aliases)

    assert result.conflicts == []


# --- общее ----------------------------------------------------------------


def test_empty_input_gives_empty_result(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve([], manifest, aliases)

    assert result.entities == {}
    assert result.relations == []
    assert result.ambiguous == []


def test_order_of_extractions_does_not_change_result(
    manifest: Manifest, aliases: AliasTable
) -> None:
    extractions = [fixture("doc:registry#c00"), fixture("doc:registry#c01")]

    forward = resolve(extractions, manifest, aliases)
    backward = resolve(list(reversed(extractions)), manifest, aliases)

    assert forward.entities.keys() == backward.entities.keys()
    assert [r.model_dump() for r in forward.relations] == [
        r.model_dump() for r in backward.relations
    ]
