"""Ветка A: корпус → вердикт по рубрике, без графа. Это baseline эксперимента.

Здесь нет ни извлечения, ни правил по графу: модель читает те же документы, что и
ветка `graph`, и сразу отвечает находками. Всё, что можно посчитать без графа,
считается теми же функциями `eval.metrics` (`docs/05`, ADR-0010).
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import jsonschema
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent.ingest import IngestError, ingest_scenario
from agent.llm.client import LLMClient, LLMUnavailable
from agent.models import CheckStatus, Chunk, EntityId, RuleCode, Severity
from agent.runmeta import RULES_PATH, build_run_meta
from agent.settings import Settings
from rules.compile import Rule, RuleSchemaError, load_rules

PROMPT_VERSION = "llm-only-v1"
MAX_ATTEMPTS = 2

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "schemas" / "llm-only.schema.json"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

_RETRY_HEADER = """

Предыдущий ответ отклонён валидатором со следующими ошибками:
{errors}

Верни исправленный JSON-объект, устранив эти ошибки. Требования схемы остаются
в силе.
"""


class BaselineError(Exception):
    """Ветка A не дала результата: корпус, рубрика или ответ модели не годятся."""

    def __init__(self, scenario_id: str, reason: str) -> None:
        super().__init__(f"{scenario_id}: {reason}")
        self.scenario_id = scenario_id
        self.reason = reason


class _InvalidAnswer(Exception):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


class _WireFinding(BaseModel):
    """Находка так, как её написал ответ модели (`schemas/llm-only.schema.json`)."""

    model_config = ConfigDict(extra="forbid")

    rule: RuleCode
    asset: EntityId
    severity: Severity
    status: CheckStatus
    text: str = Field(min_length=10, max_length=600)
    cites: list[str] = Field(default_factory=list, max_length=4)


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[_WireFinding] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class LlmOnlyFinding(BaseModel):
    """Находка ветки A: то, что сопоставляется с ассертами датасета.

    `agent.models.Finding` не годится: у него `justified_by` — ссылки на узлы
    графа, а здесь ссылки ведут на фрагменты документов.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule_id: RuleCode
    subject: EntityId
    severity: Severity
    status: CheckStatus
    text: str = Field(min_length=1)
    cites: list[str] = Field(default_factory=list)

    @property
    def id(self) -> str:
        """Тот же шаблон ID, что у ветки `graph`: пара (правило, актив) однозначна."""
        return f"fnd:{self.rule_id}-{self.subject.partition(':')[2]}"


@dataclass
class BaselineRun:
    """Один прогон ветки A: находки, судьба ссылок и паспорт прогона."""

    scenario_id: str
    run_id: str
    repeat: int
    findings: list[LlmOnlyFinding] = field(default_factory=list)
    kept_claims: int = 0
    dropped_claims: int = 0
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    run_meta_path: Path | None = None

    @property
    def finding_ids(self) -> frozenset[str]:
        return frozenset(item.id for item in self.findings)


def response_schema() -> dict[str, Any]:
    """Копия JSON-схемы ответа ветки A из `schemas/`."""
    return copy.deepcopy(_schema())


@lru_cache(maxsize=1)
def _schema() -> dict[str, Any]:
    try:
        return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BaselineError("schema", f"схема {SCHEMA_PATH} не прочитана: {exc}") from exc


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


# В правилах статус меры называется `implemented`, в находке — `compliant`:
# одна и та же мысль, и модель не должна видеть слово, которого нет в схеме.
_STATUS_WORDS = {"implemented": "compliant"}


def rule_block(rule: Rule) -> str:
    """Одно правило рубрики человеческим текстом: что проверять и чем это грозит."""
    lines = [f"## {rule.id} — {rule.description}"]
    if rule.scope is not None and rule.scope.asset_types:
        lines.append(f"Область: {', '.join(rule.scope.asset_types)}")
    if rule.when is not None:
        condition = rule.when.model_dump(by_alias=True, exclude_none=True)
        lines.append(f"Условие: {json.dumps(condition, ensure_ascii=False)}")
    if rule.require is not None:
        require = rule.require.model_dump(exclude_none=True)
        if "status" in require:
            require["status"] = [_STATUS_WORDS.get(item, item) for item in require["status"]]
        lines.append(f"Требуется: {json.dumps(require, ensure_ascii=False)}")
    if rule.check is not None:
        lines.append(f"Проверка: {rule.check.function}")
    if rule.on_fail is not None:
        lines.append(
            f"Если не выполнено: severity={rule.on_fail.severity}, type={rule.on_fail.type}"
        )
    if rule.on_partial is not None:
        lines.append(
            f"Если не подтверждено: severity={rule.on_partial.severity}, "
            f"type={rule.on_partial.type}"
        )
    if rule.rationale:
        lines.append(f"Зачем: {' '.join(rule.rationale.split())}")
    return "\n".join(lines)


