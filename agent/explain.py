"""Находка + подграф → объяснение с проверенными ссылками. Второе место с LLM."""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from collections import defaultdict, deque
from functools import lru_cache
from pathlib import Path
from typing import Any

import jsonschema
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent.assess import assess
from agent.llm.client import (
    LiteLLMClient,
    LLMClient,
    LlmError,
    RecordedClient,
    RecordingClient,
)
from agent.models import Claim, Explanation, Finding
from agent.settings import SettingsError, load_settings
from agent.store import Triple, compact_iri, expand_iri, open_store
from rules.compile import compile_file

PROMPT_VERSION = "explain-v1"
MAX_TRIPLES = 40
_MAX_ATTEMPTS = 2

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RULES = ROOT / "rules" / "fstec17-core.yaml"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
GRAPH_DIR = Path("data") / "graph"
FIXTURES_DIR = Path("data") / "fixtures" / "llm" / "explain-v1"
RESULTS_DIR = Path("eval") / "results"

# Связи, по которым подграф обоснования раскрывается от узла актива.
_TRAVERSAL = (
    "sec:about",
    "sec:assertedBy",
    "sec:evidencedBy",
    "sec:instanceOf",
    "sec:protects",
    "sec:inZone",
    "sec:processes",
    "rdf:subject",
    "rdf:object",
    "rdf:type",
)
PREDICATES = frozenset(str(expand_iri(name)) for name in _TRAVERSAL)

# От каких узлов обход продолжается. Зоны, категории, меры и документы — листья:
# они общие для многих активов, и обход через них склеил бы в подграф чужие факты.
_EXPANDABLE = ("asset:", "stmt:", "ci:", "ev:")
_ID_LIKE = re.compile(r"^(asset|zone|cat|ctl|req|ci|ev|doc|stmt|fnd):[^ ]+$")

_RETRY_HEADER = """

Предыдущий ответ отклонён валидатором со следующими ошибками:
{errors}

Верни исправленный JSON-объект, устранив эти ошибки. Требования схемы остаются
в силе.
"""


class ExplainError(Exception):
    """Объяснение не построено: модель недоступна или ответ не прошёл валидацию."""

    def __init__(self, finding_id: str, reason: str) -> None:
        super().__init__(f"{finding_id}: {reason}")
        self.finding_id = finding_id
        self.reason = reason


class _InvalidAnswer(Exception):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


class _ClaimAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    cites: list[str] = Field(default_factory=list)


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = ""
    claims: list[_ClaimAnswer] = Field(default_factory=list)


@lru_cache(maxsize=1)
def _schema() -> dict[str, Any]:
    return _Answer.model_json_schema()


def response_schema() -> dict[str, Any]:
    """Копия JSON-схемы ответа объяснения."""
    return copy.deepcopy(_schema())


@lru_cache(maxsize=1)
def _environment() -> Environment:
    return Environment(
        loader=FileSystemLoader(PROMPTS_DIR),
        undefined=StrictUndefined,
        keep_trailing_newline=False,
        autoescape=False,
    )


def _render(template: str, **context: Any) -> str:
    return _environment().get_template(template).render(**context).strip()


def _describe(value: str) -> str:
    """Терм тройки для промпта: IRI — компактно, литерал — в кавычках."""
    if value.startswith(("http://", "https://", "urn:")):
        return compact_iri(value)
    return json.dumps(value, ensure_ascii=False)


def allowed_ids(subgraph: list[Triple]) -> set[str]:
    """ID узлов подграфа: значения, которые компактно выглядят как ID сущности."""
    result: set[str] = set()
    for subject, _, obj in subgraph:
        for value in (subject, obj):
            if not value.startswith(("http://", "https://")):
                continue
            compact = compact_iri(value)
            if _ID_LIKE.match(compact):
                result.add(compact)
    return result


def build_subgraph(store, finding: Finding, *, max_triples: int = MAX_TRIPLES) -> list[Triple]:
    """Подграф обоснования: обход в ширину от актива находки, ≤ `max_triples`."""
    if max_triples < 1:
        raise ValueError("max_triples должен быть положительным")

    adjacency: dict[str, list[Triple]] = defaultdict(list)
    for triple in store.triples():
        subject, predicate, obj = triple
        if predicate not in PREDICATES:
            continue
        adjacency[subject].append(triple)
        adjacency[obj].append(triple)
    for items in adjacency.values():
        items.sort()

    start = str(expand_iri(finding.subject))
    queue = deque([start])
    seen = {start}
    chosen: list[Triple] = []
    taken: set[Triple] = set()

    while queue and len(chosen) < max_triples:
        node = queue.popleft()
        for triple in adjacency.get(node, ()):
            if triple in taken:
                continue
            taken.add(triple)
            chosen.append(triple)
            other = triple[2] if triple[0] == node else triple[0]
            if other not in seen and compact_iri(other).startswith(_EXPANDABLE):
                seen.add(other)
                queue.append(other)
            if len(chosen) >= max_triples:
                break

    return sorted(chosen)


