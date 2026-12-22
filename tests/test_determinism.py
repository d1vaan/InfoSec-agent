"""Детерминизм (docs/13 § 6): одинаковый вход даёт те же байты, и в другом процессе.

Канонический хэш графа отсортирован, поэтому он не видит ни порядка троек в
сериализации, ни порядка полей отчёта. Здесь сравнение байтов: граф, оценка,
`ResolveResult` и список извлечений. Отдельный процесс нужен потому, что порядок
обхода словарей и множеств зависит от `PYTHONHASHSEED`, а внутри одного процесса он
одинаков по построению.
"""

from __future__ import annotations

import ast
import json
import os
import random
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from agent.build import build_scenario
from agent.ingest import ingest_scenario
from agent.llm.client import RecordedClient
from agent.models import ExtractionResult, Manifest
from agent.resolve import AliasTable, resolve
from agent.settings import Settings
from agent.store import expand_iri, open_store

ROOT = Path(__file__).resolve().parents[1]
EXTRACT = ROOT / "data" / "fixtures" / "llm" / "extract-v1"
RUN_DATE = date(2026, 12, 10)
SEEDS = ("0", "1")

#: Порядок, в котором `build_scenario` строит граф. Дешёвый контур драйвера обязан
#: его повторять, иначе тест проверяет конвейер, которого в продукте нет.
PIPELINE = ("resolve", "materialize", "validate", "apply_quarantine", "serialize")

#: Что обязан вернуть каждый процесс: полный прогон и повтор после извлечения фактов.
FULL_ARTIFACTS = frozenset(
    {"assess.json", "canonical_hash.txt", "extractions.json", "graph.ttl", "resolve.json"}
)
REPLAY_ARTIFACTS = frozenset({"assess.json", "graph.ttl", "resolve.json", "shacl.json"})

