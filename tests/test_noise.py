"""Общий каталог шума (T-21): состав, отсутствие фактов и подмешивание в сценарии."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from agent.ingest import IngestError, ingest_scenario, load_noise_manifest
from agent.resolve import AliasTable, normalize_name

ROOT = Path(__file__).resolve().parents[1]
NOISE = ROOT / "data" / "noise"
SCENARIOS = ROOT / "data" / "scenarios"
ENTITY_ID = re.compile(r"\b(?:asset|ci|ev|ctl|zone|cat|req|stmt):[A-Za-z0-9_-]+")


def noise_specs():
    return load_noise_manifest(NOISE)


def test_noise_catalog_lists_four_background_documents() -> None:
    specs = noise_specs()

    assert len(specs) == 4, [spec.path for spec in specs]
    assert {spec.kind for spec in specs} == {"noise"}
    for spec in specs:
        path = NOISE / spec.path
        assert path.is_file(), f"{spec.path}: файл не найден"
        assert len(path.read_text(encoding="utf-8").strip()) > 200, f"{spec.path}: слишком короткий"


def test_noise_documents_name_no_entity_ids() -> None:
    for spec in noise_specs():
        text = (NOISE / spec.path).read_text(encoding="utf-8")
        assert not ENTITY_ID.findall(text), f"{spec.path}: в шуме назван ID сущности"


def test_noise_documents_do_not_repeat_aliases_of_scenario_entities() -> None:
    table = AliasTable.load()
    texts = {
        spec.path: normalize_name((NOISE / spec.path).read_text(encoding="utf-8"))
        for spec in noise_specs()
    }

    for record in table.records:
        if record.canonical.split(":")[0] not in {"asset", "ci", "ev"}:
            continue
        for alias in record.aliases:
            needle = normalize_name(alias)
            if len(needle) < 5:
                continue
            for path, text in texts.items():
                assert needle not in text, f"{path}: упоминает {record.canonical} ({alias!r})"


def test_every_scenario_gets_the_whole_noise_catalog() -> None:
    shared = {f"doc:{Path(spec.path).stem}" for spec in noise_specs()}

    for scenario_dir in sorted(path for path in SCENARIOS.iterdir() if path.is_dir()):
        result = ingest_scenario(scenario_dir)

        assert result.noise_dir == NOISE, scenario_dir.name
        ids = {doc.id for doc in result.documents}
        assert shared <= ids, f"{scenario_dir.name}: не хватает {sorted(shared - ids)}"
        noise_ids = {doc.id for doc in result.documents if doc.kind == "noise"}
        assert shared <= noise_ids, f"{scenario_dir.name}: шум прочитан не как kind: noise"


def test_scenarios_keep_noise_out_of_their_own_docs() -> None:
    shared = {Path(spec.path).stem for spec in noise_specs()}

    for scenario_dir in sorted(path for path in SCENARIOS.iterdir() if path.is_dir()):
        own = {path.stem for path in (scenario_dir / "docs").glob("*.md")}
        assert not (own & shared), f"{scenario_dir.name}: дубли шума {sorted(own & shared)}"
        listed = listed_noise_names(scenario_dir)
        assert not (listed & shared), f"{scenario_dir.name}: шум объявлен в манифесте"


def listed_noise_names(scenario_dir: Path) -> set[str]:
    """Имена документов, объявленных шумом в манифесте самого сценария."""
    payload = yaml.safe_load((scenario_dir / "manifest.yaml").read_text(encoding="utf-8"))
    return {Path(item["path"]).stem for item in payload["documents"] if item["kind"] == "noise"}


def test_noise_catalog_is_required_where_declared() -> None:
    # Каталог шума без манифеста — ошибка, а не тихий пропуск: иначе шум молча выпадет.
    try:
        load_noise_manifest(SCENARIOS)
    except IngestError as exc:
        assert "манифест шума" in str(exc)
    else:  # pragma: no cover — каталог сценариев не должен выглядеть как каталог шума
        raise AssertionError("каталог без манифеста шума принят за каталог шума")
