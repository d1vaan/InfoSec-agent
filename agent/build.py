"""Сборка графа сценария одной командой: ingest → extract → resolve → graph → validate."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from agent.extract import ExtractionError, extract_chunk, extraction_schema
from agent.graph import materialize
from agent.ingest import IngestError, ingest_scenario
from agent.llm.cache import CachedClient, JsonCache
from agent.llm.client import (
    LiteLLMClient,
    LLMClient,
    LLMUnavailable,
    RecordedClient,
    RecordingClient,
)
from agent.models import AdmissionStats, ExtractionResult
from agent.pricing import (
    BudgetedClient,
    PricingError,
    Registry,
    SpendLedger,
    live_budget_usd,
    load_registry,
)
from agent.resolve import AliasTable, ResolveError, resolve
from agent.runmeta import RunMetaError, build_run_meta
from agent.settings import Settings, SettingsError, load_settings
from agent.store import open_store
from agent.validate import ValidateError, apply_quarantine, validate

SCENARIOS_DIR = Path("data") / "scenarios"
MAX_QUARANTINE_SHARE = 0.2

_RECOVERABLE = (ExtractionError, LLMUnavailable)


class BuildError(Exception):
    """Сценарий не собран: входные данные или окружение не годятся."""

    def __init__(self, scenario_id: str, reason: str) -> None:
        super().__init__(f"{scenario_id}: {reason}")
        self.scenario_id = scenario_id
        self.reason = reason


class BuildInvalid(BuildError):
    """Прогон недействителен по правилу протокола (карантин выше порога)."""


class BuildBudget(BuildError):
    """Живой прогон не запускается: цена выше предела `docs/12` или её нельзя узнать."""


class BuildSummary(BaseModel):
    """Что получилось за один прогон сборки."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    run_id: str
    corpus_hash: str
    run_date: date
    documents: int = 0
    chunks: int = 0
    extracted: int = 0
    quarantined_chunks: list[str] = Field(default_factory=list)
    quarantine_share: float = 0.0
    entities: int = 0
    statements: int = 0
    triples: int = 0
    conforms: bool = True
    quarantined_nodes: list[str] = Field(default_factory=list)
    canonical_hash: str
    graph_path: Path
    shacl_path: Path
    extractions_path: Path
    run_meta_path: Path
    warnings: list[str] = Field(default_factory=list)
    repeat: int = 0
    admission: AdmissionStats = Field(default_factory=AdmissionStats)


def _prompt_version(settings: Settings) -> str:
    """Версия промпта экстрактора вместе с префиксом, как имя каталога фикстур."""
    return f"extract-{settings.prompt_version}"


def _paid_client(
    llm: LLMClient,
    settings: Settings,
    *,
    scenario_id: str,
    budget: SpendLedger | None,
    price_registry: Registry | None,
) -> LLMClient:
    """Обернуть клиента в потолок трат: вызов за пределом не должен дойти до сети.

    `recorded` и `local` не оборачиваются: записанные ответы и локальный сервер денег
    не стоят, а модели локального сервера нет в реестре цен облака.
    """
    if settings.llm_backend != "cloud":
        return llm
    ledger = (
        budget
        if budget is not None
        else SpendLedger(limit_usd=live_budget_usd(), label=f"прогон {scenario_id} (docs/12)")
    )
    registry = price_registry if price_registry is not None else load_registry()
    price = registry[settings.extractor_model]
    return BudgetedClient(
        llm,
        registry=registry,
        model=price.name,
        ledger=ledger,
        max_output_tokens=settings.max_output_tokens,
    )