def build_prompt(
    rubric: list[Rule],
    chunks: list[Chunk],
    *,
    scenario_id: str,
    title: str,
    prompt_version: str = PROMPT_VERSION,
) -> tuple[str, str]:
    """Пара (system, user): рубрика и весь корпус в одном запросе."""
    return (
        _render("llm_only.system.j2"),
        _render(
            "llm_only.user.j2",
            scenario_id=scenario_id,
            title=title,
            prompt_version=prompt_version,
            rules=[rule_block(rule) for rule in rubric],
            chunks=[
                {"id": chunk.id, "doc_id": chunk.doc_id, "text": chunk.text} for chunk in chunks
            ],
            schema_json=json.dumps(response_schema(), ensure_ascii=False, indent=2),
        ),
    )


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


def postcheck(answer: _Answer, known_chunks: set[str]) -> tuple[list[LlmOnlyFinding], int, int]:
    """Сверить ссылки с корпусом: утверждение без валидной ссылки — неподтверждено.

    Находка при этом остаётся: оценка находок и оценка ссылок — разные метрики
    (`docs/05`), и выброшенная ссылка не должна улучшать точность находок.
    """
    findings: list[LlmOnlyFinding] = []
    kept = 0
    dropped = 0
    for item in answer.findings:
        finding = LlmOnlyFinding(
            rule_id=item.rule,
            subject=item.asset,
            severity=item.severity,
            status=item.status,
            text=item.text,
            # Дубли ссылок не должны влиять ни на находку, ни на счёт утверждений.
            cites=list(dict.fromkeys(item.cites)),
        )
        findings.append(finding)
        if finding.cites and all(cite in known_chunks for cite in finding.cites):
            kept += 1
        else:
            dropped += 1
    return findings, kept, dropped


def _retry_header(errors: list[str]) -> str:
    body = "\n".join(f"- {item}" for item in errors)
    return _RETRY_HEADER.format(errors=body)


def _dump(payload: object) -> str:
    def default(value: object) -> object:
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, Path):
            return str(value)
        raise TypeError(f"не сериализуется в JSON: {type(value).__name__}")

    return json.dumps(payload, ensure_ascii=False, indent=2, default=default) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_llm_only(
    scenario_dir: Path,
    settings: Settings,
    llm: LLMClient,
    *,
    prompt_version: str = PROMPT_VERSION,
    rules_path: Path = RULES_PATH,
    run_date: date | None = None,
    now: datetime | None = None,
    repeat: int | None = None,
) -> BaselineRun:
    """Прочитать корпус, спросить модель по рубрике и записать паспорт прогона."""
    directory = Path(scenario_dir)
    try:
        ingested = ingest_scenario(directory)
        rubric = load_rules(Path(rules_path)).rules
    except (IngestError, RuleSchemaError, OSError) as exc:
        raise BaselineError(directory.name, str(exc)) from exc

    meta = build_run_meta(
        # Версия промпта ветки A своя: паспорт прогона должен называть тот промпт,
        # который действительно ушёл в модель, а не версию экстрактора.
        settings.model_copy(update={"prompt_version": prompt_version}),
        directory,
        architecture="llm_only",
        now=now,
        extra_dirs=[ingested.noise_dir] if ingested.noise_dir else [],
        repeat=repeat,
    )
    system, user = build_prompt(
        rubric,
        ingested.chunks,
        scenario_id=ingested.manifest.id,
        title=ingested.manifest.title,
        prompt_version=prompt_version,
    )

    known = {chunk.id for chunk in ingested.chunks}
    request_id = f"llm-only:{ingested.manifest.id}"
    errors: list[str] = []

    for attempt in range(MAX_ATTEMPTS):
        prompt = user if attempt == 0 else user + _retry_header(errors)
        try:
            response = llm.json(
                system=system,
                user=prompt,
                schema=response_schema(),
                request_id=request_id,
            )
        except LLMUnavailable as exc:
            raise BaselineError(ingested.manifest.id, str(exc)) from exc
        try:
            answer = validate_response(response.data)
        except _InvalidAnswer as exc:
            errors = exc.errors
            continue

        findings, kept, dropped = postcheck(answer, known)
        warnings = [f"ingest:{item}" for item in ingested.warnings]
        warnings.extend(
            f"cite_outside_corpus:{item.id}"
            for item in findings
            if not (item.cites and all(cite in known for cite in item.cites))
        )
        run_meta_path = settings.runs_dir / meta.run_id / "run.json"
        _write(
            run_meta_path,
            _dump(
                {
                    **meta.__dict__,
                    "scenario": ingested.manifest.id,
                    "mode": "llm_only",
                    "prompt": prompt_version,
                    "chunks": len(ingested.chunks),
                    "findings": len(findings),
                    "claims_kept": kept,
                    "claims_dropped": dropped,
                }
            ),
        )
        return BaselineRun(
            scenario_id=ingested.manifest.id,
            run_id=meta.run_id,
            repeat=meta.repeat,
            findings=findings,
            kept_claims=kept,
            dropped_claims=dropped,
            notes=list(answer.notes),
            warnings=sorted(warnings),
            run_meta_path=run_meta_path,
        )

    raise BaselineError(
        ingested.manifest.id,
        f"ответ не прошёл схему за {MAX_ATTEMPTS} попытки: " + "; ".join(errors[:5]),
    )


__all__ = [
    "BaselineError",
    "BaselineRun",
    "LlmOnlyFinding",
    "PROMPT_VERSION",
    "build_prompt",
    "postcheck",
    "response_schema",
    "rule_block",
    "run_llm_only",
    "validate_response",
]
