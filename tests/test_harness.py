"""Контракт T-23: матрица прогонов offline, сводка и «не определено» без нулей."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from agent.llm.client import LLMClient, LlmResponse, LLMResponseError, RecordedClient
from agent.pricing import load_registry
from eval import harness as h

ROOT = Path(__file__).resolve().parents[1]
LLM_FIXTURES = ROOT / "data" / "fixtures" / "llm"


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


def test_ab_config_runs_both_architectures_on_the_same_models() -> None:
    graph = h.load_config(ROOT / "eval" / "configs" / "default.yaml")
    ab = h.load_config(ROOT / "eval" / "configs" / "ab.yaml")

    assert ab.architectures == ["graph", "llm_only"]
    assert ab.models == graph.models and ab.scenarios == graph.scenarios
    assert ab.repeats == graph.repeats
    assert ab.results_dir == graph.results_dir


def test_config_rejects_unknown_architecture(tmp_path: Path) -> None:
    with pytest.raises(h.HarnessError, match="graph\\|llm_only"):
        run(config_for(tmp_path, architectures=["rag"], scenarios=["S1"]))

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
    # Правилу есть что оценивать, поэтому покрытие — измеренная величина, а не «undefined».
    assert "coverage" not in row.metrics_undefined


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

    assert row.findings == 5
    assert row.metrics["finding_recall"] == 1.0
    # Объяснения могут отказать (нет фикстуры) — прогон от этого не падает. Здесь
    # каталог `explain-v1/S3` есть, поэтому отказов обязан быть ровно ноль.
    assert row.explanations_failed == 0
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


def test_llm_only_offline_needs_recorded_answers(tmp_path: Path) -> None:
    with pytest.raises(h.HarnessError, match="llm-only-v1"):
        run(config_for(tmp_path, architectures=["llm_only"], scenarios=["S2"]))


class Stub:
    """Подмена клиента на один сценарий: ветка A делает ровно один запрос."""

    def __init__(self, answer: dict[str, object]) -> None:
        self.answer = answer
        self.calls = 0

    def json(self, *, system: str, user: str, schema: dict[str, object], request_id: str):
        self.calls += 1
        from agent.llm.client import LlmResponse

        return LlmResponse(
            data=self.answer, model="stub", tokens_in=9000, tokens_out=400, usd=0.0, seconds=1.5
        )


def baseline_answer(*findings: dict[str, object]) -> dict[str, object]:
    return {"findings": list(findings), "notes": []}


def baseline_finding(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "rule": "FSTEC17-IAF.1",
        "asset": "asset:db-pdn-s2",
        "severity": "high",
        "status": "failed",
        "text": "Второй фактор для удалённого доступа к базе ПДн не подтверждён.",
        "cites": ["doc:policy-2025#c00"],
    }
    payload.update(overrides)
    return payload


def test_llm_only_matrix_keeps_graph_metrics_undefined(tmp_path: Path) -> None:
    from eval.dataset import load_expected

    expected = load_expected("S2", scenarios_dir=ROOT / "data" / "scenarios")
    wanted = expected[0]
    stub = Stub(
        baseline_answer(
            baseline_finding(rule=wanted.rule, asset=wanted.asset, severity=wanted.severity)
        )
    )

    runs = h.run_matrix(
        config_for(tmp_path, architectures=["llm_only"], scenarios=["S2"]),
        offline=True,
        client=stub,
    )

    assert stub.calls == 1
    (only,) = runs
    assert only.architecture == "llm_only"
    assert "__llm_only__" in only.run_id
    assert only.metrics["finding_recall"] > 0
    for name in ("entity_f1", "relation_f1", "source_acc", "trace_depth"):
        assert only.value(name) is None
        assert name in only.metrics_undefined


def test_ab_matrix_keeps_the_two_architectures_apart(tmp_path: Path) -> None:
    config = config_for(tmp_path, architectures=["graph", "llm_only"], scenarios=["S2"])

    runs = h.run_matrix(config, offline=True, client=Stub(baseline_answer()))

    archs = [item.architecture for item in runs]
    assert archs == ["graph", "llm_only"]
    assert len({item.run_id for item in runs}) == 2
    assert h.summary_csv(runs).count("\n") == 3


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
    """Стоимость прогона — тариф реестра на токенах прогона, а не поле `usd` ответа.

    Поле `usd` в записанных ответах есть, и подставить в него 999 тривиально. Числа
    ручные: 14 000 токенов на входе и 4 200 на выходе по тарифу deepseek-flash
    (24,89 и 99,55 ₽/Мток, курс 83,7995) — 0,7666 ₽, то есть 0,009148 $.
    """
    fixtures = tmp_path / "llm"
    copy_catalog(fixtures, "extract-v1", "S1", usd=999.0)

    (row,) = run(config_for(tmp_path, fixtures_dir=fixtures))

    assert row.metrics["tokens_in"] == 14000.0
    assert row.metrics["tokens_out"] == 4200.0
    assert row.metrics["usd"] == pytest.approx(0.009148, abs=1e-6)
    assert row.metrics["latency_p50_ms"] == 3100.0
    assert row.metrics["latency_p95_ms"] == 3100.0


# --- живой путь: имя модели на проводе ------------------------------------


class _FakeUsage:
    prompt_tokens = 120
    completion_tokens = 30


class _FakeChoice:
    def __init__(self, content: str) -> None:
        self.message = type("_M", (), {"content": content})()


class _FakeResponse:
    def __init__(self, content: str) -> None:
        self.choices = [_FakeChoice(content)]
        self.usage = _FakeUsage()


def live_answer() -> str:
    return json.dumps({"findings": [], "notes": []})


def test_live_run_sends_provider_model_id_not_the_registry_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """В реестре модель зовётся `deepseek-flash`, у провайдера — `deepseek-v4.1-flash`."""
    import litellm

    seen: dict[str, object] = {}

    def fake_completion(**kwargs: object) -> _FakeResponse:
        seen.update(kwargs)
        return _FakeResponse(live_answer())

    monkeypatch.setattr(litellm, "completion", fake_completion)
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.0, raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")

    runs = h.run_matrix(
        config_for(tmp_path, architectures=["llm_only"], scenarios=["S2"]), offline=False
    )

    assert seen["model"] == "openai/deepseek-v4.1-flash", "api_id + префикс провайдера"
    assert seen["api_base"] == "https://api.airub.ru/v1"
    assert "__deepseek-flash__" in runs[0].run_id


def test_both_architectures_ask_the_provider_by_api_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    config = config_for(tmp_path)
    registry = h._registry(config)

    extract, explain = h._clients(config, registry, "deepseek-flash", offline=False, scenario="S2")

    assert extract._model == "deepseek-v4.1-flash"
    assert explain._model == "deepseek-v4.1-flash"
    assert registry["deepseek-flash"].api_id == "deepseek-v4.1-flash"


def test_offline_clients_read_recorded_answers(tmp_path: Path) -> None:
    config = config_for(tmp_path)

    extract, explain = h._clients(
        config, h._registry(config), "deepseek-flash", offline=True, scenario="S2"
    )

    assert extract.__class__.__name__ == "RecordedClient"
    assert explain.__class__.__name__ == "RecordedClient"


def copy_catalog(
    fixtures: Path,
    catalog: str,
    scenario: str,
    *,
    tokens_in: int | None = None,
    tokens_out: int | None = None,
    seconds: float | None = None,
    usd: float | None = None,
    blank: bool = False,
    break_nth: int | None = None,
) -> int:
    """Копия каталога записанных ответов с известным учётом; возвращает число файлов.

    Учёт нужен свой, а не настоящий: в `explain-v1` токены и время записаны нулями,
    поэтому потерю ветки объяснений на боевых фикстурах не увидеть в принципе.
    """
    target = fixtures / catalog / scenario
    target.mkdir(parents=True, exist_ok=True)
    files = sorted((LLM_FIXTURES / catalog / scenario).glob("*.json"))
    assert files, f"каталог {catalog}/{scenario} пуст"
    for index, path in enumerate(files):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if tokens_in is not None:
            payload["tokens_in"] = tokens_in
        if tokens_out is not None:
            payload["tokens_out"] = tokens_out
        if seconds is not None:
            payload["seconds"] = seconds
        if usd is not None:
            payload["usd"] = usd
        if blank:
            payload["data"]["entities"] = []
            payload["data"]["relations"] = []
        if break_nth == index:
            payload["data"]["entities"] = "не список"
        (target / path.name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return len(files)


def tamper_catalog(source: Path, target: Path, version: str) -> str:
    """Копия каталога записанных ответов под другой версией промпта; возвращает id запроса."""
    target.mkdir(parents=True, exist_ok=True)
    request_id = ""
    for item in sorted(source.glob("*.json")):
        payload = json.loads(item.read_text(encoding="utf-8"))
        payload["prompt_version"] = version
        request_id = str(payload["request_id"])
        (target / item.name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return request_id


def test_offline_clients_refuse_answers_of_another_prompt(tmp_path: Path) -> None:
    """Офлайн-пара читает каждый свой каталог, а не «любой файл с нужным id» (F-35).

    Ответы экстрактора и объяснителя различаются только каталогом: `request_id` в обоих
    выглядит правдоподобно. Если клиент не назовёт версию промпта, объяснение из
    `explain-v1` начнёт обслуживать извлечение, и харнест этого не заметит.
    """
    fixtures = tmp_path / "llm"
    extraction = tamper_catalog(
        LLM_FIXTURES / "extract-v1" / "S3", fixtures / "extract-v1" / "S3", "extract-v9"
    )
    explanation = tamper_catalog(
        LLM_FIXTURES / "explain-v1" / "S3", fixtures / "explain-v1" / "S3", "explain-v9"
    )
    config = config_for(tmp_path, fixtures_dir=fixtures, scenarios=["S3"])

    extract, explain = h._clients(
        config, h._registry(config), "deepseek-flash", offline=True, scenario="S3"
    )

    with pytest.raises(LLMResponseError, match="extract-v9"):
        extract.json(system="s", user="u", schema={}, request_id=extraction)
    with pytest.raises(LLMResponseError, match="explain-v9"):
        explain.json(system="s", user="u", schema={}, request_id=explanation)


# --- фикстуры ветки A ------------------------------------------------------


def test_recording_with_many_models_is_refused(tmp_path: Path) -> None:
    config = config_for(tmp_path, architectures=["llm_only"], scenarios=["S2"])
    config = config.model_copy(
        update={
            "models": ["deepseek-flash", "qwen-plus"],
            "record_fixtures": True,
            "fixtures_dir": tmp_path / "fixtures",
        }
    )

    with pytest.raises(h.HarnessError) as info:
        h.run_matrix(config, offline=False)

    assert "по одной модели" in str(info.value)


def llm_only_recording(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> h.Config:
    """Конфиг живой ветки A с заглушкой сети: прогон обязан записать ответ в песочницу."""
    import litellm

    monkeypatch.setattr(
        litellm,
        "completion",
        lambda **_: _FakeResponse(json.dumps({"findings": [], "notes": []})),
    )
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.0, raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    config = config_for(tmp_path, architectures=["llm_only"], scenarios=["S2"], repeats=1)
    return config.model_copy(
        update={"record_fixtures": True, "fixtures_dir": tmp_path / "fixtures"}
    )


def test_live_llm_only_run_records_a_replayable_fixture(tmp_path: Path, monkeypatch) -> None:
    config = llm_only_recording(tmp_path, monkeypatch)

    h.run_matrix(config, offline=False)

    from eval.baselines.llm_only import PROMPT_VERSION

    written = list((Path(config.fixtures_dir) / PROMPT_VERSION / "S2").glob("*.json"))

    assert len(written) == 1
    assert json.loads(written[0].read_text())["request_id"].startswith("llm-only:S2")
    # и офлайн-прогон этой же ветки теперь читается без сети
    offline = h.run_matrix(
        config.model_copy(update={"record_fixtures": False}), offline=True, client=None
    )
    assert offline[0].metrics["schema_validity"] == 1.0


def test_offline_llm_only_refuses_an_answer_of_another_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ветка A офлайн читает только ответ своей подсказки (F-35).

    Ответ в ветке A один на сценарий, и `request_id` у него всегда `llm-only:S2…`:
    без сверки версии промпта ответ другой подсказки сошёл бы за свежий прогон.
    Отказ доходит как `LLMResponseError` — то, как прогон его оформляет, разбор
    кодов отказа (`P-18`), а не этой правки.
    """
    from eval.baselines.llm_only import PROMPT_VERSION

    config = llm_only_recording(tmp_path, monkeypatch)
    assert h.run_matrix(config, offline=False)
    written = list((Path(config.fixtures_dir) / PROMPT_VERSION / "S2").glob("*.json"))
    assert len(written) == 1
    body = json.loads(written[0].read_text(encoding="utf-8"))
    body["prompt_version"] = "llm-only-v9"
    written[0].write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(LLMResponseError, match="llm-only-v9"):
        h.run_matrix(
            config.model_copy(update={"record_fixtures": False}), offline=True, client=None
        )


