"""Контракт U-15: метаданные прогона, run_id и хэш корпуса."""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from agent.runmeta import (
    ONTOLOGY_PATH,
    RULES_PATH,
    RunMeta,
    RunMetaError,
    build_run_meta,
    corpus_hash,
    ontology_version,
    parse_run_id,
    rules_version,
)
from agent.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 9, 15, 30, 5, tzinfo=UTC)
RUN_ID = re.compile(r"^\d{8}T\d{6}Z__[A-Za-z0-9._-]+__(graph|llm_only)__t[0-9.]+(__r[1-9][0-9]*)?$")


def settings_for(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "extractor_model": "qwen3:8b",
        "explainer_model": "qwen3:8b",
        "prompt_version": "v1",
        "temperature": 0.0,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def corpus(tmp_path: Path) -> Path:
    directory = tmp_path / "S9"
    (directory / "docs").mkdir(parents=True)
    (directory / "manifest.yaml").write_text("id: S9\n", encoding="utf-8")
    (directory / "docs" / "registry.md").write_text("первый документ\n", encoding="utf-8")
    (directory / "docs" / "policy.md").write_text("второй документ\n", encoding="utf-8")
    return directory


def noise_corpus(tmp_path: Path) -> Path:
    """Общий каталог шума рядом с каталогом сценариев."""
    directory = tmp_path / "noise"
    directory.mkdir()
    (directory / "manifest.yaml").write_text("documents: []\n", encoding="utf-8")
    (directory / "charter.md").write_text("устав службы\n", encoding="utf-8")
    return directory


def test_build_run_meta_hashes_shared_noise(tmp_path: Path) -> None:
    directory = corpus(tmp_path)
    noise = noise_corpus(tmp_path)

    without = build_run_meta(settings_for(), directory, architecture="graph", now=NOW)
    with_noise = build_run_meta(
        settings_for(), directory, architecture="graph", now=NOW, extra_dirs=[noise]
    )

    assert with_noise.corpus_hash != without.corpus_hash
    (noise / "charter.md").write_text("другой устав\n", encoding="utf-8")
    changed = build_run_meta(
        settings_for(), directory, architecture="graph", now=NOW, extra_dirs=[noise]
    )
    assert changed.corpus_hash != with_noise.corpus_hash


def test_build_run_meta_rejects_missing_extra_dir(tmp_path: Path) -> None:
    directory = corpus(tmp_path)

    with pytest.raises(RunMetaError):
        build_run_meta(
            settings_for(),
            directory,
            architecture="graph",
            now=NOW,
            extra_dirs=[tmp_path / "nope"],
        )


# --- corpus_hash ----------------------------------------------------------


def test_corpus_hash_ignores_order(tmp_path: Path) -> None:
    directory = corpus(tmp_path)
    files = sorted(p for p in directory.rglob("*") if p.is_file())

    forward = corpus_hash(files, root=directory)
    backward = corpus_hash(list(reversed(files)), root=directory)

    assert forward == backward
    assert len(forward) == 64


def test_corpus_hash_changes_with_content(tmp_path: Path) -> None:
    directory = corpus(tmp_path)
    files = sorted(p for p in directory.rglob("*") if p.is_file())
    before = corpus_hash(files, root=directory)

    (directory / "docs" / "policy.md").write_text("второй документ, изменён\n", encoding="utf-8")

    assert corpus_hash(files, root=directory) != before


def test_corpus_hash_changes_with_path(tmp_path: Path) -> None:
    directory = corpus(tmp_path)
    files = sorted(p for p in directory.rglob("*") if p.is_file())
    before = corpus_hash(files, root=directory)

    (directory / "docs" / "policy.md").rename(directory / "docs" / "policy2.md")
    renamed = sorted(p for p in directory.rglob("*") if p.is_file())

    assert corpus_hash(renamed, root=directory) != before


def test_corpus_hash_same_content_different_root(tmp_path: Path) -> None:
    first = corpus(tmp_path / "one")
    second = corpus(tmp_path / "two")

    left = corpus_hash(sorted(p for p in first.rglob("*") if p.is_file()), root=first)
    right = corpus_hash(sorted(p for p in second.rglob("*") if p.is_file()), root=second)

    assert left == right


def test_corpus_hash_rejects_empty_and_missing(tmp_path: Path) -> None:
    with pytest.raises(RunMetaError):
        corpus_hash([], root=tmp_path)
    with pytest.raises(RunMetaError):
        corpus_hash([tmp_path / "nope.md"], root=tmp_path)
    with pytest.raises(RunMetaError):
        corpus_hash([tmp_path], root=tmp_path)


def test_corpus_hash_rejects_path_outside_root(tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text("x\n", encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()

    with pytest.raises(RunMetaError):
        corpus_hash([outside], root=root)


# --- версии ---------------------------------------------------------------


def test_ontology_version_reads_ttl() -> None:
    assert ontology_version() == "0.1.4"
    assert ontology_version() == ontology_version(ONTOLOGY_PATH)


def test_ontology_version_fails_without_file_or_version(tmp_path: Path) -> None:
    with pytest.raises(RunMetaError):
        ontology_version(tmp_path / "missing.ttl")

    empty = tmp_path / "empty.ttl"
    empty.write_text("@prefix owl: <http://www.w3.org/2002/07/owl#> .\n", encoding="utf-8")
    with pytest.raises(RunMetaError):
        ontology_version(empty)


def test_rules_version_reads_yaml() -> None:
    assert rules_version() == "1"
    assert rules_version() == rules_version(RULES_PATH)


def test_rules_version_fails_without_file_or_field(tmp_path: Path) -> None:
    with pytest.raises(RunMetaError):
        rules_version(tmp_path / "missing.yaml")

    broken = tmp_path / "rules.yaml"
    broken.write_text("rules: []\n", encoding="utf-8")
    with pytest.raises(RunMetaError):
        rules_version(broken)


# --- build_run_meta -------------------------------------------------------


def test_build_run_meta_describes_run(tmp_path: Path) -> None:
    directory = corpus(tmp_path)
    settings = settings_for()

    meta = build_run_meta(settings, directory, architecture="graph", now=NOW)

    assert isinstance(meta, RunMeta)
    assert meta.run_id == "20261209T153005Z__qwen3-8b__graph__t0"
    assert RUN_ID.match(meta.run_id)
    assert meta.architecture == "graph"
    assert meta.model == "qwen3:8b"
    assert meta.model_version == "qwen3:8b"
    assert meta.prompt_version == "v1"
    assert meta.temperature == 0.0
    assert meta.rules_version == "1"
    assert meta.ontology_version == "0.1.4"
    assert meta.started_at == NOW


def test_build_run_meta_corpus_hash_matches_files(tmp_path: Path) -> None:
    directory = corpus(tmp_path)

    meta = build_run_meta(settings_for(), directory, architecture="llm_only", now=NOW)

    files = sorted(p for p in directory.rglob("*") if p.is_file())
    assert meta.corpus_hash == corpus_hash(files, root=directory)


def test_build_run_meta_is_deterministic(tmp_path: Path) -> None:
    directory = corpus(tmp_path)

    first = build_run_meta(settings_for(), directory, architecture="graph", now=NOW)
    second = build_run_meta(settings_for(), directory, architecture="graph", now=NOW)

    assert first == second


def test_build_run_meta_run_id_is_filesystem_safe(tmp_path: Path) -> None:
    directory = corpus(tmp_path)
    settings = settings_for(extractor_model="Qwen/Qwen2.5-7B-Instruct", temperature=0.2)

    meta = build_run_meta(settings, directory, architecture="graph", now=NOW)

    assert meta.run_id == "20261209T153005Z__Qwen-Qwen2.5-7B-Instruct__graph__t0.2"
    assert "/" not in meta.run_id and ":" not in meta.run_id


def test_build_run_meta_accepts_explicit_model_and_version(tmp_path: Path) -> None:
    directory = corpus(tmp_path)

    meta = build_run_meta(
        settings_for(),
        directory,
        architecture="llm_only",
        model="deepseek-chat",
        model_version="2026-11-01",
        now=NOW,
    )

    assert meta.model == "deepseek-chat"
    assert meta.model_version == "2026-11-01"
    assert "__deepseek-chat__" in meta.run_id


def test_build_run_meta_rejects_bad_input(tmp_path: Path) -> None:
    directory = corpus(tmp_path)

    with pytest.raises(RunMetaError):
        build_run_meta(settings_for(), directory, architecture="baseline", now=NOW)  # type: ignore[arg-type]
    with pytest.raises(RunMetaError):
        build_run_meta(settings_for(), tmp_path / "missing", architecture="graph", now=NOW)
    with pytest.raises(RunMetaError):
        build_run_meta(settings_for(), tmp_path / "empty", architecture="graph", now=NOW)


def test_build_run_meta_requires_empty_corpus_rejected(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    with pytest.raises(RunMetaError):
        build_run_meta(settings_for(), empty, architecture="graph", now=NOW)


def test_build_run_meta_started_at_is_utc(tmp_path: Path) -> None:
    directory = corpus(tmp_path)
    local = NOW.astimezone(timezone(timedelta(hours=3)))

    meta = build_run_meta(settings_for(), directory, architecture="graph", now=local)

    assert meta.started_at.tzinfo is not None
    assert meta.started_at == NOW
    assert meta.started_at.utcoffset() == timedelta(0)


def test_build_run_meta_rejects_naive_now(tmp_path: Path) -> None:
    directory = corpus(tmp_path)

    with pytest.raises(RunMetaError):
        build_run_meta(
            settings_for(), directory, architecture="graph", now=datetime(2026, 12, 9, 15, 30)
        )


# --- parse_run_id ---------------------------------------------------------


def test_parse_run_id_roundtrips(tmp_path: Path) -> None:
    directory = corpus(tmp_path)
    meta = build_run_meta(settings_for(temperature=0.25), directory, architecture="graph", now=NOW)

    parts = parse_run_id(meta.run_id)

    assert parts.started_at == meta.started_at == NOW
    assert parts.model == "qwen3-8b"
    assert parts.architecture == "graph"
    assert parts.temperature == 0.25


def test_parse_run_id_rejects_malformed() -> None:
    for value in ("", "20261209T153005Z__qwen3__graph", "not-a-run-id", "x__y__graph__t0"):
        with pytest.raises(RunMetaError):
            parse_run_id(value)


def test_repeat_gets_its_own_run_id(tmp_path: Path) -> None:
    directory = corpus(tmp_path)
    settings = settings_for()

    base = build_run_meta(settings, directory, architecture="graph", now=NOW)
    repeated = build_run_meta(settings, directory, architecture="graph", now=NOW, repeat=2)

    assert base.run_id == "20261209T153005Z__qwen3-8b__graph__t0"
    assert repeated.run_id == "20261209T153005Z__qwen3-8b__graph__t0__r2"
    assert parse_run_id(repeated.run_id).repeat == 2
    assert parse_run_id(base.run_id).repeat == 0
    assert RUN_ID.match(base.run_id) and RUN_ID.match(repeated.run_id)


def test_repeat_numbering_starts_from_one(tmp_path: Path) -> None:
    directory = corpus(tmp_path)

    for value in (0, -1):
        with pytest.raises(RunMetaError, match="repeat"):
            build_run_meta(settings_for(), directory, architecture="graph", now=NOW, repeat=value)


def test_parse_run_id_rejects_unknown_repeat() -> None:
    with pytest.raises(RunMetaError, match="repeat"):
        parse_run_id("20261209T153005Z__qwen3__graph__t0__x2")


# --- валидация RunMeta ----------------------------------------------------


def test_run_meta_rejects_empty_fields() -> None:
    fields = {
        "run_id": "20261209T153005Z__qwen3__graph__t0",
        "architecture": "graph",
        "model": "qwen3",
        "model_version": "qwen3",
        "prompt_version": "v1",
        "temperature": 0.0,
        "corpus_hash": "a" * 64,
        "rules_version": "1",
        "ontology_version": "0.1.4",
        "started_at": NOW,
        "max_output_tokens": 8192,
        "reasoning_effort": None,
    }

    for name in ("run_id", "model", "model_version", "prompt_version", "corpus_hash"):
        broken = {**fields, name: ""}
        with pytest.raises(RunMetaError):
            RunMeta(**broken)  # type: ignore[arg-type]


def test_run_meta_rejects_bad_hash_and_architecture() -> None:
    fields = {
        "run_id": "20261209T153005Z__qwen3__graph__t0",
        "architecture": "graph",
        "model": "qwen3",
        "model_version": "qwen3",
        "prompt_version": "v1",
        "temperature": 0.0,
        "corpus_hash": "a" * 64,
        "rules_version": "1",
        "ontology_version": "0.1.4",
        "started_at": NOW,
        "max_output_tokens": 8192,
        "reasoning_effort": None,
    }

    with pytest.raises(RunMetaError):
        RunMeta(**{**fields, "corpus_hash": "zz"})  # type: ignore[arg-type]
    with pytest.raises(RunMetaError):
        RunMeta(**{**fields, "architecture": "other"})  # type: ignore[arg-type]
    with pytest.raises(RunMetaError):
        RunMeta(**{**fields, "temperature": -0.1})  # type: ignore[arg-type]
    with pytest.raises(RunMetaError):
        RunMeta(**{**fields, "started_at": datetime(2026, 12, 9, 15, 30)})  # type: ignore[arg-type]


# --- параметры генерации в паспорте (ADR-0017 § 4) --------------------------


PASSPORT = {
    "run_id",
    "architecture",
    "model",
    "model_version",
    "prompt_version",
    "temperature",
    "corpus_hash",
    "rules_version",
    "ontology_version",
    "started_at",
    "max_output_tokens",
    "reasoning_effort",
    "repeat",
}


def passport(**overrides: object) -> dict:
    """Полный набор полей паспорта; поля вызова без дефолтов — часть набора (F-29)."""
    fields: dict = {
        "run_id": "20261209T153005Z__qwen3__graph__t0",
        "architecture": "graph",
        "model": "qwen3",
        "model_version": "qwen3",
        "prompt_version": "extract-v1",
        "temperature": 0.0,
        "corpus_hash": "a" * 64,
        "rules_version": "1",
        "ontology_version": "0.1.4",
        "started_at": NOW,
        "max_output_tokens": 8192,
        "reasoning_effort": None,
    }
    fields.update(overrides)
    return fields


def test_passport_fields_are_a_closed_list() -> None:
    """Состав паспорта — контракт: новое поле попадает в тест, а не «допишется потом».

    `max_output_tokens` и `reasoning_effort` здесь обязательны: без них прогон
    не повторяется, и молча потерять их в `run.json` — значит потерять повтор.
    """
    assert set(asdict(RunMeta(**passport()))) == PASSPORT


@pytest.mark.parametrize("missing", ["max_output_tokens", "reasoning_effort"])
def test_generation_parameters_have_no_default(missing: str) -> None:
    """Забытый параметр вызова — это ошибка сборки паспорта, а не совпадение с дефолтом.

    Пока у поля был дефолт (`8192`, `None`), паспорт прогона без параметра выглядел
    как прогон с параметром по умолчанию, и отличить их было нельзя.
    """
    fields = passport()
    fields.pop(missing)

    with pytest.raises(TypeError, match=missing):
        RunMeta(**fields)  # type: ignore[arg-type]


@pytest.mark.parametrize("budget", [0, -1])
def test_run_meta_rejects_a_nonsensical_token_budget(budget: int) -> None:
    with pytest.raises(RunMetaError, match="max_output_tokens"):
        RunMeta(**passport(max_output_tokens=budget))


@pytest.mark.parametrize("effort", ["", "   "])
def test_run_meta_rejects_an_empty_reasoning_effort(effort: str) -> None:
    """Пустая строка — не «режим не задан»; для этого есть `None`."""
    with pytest.raises(RunMetaError, match="reasoning_effort"):
        RunMeta(**passport(reasoning_effort=effort))


def test_build_run_meta_carries_generation_parameters(tmp_path: Path) -> None:
    """Значения из настроек доходят до паспорта: и бюджет, и режим рассуждения (F-29)."""
    directory = corpus(tmp_path)
    settings = settings_for(max_output_tokens=4096, reasoning_effort="low")

    meta = build_run_meta(settings, directory, architecture="graph", now=NOW)

    assert (meta.max_output_tokens, meta.reasoning_effort) == (4096, "low")


def test_build_run_meta_records_the_absent_reasoning_effort(tmp_path: Path) -> None:
    """Прогон без режима рассуждения записывает `None`, а не выдуманное значение."""
    directory = corpus(tmp_path)

    meta = build_run_meta(settings_for(), directory, architecture="graph", now=NOW)

    assert meta.reasoning_effort is None
    assert asdict(meta)["reasoning_effort"] is None