def build_prompt(
    finding: Finding,
    subgraph: list[Triple],
    *,
    prompt_version: str = PROMPT_VERSION,
) -> tuple[str, str]:
    """Пара (system, user) для объяснения находки по подграфу."""
    triples = [
        f"{_describe(subject)} {_describe(predicate)} {_describe(obj)}"
        for subject, predicate, obj in subgraph
    ]
    return (
        _render("explain.system.j2"),
        _render(
            "explain.user.j2",
            finding_id=finding.id,
            rule_id=finding.rule_id,
            subject=finding.subject,
            status=finding.status or "не указан",
            severity=finding.severity,
            finding_type=finding.type,
            prompt_version=prompt_version,
            triples=triples,
            triple_count=len(triples),
            allowed_ids=", ".join(sorted(allowed_ids(subgraph))),
            schema_json=json.dumps(response_schema(), ensure_ascii=False, indent=2),
        ),
    )


def postcheck(explanation: Explanation, allowed: set[str]) -> Explanation:
    """Выбросить утверждения без ссылок или со ссылками вне подграфа."""
    kept: list[Claim] = []
    dropped = list(explanation.dropped)
    for item in explanation.claims:
        if not item.cites or any(cite not in allowed for cite in item.cites):
            dropped.append(item.text)
        else:
            kept.append(item)
    return explanation.model_copy(update={"claims": kept, "dropped": dropped})


def unsupported_claim_rate(explanation: Explanation) -> float:
    """Доля выброшенных утверждений от всех предложенных моделью."""
    total = len(explanation.claims) + len(explanation.dropped)
    return round(len(explanation.dropped) / total, 4) if total else 0.0


def _jsonschema_message(error: jsonschema.ValidationError) -> str:
    path = "/".join(str(part) for part in error.absolute_path) or "<корень>"
    return f"{path}: {error.message}"


def _pydantic_message(error: Any) -> str:
    path = ".".join(str(part) for part in error["loc"]) or "<корень>"
    return f"{path}: {error['msg']}"


def validate_response(raw: Any) -> _Answer:
    """Проверить сырой ответ модели по схеме и pydantic."""
    if not isinstance(raw, dict):
        raise _InvalidAnswer([f"<корень>: ожидался JSON-объект, получено {type(raw).__name__}"])

    schema_errors = sorted(
        jsonschema.Draft202012Validator(response_schema()).iter_errors(raw),
        key=lambda error: [str(part) for part in error.absolute_path],
    )
    if schema_errors:
        raise _InvalidAnswer([_jsonschema_message(error) for error in schema_errors])

    try:
        return _Answer.model_validate(raw)
    except ValidationError as exc:
        raise _InvalidAnswer([_pydantic_message(item) for item in exc.errors()]) from exc


def explain(
    finding: Finding,
    subgraph: list[Triple],
    llm: LLMClient,
    *,
    prompt_version: str = PROMPT_VERSION,
) -> Explanation:
    """Построить объяснение находки; ответ модели проходит постпроверку ссылок."""
    if not subgraph:
        raise ExplainError(finding.id, "пустой подграф: объяснять нечего")

    system, user = build_prompt(finding, subgraph, prompt_version=prompt_version)
    allowed = allowed_ids(subgraph)
    errors: list[str] = []

    for attempt in range(_MAX_ATTEMPTS):
        prompt = user if attempt == 0 else user + _retry_header(errors)
        try:
            response = llm.json(
                system=system, user=prompt, schema=response_schema(), request_id=finding.id
            )
        except LlmError as exc:
            # Недоступная модель, обрезанный ответ и битая или чужая фикстура — отказ по
            # одной находке (ADR-0017 § 3): прогон обязан объяснить остальные.
            raise ExplainError(finding.id, str(exc)) from exc
        try:
            answer = validate_response(response.data)
        except _InvalidAnswer as exc:
            errors = exc.errors
            continue

        explanation = Explanation(
            finding_id=finding.id,
            summary=answer.summary,
            claims=[
                Claim.model_validate({"text": item.text, "cites": item.cites})
                for item in answer.claims
            ],
        )
        return postcheck(explanation, allowed)

    raise ExplainError(finding.id, "; ".join(errors[:5]))


