"""Матрица прогонов: модель × архитектура × сценарий × повтор.

Здесь сходятся сборка графа, оценка, объяснения и метрики. LLM вызывается только
через `agent.build`/`agent.explain`; всё, что считается, считается в `eval.metrics`
по готовому графу и находкам (`AGENTS.md`, границы модулей).
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import sys
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent.assess import assess
from agent.build import BuildBudget, build_scenario
from agent.explain import ExplainError, build_subgraph, explain
from agent.llm.client import (
    LiteLLMClient,
    LLMClient,
    LlmResponse,
    RecordedClient,
    RecordingClient,
)
from agent.models import Explanation, ExtractionResult, Finding
from agent.pricing import (
    DEFAULT_REGISTRY,
    EXPERIMENT_BUDGET_USD,
    BudgetedClient,
    PricingError,
    Registry,
    SpendLedger,
    live_budget_usd,
    load_registry,
)
from agent.runmeta import RULES_PATH
from agent.settings import Settings
from agent.store import GraphStore, open_store
from eval import metrics as m
from eval.baselines.llm_only import PROMPT_VERSION, BaselineError, run_llm_only
from eval.dataset import ExpectedFinding, load_expected, match
from rules.compile import compile_file

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "eval" / "configs" / "default.yaml"

SUMMARY_COLUMNS = (
    "run_id",
    "architecture",
    "model",
    "scenario",
    "entity_f1",
    "relation_f1",
    "source_acc",
    "finding_recall",
    "finding_precision",
    "severity_acc",
    "citation_cov",
    "unsupported_rate",
    "latency_p50_ms",
    "latency_p95_ms",
    "usd",
    "tokens_in",
    "tokens_out",
    "stability",
)


ARCHITECTURES = ("graph", "llm_only")


class HarnessError(Exception):
    """Матрица не собрана: конфиг, реестр или архитектура не готовы к прогону."""


class Config(BaseModel):
    """Что прогонять: сценарии, модели, архитектуры и число повторов."""

    model_config = ConfigDict(extra="forbid")

    prompt_version: str = "v1"
    repeats: int = Field(default=1, ge=1)
    architectures: list[str] = Field(default_factory=lambda: ["graph"])
    scenarios: list[str] = Field(default_factory=list)
    models: list[str] = Field(default_factory=list)
    scenarios_dir: Path = ROOT / "data" / "scenarios"
    gold_dir: Path = ROOT / "data" / "gold"
    fixtures_dir: Path = ROOT / "data" / "fixtures" / "llm"
    results_dir: Path = ROOT / "eval" / "results"
    registry: Path = DEFAULT_REGISTRY
    record_fixtures: bool = False
    # режим рассуждения reasoning-моделей (ADR-0017); None — не отправлять параметр
    reasoning_effort: str | None = None


@dataclass
class MeteredClient:
    """Обёртка над клиентом LLM: считает вызовы, токены, время и повторы схемы."""

    inner: LLMClient
    registry: Registry | None = None
    model: str | None = None
    calls: list[str] = field(default_factory=list)
    seconds: list[float] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0

    def json(
        self, *, system: str, user: str, schema: dict[str, Any], request_id: str
    ) -> LlmResponse:
        response = self.inner.json(system=system, user=user, schema=schema, request_id=request_id)
        self.calls.append(request_id)
        self.seconds.append(float(response.seconds))
        self.tokens_in += int(response.tokens_in)
        self.tokens_out += int(response.tokens_out)
        return response

    @property
    def answers(self) -> int:
        """Сколько ответов получено: учитываются и повторы после ошибки схемы."""
        return len(self.calls)

    @property
    def retried(self) -> int:
        """Вызовы с уже встречавшимся `request_id`—это и есть повтор схемы."""
        seen: set[str] = set()
        repeated = 0
        for request_id in self.calls:
            if request_id in seen:
                repeated += 1
            seen.add(request_id)
        return repeated

    @property
    def usd(self) -> float:
        """Стоимость по реестру: цена провайдера, а не поле ответа."""
        if self.registry is None or self.model is None:
            return 0.0
        return self.registry.cost_usd(
            self.model, tokens_in=self.tokens_in, tokens_out=self.tokens_out
        )


@dataclass
class ScenarioRun:
    """Один прогон сценария: метрики, находки и что осталось неопределённым."""

    run_id: str
    architecture: str
    model: str
    scenario: str
    repeat: int
    metrics: dict[str, float]
    findings: int
    explanations_failed: int
    finding_ids: frozenset[str] = frozenset()
    metrics_undefined: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def value(self, name: str) -> float | None:
        """Значение метрики или `None`, если она «не определена» в этом прогоне."""
        return self.metrics.get(name)


def load_config(path: Path = DEFAULT_CONFIG) -> Config:
    """Прочитать YAML-конфиг матрицы; неизвестное поле — ошибка, а не догадка."""
    source = Path(path)
    try:
        payload = yaml.safe_load(source.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise HarnessError(f"конфиг не прочитан: {source}: {exc}") from exc
    if not isinstance(payload, dict):
        raise HarnessError(f"конфиг {source}: ожидался словарь")
    for key in ("scenarios_dir", "gold_dir", "fixtures_dir", "results_dir"):
        if key in payload:
            payload[key] = (source.parent / payload[key]).resolve()
    if "registry" in payload:
        payload["registry"] = (source.parent / payload["registry"]).resolve()
    try:
        return Config.model_validate(payload)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise HarnessError(f"конфиг {source}: {first['loc']}: {first['msg']}") from exc


def _settings(config: Config, model: str, *, offline: bool) -> Settings:
    return Settings(
        llm_backend="recorded" if offline else "cloud",
        extractor_model=model,
        explainer_model=model,
        base_url=None if offline else _base_url(config),
        api_key=None if offline else _api_key(config, model),
        graph_dir=config.results_dir / "graph",
        runs_dir=config.results_dir,
        fixtures_dir=config.fixtures_dir,
        prompt_version=config.prompt_version,
        reasoning_effort=config.reasoning_effort,
    )


def _registry(config: Config) -> Registry:
    try:
        return load_registry(config.registry)
    except PricingError as exc:
        raise HarnessError(f"реестр цен: {exc}") from exc


def _budget_limit() -> float | None:
    """Предел на прогон из `LIVE_BUDGET_USD` или `docs/12`; `None` — считать нечем."""
    try:
        return live_budget_usd()
    except PricingError as exc:
        raise HarnessError(f"потолок трат: {exc}") from exc


def _cell_ledger(
    limit_usd: float | None,
    parent: SpendLedger | None,
    *,
    scenario: str,
    model: str,
) -> SpendLedger | None:
    """Счётчик одного прогона: свой предел и бюджет эксперимента родителем."""
    if limit_usd is None:
        return None
    return SpendLedger(
        limit_usd=limit_usd, label=f"прогон {scenario} / {model} (docs/12)", parent=parent
    )


def _guarded(
    client: LLMClient,
    registry: Registry,
    model: str,
    ledger: SpendLedger | None,
    settings: Settings,
) -> LLMClient:
    """Потолок трат поверх клиента LLM; без счётчика (`None`) вызовы не считаются."""
    if ledger is None:
        return client
    return BudgetedClient(
        client,
        registry=registry,
        model=model,
        ledger=ledger,
        max_output_tokens=settings.max_output_tokens,
    )


def _base_url(config: Config) -> str:
    payload = yaml.safe_load(config.registry.read_text(encoding="utf-8")) or {}
    base = (payload.get("provider") or {}).get("base_url")
    if not base:
        raise HarnessError("в реестре нет provider.base_url")
    return str(base)


def _wire(registry: Registry, model: str) -> str:
    """Имя модели у провайдера: в реестре оно логическое, на проводе — `api_id`."""
    return registry[model].api_id


def _api_key(config: Config, model: str) -> str:
    price = _registry(config)[model]
    value = os.environ.get(price.api_key_env, "")
    if not value:
        raise HarnessError(f"нет ключа {price.api_key_env} для модели {model}")
    return value


def _gold(config: Config, scenario: str) -> GraphStore:
    store = open_store(backend="memory")
    path = Path(config.gold_dir) / f"{scenario}.ttl"
    if path.is_file():
        store.load(path.read_text(encoding="utf-8"))
    return store


def _store(text: str) -> GraphStore:
    store = open_store(backend="memory")
    store.load(text)
    return store


def _extractions(path: Path) -> list[ExtractionResult]:
    if not path.is_file():
        return []
    import json

    payload = json.loads(path.read_text(encoding="utf-8"))
    return [ExtractionResult.model_validate(item) for item in payload]


def _explain_all(
    store: GraphStore,
    findings: list[Finding],
    client: LLMClient,
    *,
    prompt_version: str,
) -> tuple[list[Explanation], int]:
    """Объяснить находки; отказ модели по одной находке не роняет прогон."""
    explanations: list[Explanation] = []
    failed = 0
    for finding in findings:
        try:
            explanation = explain(
                finding,
                build_subgraph(store, finding),
                client,
                prompt_version=prompt_version,
            )
        except ExplainError as exc:
            failed += 1
            explanations.append(
                Explanation(finding_id=finding.id, summary=str(exc), status="failed")
            )
            continue
        explanations.append(explanation)
    return explanations, failed


def _score(
    config: Config,
    *,
    scenario: str,
    store: GraphStore,
    expected: list[ExpectedFinding],
    findings: list[Finding],
    explanations: list[Explanation],
    meter: MeteredClient,
    extractions: list[ExtractionResult],
    assessed_rows: int = -1,
) -> dict[str, float | None]:
    report = match(findings, expected)
    scores: dict[str, float | None] = {}
    scores.update(m.extraction_scores(_gold(config, scenario), store))
    scores["source_acc"] = m.source_accuracy(extractions)
    scores["schema_validity"] = m.schema_validity(answers=meter.answers, retried=meter.retried)
    scores.update(m.assessment_scores(report, expected))
    scores.update(m.citation_metrics(explanations))
    scores["trace_depth"] = m.trace_depth(store, findings)
    scores.update(m.latency(meter.seconds))
    scores["usd"] = meter.usd
    scores["tokens_in"] = float(meter.tokens_in)
    scores["tokens_out"] = float(meter.tokens_out)
    scores.setdefault("stability", None)
    if assessed_rows == 0:
        scores["coverage"] = None
    return scores


def _one_llm_only(
    config: Config,
    registry: Registry,
    *,
    model: str,
    scenario: str,
    repeat: int | None,
    offline: bool,
    client: LLMClient | None,
    budget_limit: float | None = None,
    experiment: SpendLedger | None = None,
) -> ScenarioRun:
    """Прогон ветки A: один запрос на сценарий, метрики без графа (`docs/05`)."""
    settings = _settings(config, model, offline=offline)
    if client is None:
        if offline:
            client = RecordedClient(
                Path(config.fixtures_dir) / PROMPT_VERSION / scenario,
                prompt_version=PROMPT_VERSION,
            )
        else:
            client = LiteLLMClient(settings, _wire(registry, model))
            if config.record_fixtures:
                client = RecordingClient(
                    client,
                    Path(config.fixtures_dir) / PROMPT_VERSION / scenario,
                    prompt_version=PROMPT_VERSION,
                )
    meter = MeteredClient(inner=client, registry=registry, model=model)
    cell = _cell_ledger(budget_limit, experiment, scenario=scenario, model=model)
    try:
        run = run_llm_only(
            Path(config.scenarios_dir) / scenario,
            settings,
            _guarded(meter, registry, model, cell, settings),
            repeat=repeat,
        )
    except PricingError as exc:
        raise HarnessError(f"{scenario}: потолок трат: {exc}") from exc
    except BaselineError as exc:
        if offline and "фикстуры" in exc.reason:
            raise HarnessError(
                f"{scenario}: ветка llm_only без записанных ответов "
                f"({PROMPT_VERSION}); числа даёт только живой прогон"
            ) from exc
        raise HarnessError(f"{scenario}: ветка llm_only: {exc.reason}") from exc

    expected = load_expected(scenario, scenarios_dir=Path(config.scenarios_dir))
    scores: dict[str, float | None] = {
        # Ни графа, ни извлечения в ветке A нет — считать нечего, и это не ноль.
        "entity_f1": None,
        "relation_f1": None,
        "source_acc": None,
        "trace_depth": None,
    }
    scores.update(m.assessment_scores(match(run.findings, expected), expected))
    scores["schema_validity"] = m.schema_validity(answers=meter.answers, retried=meter.retried)
    scores.update(m.claims_metrics(run.kept_claims, run.dropped_claims))
    scores.update(m.latency(meter.seconds))
    scores["usd"] = meter.usd
    scores["tokens_in"] = float(meter.tokens_in)
    scores["tokens_out"] = float(meter.tokens_out)
    scores.setdefault("stability", None)
    return ScenarioRun(
        run_id=run.run_id,
        architecture="llm_only",
        model=model,
        scenario=run.scenario_id,
        repeat=run.repeat,
        metrics={name: value for name, value in scores.items() if value is not None},
        findings=len(run.findings),
        explanations_failed=0,
        finding_ids=run.finding_ids,
        metrics_undefined=sorted(name for name, value in scores.items() if value is None),
        warnings=list(run.warnings),
    )


def _clients(
    config: Config, registry: Registry, model: str, *, offline: bool, scenario: str
) -> tuple[LLMClient, LLMClient]:
    """Пара клиентов ветки `graph`: offline — записанные ответы, иначе облако по `api_id`."""
    settings = _settings(config, model, offline=offline)
    if offline:
        return (
            RecordedClient(
                Path(config.fixtures_dir) / "extract-v1" / scenario, prompt_version="extract-v1"
            ),
            RecordedClient(
                Path(config.fixtures_dir) / "explain-v1" / scenario, prompt_version="explain-v1"
            ),
        )
    # На провод уходит `api_id` провайдера; логическое имя модели остаётся
    # в `run_id` и в цене по реестру.
    wire = _wire(registry, model)
    return LiteLLMClient(settings, wire), LiteLLMClient(settings, wire)


def _one(
    config: Config,
    registry: Registry,
    *,
    model: str,
    architecture: str,
    scenario: str,
    repeat: int | None,
    offline: bool,
    client: LLMClient | None = None,
    budget_limit: float | None = None,
    experiment: SpendLedger | None = None,
) -> ScenarioRun:
    if architecture not in ARCHITECTURES:
        raise HarnessError(f"архитектура {architecture}: допустимо {'|'.join(ARCHITECTURES)}")
    if architecture == "llm_only":
        return _one_llm_only(
            config,
            registry,
            model=model,
            scenario=scenario,
            repeat=repeat,
            offline=offline,
            client=client,
            budget_limit=budget_limit,
            experiment=experiment,
        )
    settings = _settings(config, model, offline=offline)
    extract_client, explain_client = _clients(
        config, registry, model, offline=offline, scenario=scenario
    )
    # Один счётчик на весь прогон: объяснения платят из того же бюджета, что и извлечение.
    cell = _cell_ledger(budget_limit, experiment, scenario=scenario, model=model)

    meter = MeteredClient(inner=extract_client, registry=registry, model=model)
    try:
        summary = build_scenario(
            Path(config.scenarios_dir) / scenario,
            settings,
            meter,
            repeat=repeat,
            # Кэш выключается всегда: повтор измерения должен снова спросить модель,
            # иначе второй и третий повтор — это копия первого (нулевые токены и время).
            use_cache=False,
            budget=cell,
            price_registry=registry,
        )
    except BuildBudget as exc:
        raise HarnessError(f"{scenario}: {exc.reason}") from exc

    store = _store(summary.graph_path.read_text(encoding="utf-8"))
    result = assess(store, compile_file(RULES_PATH), scenario_id=scenario)
    explain_meter = MeteredClient(inner=explain_client, registry=registry, model=model)
    try:
        explanations, failed = _explain_all(
            store,
            result.findings,
            _guarded(explain_meter, registry, model, cell, settings),
            prompt_version=config.prompt_version,
        )
    except PricingError as exc:
        raise HarnessError(f"{scenario}: потолок трат: {exc}") from exc

    combined = MeteredClient(inner=extract_client, registry=registry, model=model)
    combined.calls = meter.calls + explain_meter.calls
    combined.seconds = meter.seconds + explain_meter.seconds
    combined.tokens_in = meter.tokens_in + explain_meter.tokens_in
    combined.tokens_out = meter.tokens_out + explain_meter.tokens_out

    extractions = _extractions(summary.extractions_path)
    scores = _score(
        config,
        scenario=scenario,
        store=store,
        expected=load_expected(scenario, scenarios_dir=Path(config.scenarios_dir)),
        findings=result.findings,
        explanations=explanations,
        meter=combined,
        extractions=extractions,
        assessed_rows=result.coverage.assessed_rows,
    )
    undefined = [name for name, value in scores.items() if value is None]
    return ScenarioRun(
        run_id=summary.run_id,
        architecture=architecture,
        model=model,
        scenario=scenario,
        repeat=summary.repeat if repeat is not None else 0,
        metrics={name: value for name, value in scores.items() if value is not None},
        findings=len(result.findings),
        explanations_failed=failed,
        finding_ids=frozenset(item.id for item in result.findings),
        metrics_undefined=undefined,
        warnings=list(summary.warnings),
    )


def run_matrix(
    config: Config, *, offline: bool = False, client: LLMClient | None = None
) -> list[ScenarioRun]:
    """Прогнать матрицу и записать `summary.csv` в каталог результатов.

    `client` — подмена клиента для прогонов ветки `llm_only` (тесты и офлайн-стабы):
    ветка A делает один запрос на сценарий, и подменить его там нечем другим.

    Живая матрица идёт под потолком трат `docs/12`: предел на прогон из
    `LIVE_BUDGET_USD` (по умолчанию $2) и общий бюджет эксперимента; превышение
    останавливает матрицу до обращения к сети. Офлайн считается по записанным ответам
    и денег не тратит, поэтому пределы к нему не применяются.
    """
    registry = _registry(config)
    for model in config.models:
        if model not in registry.models:
            known = ", ".join(sorted(registry.models))
            raise HarnessError(f"модели {model!r} нет в реестре; есть: {known}")
    for architecture in config.architectures:
        if architecture not in ARCHITECTURES:
            raise HarnessError(f"архитектура {architecture}: допустимо {'|'.join(ARCHITECTURES)}")
    if config.record_fixtures and len(config.models) > 1:
        raise HarnessError(
            "запись фикстур — по одной модели за прогон: имя файла не содержит модель, "
            "иначе ответы разных моделей смешаются в одном каталоге"
        )

    budget_limit = _budget_limit() if not offline else None
    experiment = (
        None
        if budget_limit is None
        else SpendLedger(limit_usd=EXPERIMENT_BUDGET_USD, label="бюджет эксперимента (docs/12)")
    )

    repeats: list[int | None] = (
        [None] if config.repeats == 1 else list(range(1, config.repeats + 1))
    )
    runs: list[ScenarioRun] = []
    for model in config.models:
        for architecture in config.architectures:
            for scenario in config.scenarios:
                for repeat in repeats:
                    runs.append(
                        _one(
                            config,
                            registry,
                            model=model,
                            architecture=architecture,
                            scenario=scenario,
                            repeat=repeat,
                            offline=offline,
                            client=client,
                            budget_limit=budget_limit,
                            experiment=experiment,
                        )
                    )

    _apply_stability(config, runs)
    results_dir = Path(config.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "summary.csv").write_text(summary_csv(runs), encoding="utf-8", newline="")
    return runs


def _apply_stability(config: Config, runs: list[ScenarioRun]) -> None:
    """Стабильность — по повторам одного сценария и модели, не по всей матрице."""
    groups: dict[tuple[str, str, str], list[ScenarioRun]] = defaultdict(list)
    for run in runs:
        groups[(run.model, run.architecture, run.scenario)].append(run)
    for group in groups.values():
        if len(group) < 2:
            continue
        value = m.stability([set(run.finding_ids) for run in group])
        if value is None:
            continue
        for run in group:
            run.metrics["stability"] = value
            if "stability" in run.metrics_undefined:
                run.metrics_undefined.remove("stability")


def summary_rows(runs: Iterable[ScenarioRun]) -> list[dict[str, str | float | None]]:
    """Строки сводки: 18 фиксированных колонок, пустая ячейка вместо `None`."""
    rows: list[dict[str, str | float | None]] = []
    for run in runs:
        row: dict[str, str | float | None] = {name: None for name in SUMMARY_COLUMNS}
        row["run_id"] = run.run_id
        row["architecture"] = run.architecture
        row["model"] = run.model
        row["scenario"] = run.scenario
        for name in SUMMARY_COLUMNS[4:]:
            value = run.value(name)
            row[name] = "" if value is None else value
        rows.append(row)
    return rows


def summary_csv(runs: Iterable[ScenarioRun]) -> str:
    """CSV сводки: `None` пишется пустой ячейкой, чтобы не путать с нулём."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(SUMMARY_COLUMNS), lineterminator="\n")
    writer.writeheader()
    for row in summary_rows(runs):
        writer.writerow({name: "" if value is None else value for name, value in row.items()})
    return buffer.getvalue()


def main(argv: list[str] | None = None) -> int:
    """CLI: `python -m eval.harness --config ... [--offline]`."""
    parser = argparse.ArgumentParser(prog="python -m eval.harness")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        runs = run_matrix(config, offline=args.offline)
    except HarnessError as exc:
        print(f"прогон не выполнен: {exc}", file=sys.stderr)
        return 2

    print(summary_csv(runs), end="")
    print(f"строк: {len(runs)}; сводка: {Path(config.results_dir) / 'summary.csv'}")
    return 0


__all__ = [
    "ARCHITECTURES",
    "Config",
    "HarnessError",
    "MeteredClient",
    "ScenarioRun",
    "SUMMARY_COLUMNS",
    "load_config",
    "run_matrix",
    "summary_csv",
    "summary_rows",
]


if __name__ == "__main__":
    raise SystemExit(main())