def _extract_all(
    chunks,
    client: LLMClient,
    *,
    prompt_version: str,
) -> tuple[list[ExtractionResult], list[str], list[str], AdmissionStats]:
    """Извлечь факты по чанкам; отказ по чанку не останавливает прогон."""
    schema = extraction_schema()
    extractions: list[ExtractionResult] = []
    quarantined: list[str] = []
    warnings: list[str] = []
    admission = AdmissionStats()

    for chunk in chunks:
        try:
            result = extract_chunk(chunk, client, schema=schema, prompt_version=prompt_version)
        except _RECOVERABLE as exc:
            quarantined.append(chunk.id)
            if isinstance(exc, ExtractionError):
                admission.refused_chunks += 1
            warnings.append(f"chunk_quarantined:{chunk.id}:{exc}")
            continue
        extractions.append(result)
        warnings.extend(f"{chunk.id}:{warning}" for warning in result.warnings)
        if "admission_retried" in result.warnings:
            admission.retried += 1
        admission.dropped_relations += sum(
            1 for item in result.warnings if item.startswith("admission_dropped:rel:")
        )
        admission.dropped_entities += sum(
            1 for item in result.warnings if item.startswith("admission_dropped:entity:")
        )

    return extractions, quarantined, warnings, admission


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_scenario(
    scenario_dir: Path,
    settings: Settings,
    llm: LLMClient,
    *,
    run_date: date | None = None,
    now: datetime | None = None,
    repeat: int | None = None,
    use_cache: bool = True,
    progress: Callable[[str, str], None] | None = None,
    record_dir: Path | None = None,
    budget: SpendLedger | None = None,
    price_registry: Registry | None = None,
) -> BuildSummary:
    """Собрать граф сценария и записать граф, отчёт SHACL, извлечения и паспорт.

    `use_cache=False` — каждый вызов модели идёт в провайдера: живой повтор
    измерения не должен получать ответ из кэша. `repeat` нумерует повторы,
    чтобы они не перезаписывали каталог прогона друг друга. `record_dir` — каталог,
    куда складывать ответы модели в формате фикстур (живой прогон без такой записи
    невоспроизводим: кэш лежит в `eval/results/` и в git не попадает). Первый ответ
    фикстуры не перезаписывается.

    Живой прогон (`llm_backend=cloud`) останавливается до первого обращения к сети,
    если следующий вызов выводит его за предел `docs/12`: `budget` — счётчик более
    крупного контура (его передаёт харнест, чтобы объяснения платили из того же
    бюджета), `price_registry` — реестр цен этого прогона, а не дефолтный файл.
    """
    scenario_dir = Path(scenario_dir)
    notify = progress or (lambda stage, detail: None)
    notify("read", "")
    ingested = ingest_scenario(scenario_dir)
    notify("extract", f"{len(ingested.documents)} док. · {len(ingested.chunks)} фрагм.")
    scenario_id = ingested.manifest.id
    today = run_date or date.today()
    meta = build_run_meta(
        settings,
        scenario_dir,
        architecture="graph",
        now=now,
        extra_dirs=[ingested.noise_dir] if ingested.noise_dir else [],
        repeat=repeat,
    )

    prompt_version = _prompt_version(settings)
    try:
        paid = _paid_client(
            llm,
            settings,
            scenario_id=scenario_id,
            budget=budget,
            price_registry=price_registry,
        )
    except PricingError as exc:
        raise BuildBudget(scenario_id, str(exc)) from exc
    cache = JsonCache(settings.runs_dir / "cache")
    client = CachedClient(
        paid,
        cache,
        model=settings.extractor_model,
        prompt_version=prompt_version,
        generation={
            "temperature": settings.temperature,
            "max_output_tokens": settings.max_output_tokens,
            "reasoning_effort": settings.reasoning_effort,
        },
    )
    if not use_cache:
        client = paid
    if record_dir is not None:
        client = RecordingClient(client, record_dir, prompt_version=prompt_version)
    try:
        extractions, quarantined, warnings, admission = _extract_all(
            ingested.chunks, client, prompt_version=prompt_version
        )
    except PricingError as exc:
        raise BuildBudget(scenario_id, str(exc)) from exc
    warnings.extend(f"ingest:{item}" for item in ingested.warnings)

    total = len(ingested.chunks)
    share = round(len(quarantined) / total, 4) if total else 0.0
    if share > MAX_QUARANTINE_SHARE:
        raise BuildInvalid(
            scenario_id,
            f"карантин {len(quarantined)} из {total} чанков ({share:.0%}) выше "
            f"порога {MAX_QUARANTINE_SHARE:.0%}; прогон недействителен",
        )

    documents = {document.id: document for document in ingested.documents}
    notify("resolve", f"Извлечено {len(extractions)} из {total} фрагментов")
    resolved = resolve(extractions, ingested.manifest, AliasTable.load())
    warnings.extend(f"resolve:{item}" for item in resolved.warnings)

    store = open_store()
    notify("graph", "Сущности сопоставлены")
    stats = materialize(resolved, documents, ingested.manifest, store, run_date=today)
    warnings.extend(f"graph:{item}" for item in stats.warnings)

    notify("validate", "Граф построен")
    report = validate(store)
    clean = apply_quarantine(store, report)

    runs_dir = settings.runs_dir / meta.run_id
    graph_path = settings.graph_dir / f"{scenario_id}.ttl"
    shacl_path = runs_dir / "shacl.json"
    extractions_path = runs_dir / "extractions.json"
    run_meta_path = runs_dir / "run.json"

    _write(graph_path, clean.serialize())
    _write(shacl_path, _dump(report.model_dump(mode="json")))
    _write(
        extractions_path,
        _dump([item.model_dump(mode="json") for item in extractions]),
    )
    _write(
        run_meta_path,
        _dump(
            {
                **asdict(meta),
                "scenario": scenario_id,
                "admission": admission.model_dump(mode="json"),
            }
        ),
    )

    return BuildSummary(
        scenario_id=scenario_id,
        run_id=meta.run_id,
        corpus_hash=meta.corpus_hash,
        run_date=today,
        documents=len(ingested.documents),
        chunks=total,
        extracted=len(extractions),
        quarantined_chunks=quarantined,
        quarantine_share=share,
        entities=len(resolved.entities),
        statements=stats.statements,
        triples=len(clean),
        conforms=report.conforms,
        quarantined_nodes=report.quarantined,
        canonical_hash=clean.canonical_hash(),
        graph_path=graph_path,
        shacl_path=shacl_path,
        extractions_path=extractions_path,
        run_meta_path=run_meta_path,
        warnings=sorted(warnings),
        repeat=meta.repeat,
        admission=admission,
    )