# --- учёт прогона ----------------------------------------------------------


def test_repeats_ask_the_model_again_rather_than_the_cache(tmp_path: Path) -> None:
    """Повтор измерения обязан снова спросить модель, а не прочитать кэш прогона.

    Кэш лежит в общем каталоге результатов, поэтому при включённом кэше второй повтор
    ячейки получает ответ из кэша: нули в токенах и задержках при `stability == 1.0` —
    копия первого ответа засчитывается как независимое измерение, набор зелёный.
    """
    rows = run(config_for(tmp_path, scenarios=["S2"], repeats=2))

    assert [row.repeat for row in rows] == [1, 2]
    for row in rows:
        assert row.metrics["tokens_in"] == 9600.0, f"повтор {row.repeat}: ответ взят из кэша"
        assert row.metrics["tokens_out"] == 2560.0
        assert row.metrics["usd"] == pytest.approx(0.005893, abs=1e-6)
        assert row.metrics["latency_p50_ms"] == 3400.0, "задержка повтора не потеряна"


def test_run_meters_both_branches_of_the_graph(tmp_path: Path) -> None:
    """Токены, время и цена объяснений входят в учёт наравне с извлечением.

    Метр объяснений собирается отдельно и складывается с метром извлечения. Если
    сложение убрать, в сводку попадут только токены извлечения — на боевых фикстурах
    это не видно, потому что учёт в `explain-v1` записан нулями. Здесь учёт обеих
    веток задан руками: 13 × 1000 токенов на входе и по 200 на каждое объяснение.
    """
    fixtures = tmp_path / "llm"
    extracted = copy_catalog(
        fixtures, "extract-v1", "S3", tokens_in=1000, tokens_out=100, seconds=1.0
    )
    copy_catalog(fixtures, "explain-v1", "S3", tokens_in=200, tokens_out=50, seconds=9.0)

    (row,) = run(config_for(tmp_path, fixtures_dir=fixtures, scenarios=["S3"]))

    assert row.findings == 5 and row.explanations_failed == 0
    assert row.metrics["tokens_in"] == float(extracted * 1000 + row.findings * 200)
    assert row.metrics["tokens_out"] == float(extracted * 100 + row.findings * 50)
    assert row.metrics["latency_p95_ms"] == 9000.0, "в выборке нет времён объяснений"
    assert row.metrics["usd"] == pytest.approx(0.006, abs=1e-6)


