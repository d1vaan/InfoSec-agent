"""Локальные демо. POST возвращает поток событий одного изолированного запуска."""

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from rdflib import RDF, Graph

from agent.assess import DEFAULT_RULES, assess
from agent.build import build_scenario
from agent.explain import ExplainError, build_subgraph, explain
from agent.ingest import ingest_scenario
from agent.llm.client import RecordedClient
from agent.settings import Settings
from agent.store import NAMESPACES, compact_iri, open_store
from eval.ui_demo import demo_explanations
from rules.compile import compile_file

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "data/fixtures/llm"
WEB = ROOT / "ui/web/dist"
SEC = NAMESPACES["sec"]
Scenario = Literal["S1", "S2", "S3"]
app = FastAPI(docs_url=None, redoc_url=None)


@app.get("/api/cases")
def cases() -> list[dict]:
    results = []
    for code in ("S2", "S3", "S1"):
        corpus = ingest_scenario(ROOT / "data/scenarios" / code)
        results.append(
            dict(
                id=code,
                name=corpus.manifest.system.name,
                assets={a.id: a.name for a in corpus.manifest.assets},
                docs=[d.model_dump(mode="json", exclude={"meta"}) for d in corpus.documents],
            )
        )
    return sorted(results, key=lambda item: item["id"] != os.getenv("UI_SCENARIO", "S2"))


def graph_data(path: Path) -> tuple[list[dict], dict]:
    graph = Graph().parse(path, format="turtle")

    def short(value: object) -> str:
        return compact_iri(str(value))

    names = {short(k): str(v) for k, v in graph.subject_objects(SEC.name)}
    facts = []
    for stmt, doc in graph.subject_objects(SEC.assertedBy):
        facts.append(
            dict(
                id=short(stmt),
                source=short(graph.value(stmt, RDF.subject)),
                target=short(graph.value(stmt, RDF.object)),
                relation=short(graph.value(stmt, RDF.predicate)).split(":")[-1],
                doc=short(doc),
                quote=str(graph.value(stmt, SEC.quote) or ""),
            )
        )
    return sorted(facts, key=lambda f: f["id"]), names


def audit(code: Scenario, progress: Callable[[str, str], None]) -> dict:
    with TemporaryDirectory(prefix="isa-run-") as directory:
        root = Path(directory)
        settings = Settings(
            llm_backend="recorded",
            extractor_model="recorded",
            explainer_model="recorded",
            prompt_version="v1",
            fixtures_dir=FIX,
            graph_dir=root,
            runs_dir=root,
        )
        summary = build_scenario(
            ROOT / "data/scenarios" / code,
            settings,
            RecordedClient(FIX / "extract-v1" / code, prompt_version="extract-v1"),
            progress=progress,
        )
        progress("assess", f"{summary.statements} утверждений")
        store = open_store(backend="memory")
        store.load(summary.graph_path.read_text())
        compiled = compile_file(DEFAULT_RULES)
        report = assess(store, compiled, scenario_id=code)
        answers = {}
        client = RecordedClient(demo_explanations(code), prompt_version="explain-v1")
        count = len(report.findings)
        progress("explain", f"Проверено строк: {len(report.checklist)}")
        for i, item in enumerate(report.findings, 1):
            try:
                answers[item.id] = explain(item, build_subgraph(store, item), client).model_dump(
                    mode="json", exclude={"dropped"}
                )
            except ExplainError:
                answers[item.id] = {"status": "failed", "claims": []}
            progress("explain", f"Обработано замечаний: {i} из {count}")
        progress("report", "Сборка результатов")
        facts, names = graph_data(summary.graph_path)
        return {
            **report.model_dump(mode="json"),
            "answers": answers,
            "facts": facts,
            "names": names,
            "run": summary.run_id,
            "quarantined": len(summary.quarantined_chunks),
            "rules": {
                r.id: r.rule.model_dump(mode="json", include={"description", "ref", "require"})
                for r in compiled
            },
        }


async def events(code: Scenario) -> AsyncIterator[str]:
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def progress(stage: str, detail: str) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, {"stage": stage, "detail": detail})

    def worker() -> None:
        try:
            payload = {"result": audit(code, progress)}
        except Exception:
            logging.exception("Сбой демо %s", code)
            payload = {"error": "Не удалось завершить проверку. Проверьте журнал сервера."}
        loop.call_soon_threadsafe(queue.put_nowait, payload)

    task = loop.run_in_executor(None, worker)
    while True:
        event = await queue.get()
        yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
        if "stage" not in event:
            break
    await task


@app.post("/api/checks/{code}")
async def run(code: Scenario) -> StreamingResponse:
    return StreamingResponse(
        events(code),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


if WEB.is_dir():
    app.mount("/", StaticFiles(directory=WEB, html=True))
