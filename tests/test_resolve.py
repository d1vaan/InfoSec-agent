"""Контракт U-07: локальные ID ответов → канонические ID и таблица алиасов."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.ingest import load_manifest
from agent.models import EntityId, ExtractionResult, Manifest, SourceRef
from agent.resolve import (
    AliasRecord,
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


# --- канонический ID внутри имени -----------------------------------------
# Живой прогон S2: модель пишет «Веб-сервер nginx портала (asset:nginx-s2)».
# Сравнение имён буквально такой ответ не узнаёт, и актив уходит в авто-ID.


def test_embedded_id_is_extracted_with_the_type_prefix() -> None:
    from agent.resolve import split_id

    assert split_id("Веб-сервер nginx портала (asset:nginx-s2)", "Host") == (
        "Веб-сервер nginx портала",
        "asset:nginx-s2",
    )


def test_embedded_id_works_for_zone_with_trailing_description() -> None:
    from agent.resolve import split_id

    assert split_id("zone:dev (зона разработки)", "Zone") == ("зона разработки", "zone:dev")


def test_bare_id_is_a_name_and_an_id() -> None:
    from agent.resolve import split_id

    assert split_id("zone:admin", "Zone") == ("zone:admin", "zone:admin")


def test_id_of_another_type_is_not_taken() -> None:
    from agent.resolve import split_id

    assert split_id("База сведений (zone:dmz)", "Database") == ("База сведений (zone:dmz)", None)


def test_id_prefix_must_match_the_declared_type() -> None:
    from agent.resolve import split_id

    assert split_id("Мера (ctl:MFA)", "Database") == ("Мера (ctl:MFA)", None)
    assert split_id("Мера (ctl:MFA)", "Control") == ("Мера", "ctl:MFA")


def test_name_without_id_is_untouched() -> None:
    from agent.resolve import split_id

    assert split_id("База данных заявителей портала", "Database") == (
        "База данных заявителей портала",
        None,
    )


def test_embedded_id_wins_over_the_alias_table(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [extraction("doc:registry#c00", [("db", "Database", "БД портала (asset:db-pdn-s2)")])],
        manifest,
        aliases,
    )

    assert "asset:db-pdn-s2" in ids(result)
    assert result.entities["asset:db-pdn-s2"].confidence == "EXTRACTED"
    assert not [item for item in result.warnings if item.startswith("unmatched_canonical")]


def test_embedded_account_id_does_not_become_ambiguous(manifest: Manifest) -> None:
    """Повтор одного и того же актива в двух документах — не конфликт имён."""
    result = resolve(
        [
            extraction("doc:registry#c00", [("db", "Database", "БД (asset:db-pdn-s2)")]),
            extraction("doc:registry#c01", [("db", "Database", "asset:db-pdn-s2")]),
        ],
        manifest,
        AliasTable(records=[]),
    )

    assert ids(result) == {"asset:db-pdn-s2"}
    assert result.entities["asset:db-pdn-s2"].confidence == "EXTRACTED"


# --- local_id из соседнего чанка того же документа -------------------------
# Живой прогон S2: модель связывает сущности, объявленные в другом чанке
# документа (`ci_mfa_portal -> applicableTo -> system_portal`). Локальные ID
# уникальны в пределах документа, а не чанка.


def test_relation_may_reference_local_id_from_another_chunk(
    manifest: Manifest, aliases: AliasTable
) -> None:
    result = resolve(
        [
            extraction("doc:registry#c00", [("db", "Database", "asset:db-pdn-s2")]),
            extraction("doc:registry#c02", [("dmz", "Zone", "zone:dmz")], [("db", "hosts", "dmz")]),
        ],
        manifest,
        aliases,
    )

    assert [(item.subject, item.predicate, item.object) for item in result.relations] == [
        ("asset:db-pdn-s2", "hosts", "zone:dmz")
    ]
    assert not [item for item in result.warnings if item.startswith("dangling_relation")]


def test_local_id_from_another_document_still_dangles(
    manifest: Manifest, aliases: AliasTable
) -> None:
    result = resolve(
        [
            extraction("doc:registry#c00", [("db", "Database", "asset:db-pdn-s2")]),
            extraction("doc:policy#c00", [], [("db", "inZone", "dmz")]),
        ],
        manifest,
        aliases,
    )

    assert result.relations == []
    assert [item for item in result.warnings if item.startswith("dangling_relation")]


def test_same_local_id_in_two_chunks_with_different_ids_is_ambiguous(
    manifest: Manifest, aliases: AliasTable
) -> None:
    result = resolve(
        [
            extraction("doc:registry#c00", [("db", "Database", "БД один")]),
            extraction("doc:registry#c01", [("db", "Database", "БД два")]),
            extraction(
                "doc:registry#c02", [("dmz", "Zone", "zone:dmz")], [("db", "inZone", "dmz")]
            ),
        ],
        manifest,
        aliases,
    )

    assert result.relations == []
    assert [item for item in result.warnings if item.startswith("ambiguous_endpoint")]


# --- имя с пояснением в скобках -------------------------------------------
# Документы пишут «Персональные данные (ПДн)», «БД портала (portal_db)»:
# в скобках — сокращение, которое уже есть в таблице алиасов.


def test_alias_in_parentheses_is_matched(aliases: AliasTable) -> None:
    from agent.resolve import name_variants

    assert name_variants("Персональные данные (ПДн)") == [
        "персональные данные (пдн)",
        "персональные данные",
        "пдн",
    ]


def test_entity_named_with_alias_in_parentheses_gets_canonical_id(
    manifest: Manifest, aliases: AliasTable
) -> None:
    result = resolve(
        [extraction("doc:registry#c00", [("pdn", "DataCategory", "Персональные данные (ПДн)")])],
        manifest,
        aliases,
    )

    assert "cat:PDn" in ids(result)
    assert result.entities["cat:PDn"].confidence == "EXTRACTED"


def test_unknown_name_with_parentheses_stays_auto(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [extraction("doc:registry#c00", [("zz", "Zone", "Зона отдыха (внутренняя)")])],
        manifest,
        aliases,
    )

    assert [entity_id for entity_id in ids(result) if entity_id.startswith("zone:")] != ["zone:dmz"]
    assert all(entity_id.startswith("zone:auto") for entity_id in ids(result))


# --- имя, начинающееся с алиаса -------------------------------------------
# Живой S2: модель дописывает к готовому имени пояснение и ID актива —
# «Резервное копирование базы заявителей asset:db-pdn-s2 на asset:bkp-s2».
# Алиас — начало такой строки, и это самое длинное совпадение, а не первое.


def test_name_starting_with_alias_gets_canonical_id(
    manifest: Manifest, aliases: AliasTable
) -> None:
    result = resolve(
        [
            extraction(
                "doc:registry#c00",
                [
                    (
                        "backup",
                        "ControlImplementation",
                        "Резервное копирование базы заявителей asset:db-pdn-s2 на asset:bkp-s2",
                    )
                ],
            )
        ],
        manifest,
        aliases,
    )

    assert ids(result) == {"ci:backup-db-01"}
    assert result.entities["ci:backup-db-01"].confidence == "EXTRACTED"


def test_longest_alias_prefix_wins(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [
            extraction(
                "doc:policy#c00",
                [
                    (
                        "av",
                        "ControlImplementation",
                        "Антивирусная защита старого портала asset:legacy-s2",
                    )
                ],
            )
        ],
        manifest,
        aliases,
    )

    assert ids(result) == {"ci:av-legacy-01"}


def test_prefix_match_does_not_cut_a_word(manifest: Manifest, aliases: AliasTable) -> None:
    result = resolve(
        [
            extraction(
                "doc:registry#c00", [("avx", "ControlImplementation", "Резервное копирование баз")]
            )
        ],
        manifest,
        aliases,
    )

    assert all(entity_id.startswith("ci:auto") for entity_id in ids(result))


def test_the_longer_prefix_beats_the_shorter_one(manifest: Manifest, aliases: AliasTable) -> None:
    table = AliasTable(
        records=[
            AliasRecord(canonical="ci:one", aliases=["Сбор журналов"]),
            AliasRecord(canonical="ci:two", aliases=["Сбор журналов портала"]),
        ]
    )

    result = resolve(
        [
            extraction(
                "doc:policy#c00",
                [("logs", "ControlImplementation", "Сбор журналов портала и сети")],
            )
        ],
        manifest,
        table,
    )

    assert ids(result) == {"ci:two"}
    assert not [item for item in result.warnings if item.startswith("ambiguous_name")]


# --- T-36: устойчивость resolve к пересказам модели (S1) -------------------
# Задача: entity_f1 ≥ 0.70 и relation_f1 ≥ 0.60 при именах, отличных от
# канонических. Тест прогоняет полный пайплайн resolve → materialize → метрика.


def test_t36_resolve_survives_paraphrase_names_s1(tmp_path: Path) -> None:
    """T-36: resolve даёт entity_f1 ≥ 0.70 и relation_f1 ≥ 0.60 при пересказах имён S1."""
    from agent.build import build_scenario
    from agent.llm.client import RecordedClient
    from agent.settings import Settings
    from agent.store import open_store
    from eval import metrics as m

    S1 = ROOT / "data" / "scenarios" / "S1"
    FIXTURES_S1 = ROOT / "data" / "fixtures" / "llm" / "extract-v1" / "S1"
    GOLD_S1 = ROOT / "data" / "gold" / "S1.ttl"

    # Словарь пересказов: имена, которые живая модель может выдать вместо
    # канонических — сокращения, жаргон, частичные имена.
    RENAME: dict[str, str] = {
        "Веб-интерфейс реестра обращений": "веб-модуль системы обращений",
        "Сервер приложений реестра обращений": "сервер приложений",
        "База данных реестра обращений": "СУБД обращений",
        "АРМ администратора реестра обращений": "рабочая станция администратора",
        "Межсетевой экран контура": "межсетевой экран",
        "Сервер сбора журналов": "SIEM-сервер",
        "Сервер резервного копирования реестра": "сервер бэкапов",
        "Служба каталога контура": "домен-контроллер",
        "Шлюз удалённого доступа": "VPN-шлюз",
        "Хост перехода": "jump host",
        "Многофакторная аутентификация": "МФА",
        "Уникальные учётные записи": "персональные учётки",
        "Контроль съёмных носителей": "контроль USB-носителей",
        "Антивирусная защита": "антивирусное ПО",
        "Резервное копирование": "бэкап",
        "Централизованный сбор журналов": "централизованный логгинг",
        "Управление уязвимостями": "менеджмент уязвимостей",
        "Минимальные привилегии": "минимальные права",
        "Локальная сеть": "ЛВС",
        "Административный сегмент": "админ-сегмент",
        "Интернет-сегмент": "интернет-зона",
        "Зона мониторинга": "мониторинговая зона",
        "Зона резервного копирования": "зона бэкапа",
    }

    class _DirtyClient:
        """Читает фикстуры S1 и подменяет канонические имена пересказами."""

        def __init__(self, inner: RecordedClient) -> None:
            self._inner = inner

        def json(self, *, system: str, user: str, schema: dict, request_id: str):
            resp = self._inner.json(system=system, user=user, schema=schema, request_id=request_id)
            # Переименовать в data.entities
            entities = resp.data.get("entities", [])
            for e in entities:
                if e.get("name") in RENAME:
                    e["name"] = RENAME[e["name"]]
            return resp

    settings = Settings(
        llm_backend="recorded",
        extractor_model="recorded",
        explainer_model="recorded",
        fixtures_dir=ROOT / "data" / "fixtures" / "llm",
        prompt_version="v1",
        graph_dir=tmp_path / "graph",
        runs_dir=tmp_path / "runs",
    )
    inner = RecordedClient(FIXTURES_S1)
    summary = build_scenario(S1, settings, _DirtyClient(inner), run_date="2026-12-10")

    built = open_store(backend="memory")
    built.load(summary.graph_path.read_text(encoding="utf-8"))
    gold = open_store(backend="memory")
    gold.load(GOLD_S1.read_text(encoding="utf-8"))

    scores = m.extraction_scores(gold, built)
    assert scores["entity_f1"] is not None
    assert scores["relation_f1"] is not None
    assert scores["entity_f1"] >= 0.70, f"entity_f1={scores['entity_f1']:.4f} < 0.70"
    assert scores["relation_f1"] >= 0.60, f"relation_f1={scores['relation_f1']:.4f} < 0.60"


# --- направление предиката -------------------------------------------------
# В онтологии `sec:implements` — «мера закрывает требование», а связь внедрения
# с типом меры задаётся `sec:instanceOf`. Модель пишет «мера реализует тип
# меры» через `implements`; без нормализации правила не видят внедрений.


def test_implementation_of_a_control_type_is_instance_of(
    manifest: Manifest, aliases: AliasTable
) -> None:
    result = resolve(
        [
            extraction(
                "doc:policy#c00",
                [
                    ("mfa", "ControlImplementation", "Многофакторная аутентификация портала"),
                    ("ctl_mfa", "Control", "Многофакторная аутентификация"),
                    ("db", "Database", "asset:db-pdn-s2"),
                ],
                [("mfa", "implements", "ctl_mfa"), ("mfa", "implements", "db")],
            )
        ],
        manifest,
        aliases,
    )

    assert [(item.predicate, item.object) for item in result.relations] == [
        ("implements", "asset:db-pdn-s2"),
        ("instanceOf", "ctl:MFA"),
    ]
    assert not [item for item in result.warnings if item.startswith("predicate_")]


# --- trailing slug в имени -----------------------------------------------
# Живой прогон S1 (deepseek-flash, extract-v2): модель пишет «База данных
# db-s1», «Веб-интерфейс web-s1» и порой объявляет неверный тип (web-s1 как
# Host, хотя алиас зарегистрирован под Application). Без разбора слага такие
# имена уходили в auto-ID и плодили дубли активов в графе.


def test_trailing_slug_is_extracted_from_description() -> None:
    from agent.resolve import trailing_slug

    assert trailing_slug("База данных db-s1") == "db-s1"
    assert trailing_slug("Веб-интерфейс web-s1") == "web-s1"
    assert trailing_slug("Хост перехода jump-s1") == "jump-s1"


def test_trailing_slug_requires_ascii_machine_id() -> None:
    from agent.resolve import trailing_slug

    # Русские слова с дефисом — не слаг.
    assert trailing_slug("АРМ администратора") is None
    assert trailing_slug("рабочая станция") is None
    # Голый слаг без описания — тоже слаг.
    assert trailing_slug("db-s1") == "db-s1"


def test_slug_resolves_across_asset_types() -> None:
    table = AliasTable.load()
    # web-s1 — Application, но модель назвала его Host.
    assert table.canonical_for_slug("web-s1") == "asset:web-s1"
    assert table.canonical_for_slug("db-s1") == "asset:db-s1"
    assert table.canonical_for_slug("bkp-s1") == "asset:bkp-s1"
    assert table.canonical_for_slug("unknown-slug-9") is None