def test_schema_retry_lowers_schema_validity(tmp_path: Path) -> None:
    """Повтор после ошибки схемы виден в метрике, а не «всё прошло с первой попытки».

    Один чанк отвечает невалидно: экстрактор повторяет вызов с тем же `request_id`,
    получает ту же запись и отправляет чанк в карантин. Учёт видит 14 ответов на 13
    запросов, и полнота схемы обязана провиснуть до 1 − 1/14.
    """
    fixtures = tmp_path / "llm"
    copy_catalog(fixtures, "extract-v1", "S3", break_nth=2)

    (row,) = run(config_for(tmp_path, fixtures_dir=fixtures, scenarios=["S3"]))

    assert row.metrics["schema_validity"] == pytest.approx(1 - 1 / 14, abs=1e-4)
    assert row.metrics["schema_validity"] < 1.0


def test_missing_explanations_are_counted_as_failures(tmp_path: Path) -> None:
    """Каталога объяснений нет — отказ каждой находки посчитан числом, а не «>= 0».

    У S2 каталога `explain-v1` нет вовсе: объяснений ноль, и сводка обязана это
    показать. Иначе `explanations_failed` остаётся колонкой, в которую может быть
    записано что угодно.
    """
    (row,) = run(config_for(tmp_path, scenarios=["S2"]))

    assert row.explanations_failed == row.findings == 9
    assert row.value("citation_cov") is None
    assert "citation_cov" in row.metrics_undefined


