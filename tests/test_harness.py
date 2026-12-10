"""Контракт T-23: матрица прогонов offline, сводка и «не определено» без нулей."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from eval import harness as h

ROOT = Path(__file__).resolve().parents[1]


def config_for(tmp_path: Path, **overrides: object) -> h.Config:
    values: dict[str, object] = {
        "prompt_version": "v1",
        "repeats": 1,
        "architectures": ["graph"],
        "scenarios": ["S1"],
        "models": ["deepseek-flash"],
        "scenarios_dir": ROOT / "data" / "scenarios",
        "gold_dir": ROOT / "data" / "gold",
        "fixtures_dir": ROOT / "data" / "fixtures" / "llm",
        "results_dir": tmp_path / "results",
    }
    values.update(overrides)
    return h.Config(**values)


def run(config: h.Config) -> list[h.ScenarioRun]:
    return h.run_matrix(config, offline=True)


# --- конфигурация ---------------------------------------------------------


def test_default_config_names_three_models_and_three_scenarios() -> None:
    config = h.load_config(ROOT / "eval" / "configs" / "default.yaml")

    assert config.models == ["deepseek-flash", "qwen-plus", "mimo-pro"]
    assert config.scenarios == ["S1", "S2", "S3"]
    assert config.repeats >= 1


def test_config_rejects_unknown_model(tmp_path: Path) -> None:
    with pytest.raises(h.HarnessError, match="реестр"):
        run(config_for(tmp_path, models=["gpt-9-imaginary"]))


def test_config_rejects_zero_repeats(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        config_for(tmp_path, repeats=0)


# --- метрики по сценариям -------------------------------------------------


def test_mature_scenario_keeps_extraction_metrics_and_undefined_assessment(
    tmp_path: Path,
) -> None:
    (row,) = run(config_for(tmp_path))

    assert row.scenario == "S1"
    assert row.metrics["entity_f1"] == 1.0
    assert row.metrics["relation_f1"] == 1.0
    assert row.metrics["entity_precision"] == 1.0
    # У зрелого контура нет положительных ассертов: полнота не определена,
    # а не «ноль» — ноль означал бы «агент ничего не нашёл из того, что должен».
    assert row.value("finding_recall") is None
    assert "finding_recall" in row.metrics_undefined
    assert "citation_cov" in row.metrics_undefined


def test_signals_scenario_matches_all_expected_findings(tmp_path: Path) -> None:
    (row,) = run(config_for(tmp_path, scenarios=["S2"]))

    assert row.metrics["finding_recall"] == 1.0
    assert row.metrics["finding_precision"] == 1.0
    # Gold есть только у S1: для S2 извлечение не оценивается.
    assert row.value("entity_f1") is None
    assert "entity_f1" in row.metrics_undefined


def test_traps_scenario_produces_findings_and_survives_failed_explanations(
    tmp_path: Path,
) -> None:
    (row,) = run(config_for(tmp_path, scenarios=["S3"]))

    assert row.findings == 6
    assert row.metrics["finding_recall"] == 1.0
    # Объяснения могут отказать (нет фикстуры) — прогон от этого не падает.
    assert row.explanations_failed >= 0
    for name in ("citation_cov", "unsupported_rate"):
        assert name in row.metrics or name in row.metrics_undefined


def test_every_metric_is_either_a_number_or_explicitly_undefined(tmp_path: Path) -> None:
    rows = run(config_for(tmp_path, scenarios=["S1", "S2", "S3"]))

    for row in rows:
        for name, value in row.metrics.items():
            assert value is not None, f"{row.scenario}: {name} попал в метрики как None"
            assert value >= 0.0 or name in {"tokens_in", "tokens_out", "usd"}
        assert not set(row.metrics) & set(row.metrics_undefined)
        for name in row.metrics_undefined:
            assert name not in row.metrics


# --- повторы --------------------------------------------------------------


def test_repeats_get_distinct_runs_and_identical_findings(tmp_path: Path) -> None:
    rows = run(config_for(tmp_path, scenarios=["S2"], repeats=2))

    assert [row.repeat for row in rows] == [1, 2]
    assert rows[0].run_id != rows[1].run_id
    assert rows[0].metrics["stability"] == 1.0
    assert rows[0].metrics["finding_recall"] == rows[1].metrics["finding_recall"]


def test_single_run_has_no_stability_and_no_repeat_suffix(tmp_path: Path) -> None:
    (row,) = run(config_for(tmp_path))

    assert row.repeat == 0
    assert "__r" not in row.run_id
    assert "stability" in row.metrics_undefined


# --- архитектуры ----------------------------------------------------------


def test_llm_only_architecture_is_rejected_until_baseline_exists(tmp_path: Path) -> None:
    with pytest.raises(h.HarnessError, match="llm_only"):
        run(config_for(tmp_path, architectures=["llm_only"]))


# --- сводка ---------------------------------------------------------------


def test_summary_rows_keep_the_eighteen_fixed_columns(tmp_path: Path) -> None:
    rows = run(config_for(tmp_path, scenarios=["S1"]))

    summary = h.summary_rows(rows)

    assert len(summary) == 1
    assert list(summary[0]) == list(h.SUMMARY_COLUMNS)
    assert len(h.SUMMARY_COLUMNS) == 18
    assert summary[0]["scenario"] == "S1"
    assert summary[0]["entity_f1"] == 1.0
    assert summary[0]["finding_recall"] == ""


def test_summary_csv_is_readable_and_keeps_empty_cells(tmp_path: Path) -> None:
    rows = run(config_for(tmp_path, scenarios=["S1"]))
    text = h.summary_csv(rows)

    table = list(csv.DictReader(io.StringIO(text)))

    assert text.splitlines()[0].split(",") == list(h.SUMMARY_COLUMNS)
    assert len(table) == 1
    assert table[0]["entity_f1"] == "1.0"
    assert table[0]["finding_precision"] == ""


def test_run_matrix_writes_summary_and_per_run_files(tmp_path: Path) -> None:
    config = config_for(tmp_path, scenarios=["S1"])

    rows = run(config)

    assert (config.results_dir / "summary.csv").is_file()
    run_meta = config.results_dir / rows[0].run_id / "run.json"
    assert run_meta.is_file()
    assert (config.results_dir / rows[0].run_id / "extractions.json").is_file()


# --- цена -----------------------------------------------------------------


def test_offline_run_reports_registry_cost_and_real_latency_keys(tmp_path: Path) -> None:
    (row,) = run(config_for(tmp_path))

    # Стоимость считается по реестру из токенов фикстур, а не берётся из ответа.
    assert row.metrics["usd"] >= 0.0
    assert row.metrics["tokens_in"] > 0
    assert row.metrics["latency_p50_ms"] is not None
    assert row.metrics["latency_p95_ms"] is not None