DRIVER = '''
# Повтор прогона в чистом процессе: тот же код, другой PYTHONHASHSEED.
# Режимы: build — весь конвейер (agent.build тянет импорт litellm), replay —
# конвейер после извлечения фактов (agent.build не трогаем), assess — оценка
# готового графа. Артефакты пишутся в <out>/<tag>/ и сравниваются байт в байт.
import argparse
import json
from datetime import date
from pathlib import Path

from agent.assess import assess
from agent.graph import materialize
from agent.ingest import ingest_scenario
from agent.models import ExtractionResult
from agent.resolve import AliasTable, resolve
from agent.store import open_store
from agent.validate import apply_quarantine, validate
from rules.compile import compile_file

RUN_DATE = date(2026, 12, 10)


def load_extractions(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [ExtractionResult.model_validate(item) for item in raw]


def scenario_of(root, scenario):
    return ingest_scenario(root / "data" / "scenarios" / scenario)


def resolve_only(root, out, scenario, extractions):
    """Канонические сущности и связи; граф не трогаем — он может быть из сборки."""
    ingested = scenario_of(root, scenario)
    resolved = resolve(load_extractions(extractions), ingested.manifest, AliasTable.load())
    (out / "resolve.json").write_bytes(resolved.model_dump_json(indent=2).encode("utf-8"))


def replay(root, out, scenario, extractions):
    ingested = scenario_of(root, scenario)
    documents = {document.id: document for document in ingested.documents}
    resolved = resolve(load_extractions(extractions), ingested.manifest, AliasTable.load())
    (out / "resolve.json").write_bytes(resolved.model_dump_json(indent=2).encode("utf-8"))
    store = open_store()
    materialize(resolved, documents, ingested.manifest, store, run_date=RUN_DATE)
    report = validate(store)
    clean = apply_quarantine(store, report)
    (out / "graph.ttl").write_text(clean.serialize(), encoding="utf-8")
    (out / "shacl.json").write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def build(root, out, scenario):
    from agent.build import build_scenario
    from agent.llm.client import RecordedClient
    from agent.settings import Settings

    extract = root / "data" / "fixtures" / "llm" / "extract-v1"
    summary = build_scenario(
        root / "data" / "scenarios" / scenario,
        Settings(
            llm_backend="recorded",
            extractor_model="recorded",
            explainer_model="recorded",
            fixtures_dir=extract,
            prompt_version="v1",
            graph_dir=out / "graph",
            runs_dir=out / "results",
        ),
        RecordedClient(extract / scenario),
        run_date=RUN_DATE,
    )
    (out / "graph.ttl").write_bytes(summary.graph_path.read_bytes())
    (out / "extractions.json").write_bytes(summary.extractions_path.read_bytes())
    (out / "canonical_hash.txt").write_bytes(summary.canonical_hash.encode())
    resolve_only(root, out, scenario, summary.extractions_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--mode", choices=("build", "replay", "assess"), required=True)
    ap.add_argument("--extractions", type=Path)
    ap.add_argument("--graph", type=Path)
    args = ap.parse_args()
    root, out = args.root, args.out / args.tag
    out.mkdir(parents=True, exist_ok=True)

    if args.mode == "build":
        build(root, out, args.scenario)
    elif args.mode == "replay":
        replay(root, out, args.scenario, args.extractions)

    graph = args.graph if args.mode == "assess" else out / "graph.ttl"
    store = open_store(backend="memory")
    store.load(graph.read_text(encoding="utf-8"))
    result = assess(
        store, compile_file(root / "rules" / "fstec17-core.yaml"), scenario_id=args.scenario
    )
    (out / "assess.json").write_bytes(result.model_dump_json(indent=2).encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

#: Актив под ИАФ.1 с тремя внедрениями меры и двумя доказательствами у каждого:
#: пока свойство многозначное, порядок обхода графа влияет на вывод, если он где-то
#: не зафиксирован сортировкой.
RICH_GRAPH = """
@prefix sec: <https://uniit.ru/ontology/sec#> .
@prefix ctl: <https://uniit.ru/ontology/ctl#> .
@prefix cat: <https://uniit.ru/ontology/cat#> .
@prefix zone: <https://uniit.ru/ontology/zone#> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix asset: <https://uniit.ru/id/asset/> .
@prefix ci: <https://uniit.ru/id/ci/> .
@prefix ev: <https://uniit.ru/id/ev/> .

asset:db01 a sec:Database ;
    sec:name "База заявителей" ;
    sec:inZone zone:dmz ;
    sec:processes cat:PDn ;
    sec:confidence "EXTRACTED" .

ci:mfa-01 a sec:ControlImplementation ;
    sec:instanceOf ctl:MFA ;
    sec:protects asset:db01 ;
    sec:status "implemented" ;
    sec:evidencedBy ev:act-01 , ev:act-02 ;
    sec:confidence "EXTRACTED" .

ci:mfa-02 a sec:ControlImplementation ;
    sec:instanceOf ctl:MFA ;
    sec:protects asset:db01 ;
    sec:status "planned" ;
    sec:evidencedBy ev:act-03 , ev:act-04 ;
    sec:confidence "EXTRACTED" .

ci:mfa-03 a sec:ControlImplementation ;
    sec:instanceOf ctl:MFA ;
    sec:protects asset:db01 ;
    sec:status "planned" ;
    sec:evidencedBy ev:act-05 , ev:act-06 ;
    sec:confidence "EXTRACTED" .
"""


def settings_for(out: Path) -> Settings:
    """Настройки офлайн-прогона в отдельный каталог: артефакты тестов не пересекаются."""
    return Settings(
        llm_backend="recorded",
        extractor_model="recorded",
        explainer_model="recorded",
        fixtures_dir=EXTRACT,
        prompt_version="v1",
        graph_dir=out / "graph",
        runs_dir=out / "results",
    )


def recorded_extractions(scenario: str, out: Path) -> Path:
    """Собрать сценарий и отдать `extractions.json` — вход дешёвого контура драйвера."""
    summary = build_scenario(
        ROOT / "data" / "scenarios" / scenario,
        settings_for(out),
        RecordedClient(EXTRACT / scenario),
        run_date=RUN_DATE,
    )
    path = out / f"extractions-{scenario}.json"
    path.write_bytes(summary.extractions_path.read_bytes())
    return path


def run_driver(
    out: Path,
    tag: str,
    scenario: str,
    *,
    mode: str,
    extractions: Path | None = None,
    graph: Path | None = None,
) -> dict[str, bytes]:
    """Прогнать драйвер в чистом процессе с `PYTHONHASHSEED=tag`; вернуть артефакты."""
    script = out / "driver.py"
    script.write_text(DRIVER, encoding="utf-8")
    argv = [
        sys.executable,
        str(script),
        "--root",
        str(ROOT),
        "--out",
        str(out),
        "--tag",
        tag,
        "--scenario",
        scenario,
        "--mode",
        mode,
    ]
    if extractions is not None:
        argv += ["--extractions", str(extractions)]
    if graph is not None:
        argv += ["--graph", str(graph)]
    process = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONHASHSEED": tag, "PYTHONPATH": str(ROOT)},
        cwd=ROOT,
        timeout=900,
    )
    assert process.returncode == 0, f"драйвер ({mode}, seed={tag}) упал:\n{proc_stderr(process)}"
    directory = out / tag
    return {item.name: item.read_bytes() for item in sorted(directory.iterdir()) if item.is_file()}


def proc_stderr(process: subprocess.CompletedProcess[str]) -> str:
    """Хвост stderr без каретки: на нём ищется причина падения дочернего процесса."""
    return process.stderr[-3000:] or process.stdout[-3000:]


def assert_same_bytes(name: str, left: bytes, right: bytes) -> None:
    """Сравнить байты; при расхождении показать первую разную строку, а не 50 КБ диффа."""
    if left == right:
        return
    left_lines = left.decode("utf-8").splitlines()
    right_lines = right.decode("utf-8").splitlines()
    for number, (first, second) in enumerate(zip(left_lines, right_lines, strict=False), start=1):
        if first != second:
            raise AssertionError(
                f"{name}: первое расхождение в строке {number}\n"
                f"  seed {SEEDS[0]}: {first[:110]}\n  seed {SEEDS[1]}: {second[:110]}"
            )
    raise AssertionError(f"{name}: строки совпали, длины нет: {len(left)} против {len(right)}")


def assert_reproducible(runs: dict[str, dict[str, bytes]], expected: set[str]) -> None:
    """Каждый процесс вернул тот же набор артефактов и те же байты каждого из них."""
    for tag, artifacts in runs.items():
        assert set(artifacts) == expected, f"seed {tag}: вернул {sorted(artifacts)}"
    reference = runs[SEEDS[0]]
    for tag, artifacts in runs.items():
        for name, payload in reference.items():
            assert_same_bytes(f"{name} (seed {SEEDS[0]} против {tag})", payload, artifacts[name])


def call_order(source: str, *, function: str | None = None) -> list[str]:
    """Имена вызовов в порядке строк и колонок; `function` — ограничить тело одной функции."""
    tree = ast.parse(source)
    root: ast.AST = tree
    if function is not None:
        root = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == function
        )
    found: list[tuple[int, int, str]] = []
    for node in ast.walk(root):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            if name:
                found.append((node.lineno, node.col_offset, name))
    return [name for _, _, name in sorted(found)]


def pipeline_steps(source: str, *, function: str | None = None) -> list[str]:
    """Шаги конвейера в том порядке, в котором их вызывает код; пропущенный шаг — ошибка."""
    names = call_order(source, function=function)
    return [step for _, step in sorted((names.index(step), step) for step in PIPELINE)]


# --- весь прогон в другом процессе ----------------------------------------


def test_full_run_repeats_bytes_in_a_second_process(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """S1 от начала до конца: граф, оценка, `resolve` и извлечения совпадают побайтово."""
    out = tmp_path_factory.mktemp("determinism-full")
    runs = {seed: run_driver(out, seed, "S1", mode="build") for seed in SEEDS}

    assert_reproducible(runs, set(FULL_ARTIFACTS))


# --- дешёвый контур на остальных корпусах ---------------------------------


@pytest.mark.parametrize("scenario", ["S2", "S3"])
def test_graph_and_assessment_survive_process_restart(
    scenario: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Повтор после извлечения фактов: граф, SHACL-отчёт, оценка и `resolve` — те же байты."""
    out = tmp_path_factory.mktemp(f"determinism-{scenario}")
    extractions = recorded_extractions(scenario, out)
    runs = {
        seed: run_driver(out, seed, scenario, mode="replay", extractions=extractions)
        for seed in SEEDS
    }

    assert_reproducible(runs, set(REPLAY_ARTIFACTS))
    assert b"asset:" in runs[SEEDS[0]]["graph.ttl"], "граф пустой — сравнение ничего не значит"


# --- оценка графа с несколькими значениями одного свойства -----------------


def test_assessment_of_multivalued_graph_is_reproducible(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """`assess.json` не зависит от сида: в графе три внедрения и по два доказательства."""
    out = tmp_path_factory.mktemp("determinism-rich")
    graph = out / "rich.ttl"
    graph.write_text(RICH_GRAPH, encoding="utf-8")
    runs = {seed: run_driver(out, seed, "S9", mode="assess", graph=graph) for seed in SEEDS}

    assert_reproducible(runs, {"assess.json"})
    assert b"asset:db01" in runs[SEEDS[0]]["assess.json"], "оценка пустая — проверка вакуумна"


def test_multivalued_graph_is_multivalued() -> None:
    """Фикстура обязана оставаться многозначной, иначе сравнение вырождается."""
    store = open_store(backend="memory")
    store.load(RICH_GRAPH)

    query = f"SELECT ?ci WHERE {{ ?ci sec:protects <{expand_iri('asset:db01')}> }}"
    assert len(store.query(query)) == 3
    counts = store.query(
        "SELECT ?ci (COUNT(?ev) AS ?total) WHERE { ?ci sec:evidencedBy ?ev } GROUP BY ?ci"
    )
    assert sorted(int(row["total"]) for row in counts) == [2, 2, 2]


# --- порядок входа не должен менять выход ----------------------------------


@pytest.fixture(scope="module")
def s1_items(tmp_path_factory: pytest.TempPathFactory) -> list[ExtractionResult]:
    """Ответы экстрактора по S1: один прогон на модуль, дальше только `resolve`."""
    path = recorded_extractions("S1", tmp_path_factory.mktemp("determinism-resolve"))
    return [
        ExtractionResult.model_validate(raw) for raw in json.loads(path.read_text(encoding="utf-8"))
    ]


@pytest.fixture(scope="module")
def s1_manifest() -> Manifest:
    """Манифест S1 — второй вход `resolve`."""
    return ingest_scenario(ROOT / "data" / "scenarios" / "S1").manifest


@pytest.fixture(scope="module")
def s1_aliases() -> AliasTable:
    """Боевая таблица алиасов: тест проверяет тот же свод имён, что и сборка."""
    return AliasTable.load()


def test_resolve_ignores_the_order_of_extractions(
    s1_items: list[ExtractionResult], s1_manifest: Manifest, s1_aliases: AliasTable
) -> None:
    """`resolve` сортирует сам: переставленный вход даёт те же байты результата."""
    by_document = sorted(s1_items, key=lambda item: (item.document_id, item.chunk_id))
    shuffled = list(s1_items)
    random.Random(2026_12_10).shuffle(shuffled)  # фиксированный порядок: падение воспроизводимо
    orders = {
        "по документу и чанку": by_document,
        "наоборот": list(reversed(by_document)),
        "произвольный": shuffled,
    }

    assert len(s1_items) > 1, "один чанк не проверяет порядок"
    seen = {tuple((item.document_id, item.chunk_id) for item in order) for order in orders.values()}
    assert len(seen) == len(orders), "порядки входа совпали — сравнение вакуумно"

    dumps = {
        name: resolve(order, s1_manifest, s1_aliases).model_dump_json(indent=2).encode("utf-8")
        for name, order in orders.items()
    }
    reference = dumps["по документу и чанку"]
    assert b'"relations"' in reference, "в результате нет связей"
    for name, payload in dumps.items():
        assert payload == reference, f"порядок входа меняет результат: {name}"


def test_resolved_relations_come_out_sorted(
    s1_items: list[ExtractionResult], s1_manifest: Manifest, s1_aliases: AliasTable
) -> None:
    """Постусловие: связи уже отсортированы — порядок их добавления не простынет в граф."""
    relations = resolve(s1_items, s1_manifest, s1_aliases).relations
    keys = [
        (item.subject, item.predicate, item.object, item.source.doc, item.source.quote)
        for item in relations
    ]

    assert len(keys) > 1, "одна связь не проверяет порядок"
    assert keys == sorted(keys)


def test_serialization_ignores_the_order_of_insertion() -> None:
    """Повтор прогона опирается на то, что сериализатор сортирует: проверим это напрямую."""
    source = open_store(backend="memory")
    source.load(RICH_GRAPH)
    triples = list(source.triples())
    assert len(triples) > 10, "маленький граф не проверяет порядок"

    forward = open_store(backend="memory")
    forward.add(triples)
    backward = open_store(backend="memory")
    backward.add(triples[::-1])

    assert backward.serialize() == forward.serialize()
    assert backward.canonical_hash() == forward.canonical_hash()


# --- честность самого теста ------------------------------------------------


def test_replay_driver_mirrors_the_build_pipeline() -> None:
    """Дешёвый контур драйвера идёт теми же шагами в том же порядке, что и сборка."""
    build_source = (ROOT / "agent" / "build.py").read_text(encoding="utf-8")

    assert pipeline_steps(DRIVER) == pipeline_steps(build_source, function="build_scenario")
    assert pipeline_steps(DRIVER) == list(PIPELINE)