def test_stability_is_computed_per_scenario(tmp_path: Path) -> None:
    """Стабильность считается по повторам одной ячейки, а не по всей модели.

    Два сценария по два повтора: внутри сценария повторы дают один и тот же набор
    находок, поэтому 1.0. Если группировать только по модели и архитектуре, в одну
    группу попадут прогоны S2 и S3 с разными наборами находок, и сводка покажет
    нестабильность там, где её нет.
    """
    rows = run(config_for(tmp_path, scenarios=["S2", "S3"], repeats=2))

    assert [(row.scenario, row.repeat) for row in rows] == [
        ("S2", 1),
        ("S2", 2),
        ("S3", 1),
        ("S3", 2),
    ]
    assert {row.findings for row in rows} == {5, 9}, "сценарии дают разные наборы находок"
    for row in rows:
        assert row.metrics["stability"] == 1.0, f"{row.scenario}: группа смешана с другим сценарием"


def test_unassessed_contour_leaves_coverage_undefined(tmp_path: Path) -> None:
    """Нечего оценивать — покрытие «не определено», а не 0%.

    Корпус, из которого не извлечено ни одного факта: граф пустой, строк чек-листа
    ноль. Ноль в сводке читался бы как «агент не закрыл ни одного требования», хотя
    измерять было нечего.
    """
    fixtures = tmp_path / "llm"
    copy_catalog(fixtures, "extract-v1", "S1", blank=True)

    (row,) = run(config_for(tmp_path, fixtures_dir=fixtures))

    assert row.findings == 0
    assert "coverage" in row.metrics_undefined
    assert row.value("coverage") is None