def _retry_header(errors: list[str]) -> str:
    body = "\n".join(f"- {item}" for item in errors)
    return _RETRY_HEADER.format(errors=body)


def _failed(finding: Finding, exc: ExplainError) -> Explanation:
    return Explanation(finding_id=finding.id, summary=exc.reason, status="failed")


def _aggregate_rate(explanations: list[Explanation]) -> float:
    dropped = sum(len(item.dropped) for item in explanations)
    total = sum(len(item.claims) + len(item.dropped) for item in explanations)
    return round(dropped / total, 4) if total else 0.0


def _offline_client(fixtures: Path) -> RecordedClient:
    """Клиент офлайн-прогона: ответы читаются под версией промпта этого CLI.

    Каталог назван `explain-v1`, но файл в него может лечь и от другой подсказки —
    id находок повторяются между корпусами. Версия в фикстуре обязана совпадать.
    """
    return RecordedClient(fixtures, prompt_version=PROMPT_VERSION)


def main(argv: list[str] | None = None) -> int:
    """CLI: граф сценария → объяснения находок в explain.json."""
    parser = argparse.ArgumentParser(prog="python -m agent.explain")
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--graph", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--fixtures",
        type=Path,
        default=None,
        help="каталог записанных объяснений; по умолчанию explain-v1/<сценарий>",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="объяснять живым вызовом модели; нужны настройки провайдера в окружении",
    )
    parser.add_argument(
        "--record",
        action="store_true",
        help="объяснять живым вызовом и записать ответы фикстурами — иначе живой "
        "прогон не воспроизвести офлайн",
    )
    parser.add_argument("--rules", type=Path, default=DEFAULT_RULES)
    args = parser.parse_args(argv)

    graph_path = args.graph or GRAPH_DIR / f"{args.scenario}.ttl"
    out_path = args.out or RESULTS_DIR / f"{args.scenario}-explain" / "explain.json"
    if not graph_path.is_file():
        print(f"нет графа сценария: {graph_path}", file=sys.stderr)
        return 2
    # Ответы объяснений лежат в подкаталоге сценария: id находок повторяются
    # между корпусами (`fnd:FSTEC17-IAF.1-db-pdn-s2` есть и в S9, и в S2).
    fixtures = args.fixtures or FIXTURES_DIR / args.scenario

    store = open_store(backend="memory")
    store.load(graph_path.read_text(encoding="utf-8"))
    report = assess(store, compile_file(args.rules), scenario_id=args.scenario)
    if args.live and args.record:
        print("--record уже объясняет живым вызовом, --live с ним не нужен", file=sys.stderr)
        return 2
    if args.live or args.record:
        try:
            settings = load_settings()
        except SettingsError as exc:
            print(f"конфигурация не готова: {exc}", file=sys.stderr)
            return 2
        client: LLMClient = LiteLLMClient(settings, settings.explainer_model)
        if args.record:
            client = RecordingClient(client, fixtures, prompt_version=PROMPT_VERSION)
    else:
        # Контрольный сценарий без находок объяснять нечего: каталог фикстур ему не нужен.
        if report.findings and not fixtures.is_dir():
            print(f"нет каталога фикстур: {fixtures}", file=sys.stderr)
            return 2
        client = _offline_client(fixtures)

    explanations: list[Explanation] = []
    for finding in report.findings:
        try:
            explanations.append(explain(finding, build_subgraph(store, finding), client))
        except ExplainError as exc:
            print(f"объяснение не построено: {exc}", file=sys.stderr)
            explanations.append(_failed(finding, exc))

    payload = {
        "scenario_id": args.scenario,
        "explanations": [item.model_dump(mode="json") for item in explanations],
        "unsupported_claim_rate": _aggregate_rate(explanations),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    failed = sum(1 for item in explanations if item.status == "failed")
    built = len(explanations) - failed
    print(
        f"{args.scenario}: находок {len(explanations)}, объяснений {built}, отказов {failed}, "
        f"unsupported_claim_rate {payload['unsupported_claim_rate']:.2f}"
    )
    print(f"записано: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