def _json_default(value: object) -> object:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"не сериализуется в JSON: {type(value).__name__}")


def _dump(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default) + "\n"


def _offline_settings() -> Settings:
    """Настройки для прогона без сети: записанные ответы вместо модели."""
    return Settings(
        llm_backend="recorded",
        extractor_model="recorded",
        explainer_model="recorded",
        fixtures_dir=Path("data") / "fixtures" / "llm",
        prompt_version="v1",
        graph_dir=Path("data") / "graph",
        runs_dir=Path("eval") / "results",
    )


def _fixtures_for(settings: Settings, scenario: str) -> Path:
    """Каталог записанных ответов: версия промпта и сценарий (id чанков в сценариях совпадают)."""
    return settings.fixtures_dir / _prompt_version(settings) / scenario


def _client(settings: Settings, *, offline: bool, scenario: str) -> LLMClient:
    if offline:
        return RecordedClient(
            _fixtures_for(settings, scenario), prompt_version=_prompt_version(settings)
        )
    return LiteLLMClient(settings, settings.extractor_model)


def main(argv: list[str] | None = None) -> int:
    """CLI: сценарий → `data/graph/<S>.ttl` и отчёт в `eval/results`. Sphinx не нужен."""
    parser = argparse.ArgumentParser(prog="python -m agent.build")
    parser.add_argument("--scenario", required=True)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="собрать по записанным ответам из data/fixtures/llm/extract-v1",
    )
    parser.add_argument("--run-date", type=date.fromisoformat, default=None)
    parser.add_argument("--scenario-dir", type=Path, default=None)
    parser.add_argument(
        "--record",
        action="store_true",
        help="записать ответы модели в data/fixtures/llm/extract-<версия>/<сценарий>",
    )
    args = parser.parse_args(argv)

    scenario_dir = args.scenario_dir or SCENARIOS_DIR / args.scenario
    if not scenario_dir.is_dir():
        print(f"нет каталога сценария: {scenario_dir}", file=sys.stderr)
        return 2
    if args.record and args.offline:
        print("--record не с чем: --offline и так читает записанные ответы", file=sys.stderr)
        return 2

    try:
        settings = _offline_settings() if args.offline else load_settings()
    except SettingsError as exc:
        print(f"конфигурация не готова: {exc}", file=sys.stderr)
        return 2

    client = _client(settings, offline=args.offline, scenario=args.scenario)
    if args.offline and not _fixtures_for(settings, args.scenario).is_dir():
        print(
            f"нет каталога фикстур: {_fixtures_for(settings, args.scenario)}",
            file=sys.stderr,
        )
        return 2

    record_dir = _fixtures_for(settings, args.scenario) if args.record else None
    try:
        summary = build_scenario(
            scenario_dir,
            settings,
            client,
            run_date=args.run_date,
            record_dir=record_dir,
        )
    except BuildInvalid as exc:
        print(f"прогон недействителен: {exc}", file=sys.stderr)
        return 3
    except (IngestError, ResolveError, RunMetaError, ValidateError, BuildError) as exc:
        print(f"сборка не удалась: {exc}", file=sys.stderr)
        return 2

    print(
        f"{summary.scenario_id}: чанков {summary.chunks}, извлечено {summary.extracted}, "
        f"карантин {len(summary.quarantined_chunks)} ({summary.quarantine_share:.0%}), "
        f"троек {summary.triples}, утверждений {summary.statements}"
    )
    print(f"прогон: {summary.run_id}")
    print(f"канонический хэш: {summary.canonical_hash}")
    print(f"записано: {summary.graph_path}")
    if record_dir is not None:
        print(f"ответы модели записаны: {record_dir}")
    if not summary.conforms:
        print(
            f"SHACL: {len(summary.quarantined_nodes)} узлов в карантине",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