# --- потолок трат ----------------------------------------------------------

LIVE_MODEL = "deepseek-flash"


class _Usage:
    def __init__(self, prompt_tokens: int, completion_tokens: int) -> None:
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens


class _Reply:
    def __init__(self, content: str, usage: _Usage) -> None:
        self.choices = [_FakeChoice(content)]
        self.usage = usage


class ExplainCounter:
    """Счётчик вызовов объяснений: за пределом бюджета до них дойти не должно."""

    def __init__(self) -> None:
        self.calls = 0

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls += 1
        raise AssertionError(f"объяснение ушло в сеть за пределом бюджета: {request_id}")


class AnswerCounter:
    """Обёртка офлайн-клиента: считает вызовы, ответы отдаёт как есть."""

    def __init__(self, inner: LLMClient) -> None:
        self.inner = inner
        self.calls = 0

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls += 1
        return self.inner.json(system=system, user=user, schema=schema, request_id=request_id)


def fake_provider(
    monkeypatch: pytest.MonkeyPatch, *, tokens_in: int, tokens_out: int
) -> list[dict[str, object]]:
    """Подмена `litellm.completion`: в списке — каждый реально ушедший запрос."""
    import litellm

    seen: list[dict[str, object]] = []

    def completion(**kwargs: object) -> _Reply:
        seen.append(kwargs)
        return _Reply(live_answer(), _Usage(tokens_in, tokens_out))

    monkeypatch.setattr(litellm, "completion", completion)
    monkeypatch.setattr(litellm, "completion_cost", lambda **_: 0.0, raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    return seen


def tokens_for_usd(usd: float) -> int:
    """Токены входа, которые делают вызов дороже `usd`.

    Запас в тысячу токенов: `cost_usd` округляет до микродоллара, и ровно посчитанное
    число токенов дало бы стоимость, равную `usd`, а не большую неё.
    """
    registry = load_registry()
    price = registry[LIVE_MODEL]
    tokens = round(usd * 1_000_000 * registry.rub_per_usd / price.rub_in) + 1_000
    assert registry.cost_usd(LIVE_MODEL, tokens_in=tokens, tokens_out=0) > usd
    return tokens


def test_live_matrix_refuses_before_the_first_request_when_the_budget_is_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`LIVE_BUDGET_USD=0` — матрица не отправляет ни одного запроса и называет сумму."""
    seen = fake_provider(monkeypatch, tokens_in=1_000, tokens_out=64)
    monkeypatch.setenv("LIVE_BUDGET_USD", "0")

    with pytest.raises(h.HarnessError) as error:
        h.run_matrix(
            config_for(tmp_path, architectures=["llm_only"], scenarios=["S2"]), offline=False
        )

    assert seen == [], f"матрица успела потратиться: {len(seen)} запросов"
    assert "$0.000000" in str(error.value), f"в отказе нет предела: {error.value}"


def test_nonsense_budget_stops_the_live_matrix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Неразобранное `LIVE_BUDGET_USD` — отказ, а не тихий ноль и не «считаем без предела»."""
    seen = fake_provider(monkeypatch, tokens_in=1_000, tokens_out=64)
    monkeypatch.setenv("LIVE_BUDGET_USD", "две тысячи")

    with pytest.raises(h.HarnessError) as error:
        h.run_matrix(
            config_for(tmp_path, architectures=["llm_only"], scenarios=["S2"]), offline=False
        )

    assert seen == [], "предел не разобран, но запросы ушли в сеть"
    assert "LIVE_BUDGET_USD" in str(error.value), f"отказ не называет переменную: {error.value}"


def test_live_matrix_stops_at_the_experiment_budget_of_the_protocol(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Предел на прогон перебит, но бюджет эксперимента $50 из `docs/12` держится.

    Один прогон стоит больше $60: он проходит (предел на прогон поднят до $100),
    второй обязан быть остановлен — и отказ обязан назвать, чей предел кончился.
    """
    seen = fake_provider(monkeypatch, tokens_in=tokens_for_usd(60.0), tokens_out=0)
    monkeypatch.setenv("LIVE_BUDGET_USD", "100")

    with pytest.raises(h.HarnessError) as error:
        h.run_matrix(
            config_for(tmp_path, architectures=["llm_only"], scenarios=["S2"], repeats=2),
            offline=False,
        )

    assert len(seen) == 1, f"бюджет эксперимента сработал на {len(seen)}-м запросе"
    assert "эксперимент" in str(error.value), f"отказ не называет предел: {error.value}"


def test_live_explanations_pay_from_the_same_budget_as_extraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Объяснения платят из того же бюджета прогона, что и извлечение: отдельного счёта нет.

    Каждый чанк засчитан по $2, предел — «столько, сколько потрачено до последнего чанка,
    плюс $1». Тогда извлечение проходит весь (перед последним чанком до предела не хватает
    доллара, а вызов оценён в цент), а объяснение обязано быть остановлено: к его моменту
    счётчик уже на $2 выше предела. Если бы у объяснения был свой отдельный счётчик, оно
    прошло бы (цент меньше предела в $20+) — на этом различии тест и ловит.

    Клиентов подменяет фабрика харнеста: публичного способа подставить пару клиентов
    ветки `graph` нет, а проверять нужно именно учёт стадий, а не сборку клиентов.
    """
    fixtures = tmp_path / "llm"
    chunks = copy_catalog(fixtures, "extract-v1", "S2", tokens_in=tokens_for_usd(2.0), tokens_out=0)
    per_call = load_registry().cost_usd(LIVE_MODEL, tokens_in=tokens_for_usd(2.0), tokens_out=0)
    extract = AnswerCounter(
        RecordedClient(fixtures / "extract-v1" / "S2", prompt_version="extract-v1")
    )
    explain = ExplainCounter()
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    monkeypatch.setenv("LIVE_BUDGET_USD", f"{(chunks - 1) * per_call + 1.0:.6f}")
    monkeypatch.setattr(h, "_clients", lambda *args, **kwargs: (extract, explain))

    with pytest.raises(h.HarnessError) as error:
        h.run_matrix(config_for(tmp_path, fixtures_dir=fixtures, scenarios=["S2"]), offline=False)

    assert extract.calls == chunks, f"извлечение остановилось раньше: {extract.calls} вызовов"
    message = str(error.value)
    assert "fnd:" in message, f"остановлено не объяснение, а извлечение: {message}"
    assert "предел" in message, f"отказ не называет предел: {message}"
    assert "эксперимент" not in message, f"сработал не тот предел: {message}"


def test_live_graph_run_pays_into_the_experiment_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ветка `graph` тоже платит в бюджет эксперимента $50, а не только в свой лимит.

    Предел на прогон поднят до $100, каждый чанк засчитан по $12. На шестом чанке
    траты матрицы выходят за $50, и остановиться прогон обязан по пределу эксперимента:
    если ветка `graph` в него не платит, «бюджет эксперимента» существует только для
    ветки A, а её в боевой матрице меньшинство.
    """
    fixtures = tmp_path / "llm"
    copy_catalog(fixtures, "explain-v1", "S3", tokens_in=0, tokens_out=0)
    copy_catalog(fixtures, "extract-v1", "S3", tokens_in=tokens_for_usd(12.0), tokens_out=0)
    extract = AnswerCounter(
        RecordedClient(fixtures / "extract-v1" / "S3", prompt_version="extract-v1")
    )
    explain = AnswerCounter(
        RecordedClient(fixtures / "explain-v1" / "S3", prompt_version="explain-v1")
    )
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    monkeypatch.setenv("LIVE_BUDGET_USD", "100")
    monkeypatch.setattr(h, "_clients", lambda *args, **kwargs: (extract, explain))

    with pytest.raises(h.HarnessError) as error:
        h.run_matrix(config_for(tmp_path, fixtures_dir=fixtures, scenarios=["S3"]), offline=False)

    assert extract.calls == 5, f"предел эксперимента сработал на {extract.calls}-м чанке"
    assert explain.calls == 0, "объяснения начались после отказа"
    assert "эксперимент" in str(error.value), f"отказ не по бюджету эксперимента: {error.value}"


def test_offline_matrix_ignores_the_live_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Записанные ответы — не деньги: нулевой предел не ломает офлайн-матрицу.

    Проверяются обе точки, где офлайн-клиент проходит рядом с обёрткой предела: объяснения
    граф-ветки и ветка A. Навесь обёртку ещё и на `recorded` — и нулевой `LIVE_BUDGET_USD`
    убьёт прогон, в котором тратить нечего, а офлайн контур и есть штатная `make eval`.
    """
    monkeypatch.setenv("LIVE_BUDGET_USD", "0")

    graph = run(config_for(tmp_path, scenarios=["S3"]))[0]
    stub = Stub(baseline_answer(baseline_finding()))
    branch_a = h.run_matrix(
        config_for(tmp_path, architectures=["llm_only"], scenarios=["S2"]),
        offline=True,
        client=stub,
    )[0]

    assert (graph.findings, graph.explanations_failed) == (5, 0), (
        f"граф-прогон не дошёл до объяснений: {graph.findings} находок, "
        f"отказов {graph.explanations_failed}"
    )
    assert stub.calls == 1, f"ветка A не дошла до модели: {stub.calls} вызовов"
    assert branch_a.architecture == "llm_only" and branch_a.metrics
