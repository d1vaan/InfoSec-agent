"""Ожидаемые находки сценария: загрузка и сопоставление с выданными."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent.models import CheckStatus, EntityId, FindingId, RefId, RuleCode, Severity

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCENARIOS = ROOT / "data" / "scenarios"


class DatasetError(Exception):
    """Файл ожидаемых находок не найден или не соответствует контракту."""

    def __init__(self, path: str | Path, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = str(path)
        self.reason = reason


class ExpectedFinding(BaseModel):
    """Один ассерт датасета: что агент обязан выдать или не должен выдавать."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: FindingId
    rule: RuleCode
    asset: EntityId
    severity: Severity | None = None
    status: CheckStatus | None = None
    required_evidence: list[RefId] = Field(default_factory=list)
    forbidden: bool = False
    notes: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        """Пара, по которой ассерт сверяется с находкой."""
        return (self.rule, self.asset)


@dataclass(frozen=True)
class MatchedFinding:
    """Совпадение ожидания с выданной находкой и проверки полей."""

    expected_id: str
    produced_id: str
    severity_ok: bool | None
    status_ok: bool | None


class ProducedFinding(Protocol):
    """Что нужно от выданной находки, чтобы её можно было сопоставить с ассертом.

    Ветка `graph` отдаёт `agent.models.Finding`, ветка `llm_only`—свой ответ
    модели; сверка идёт по паре (правило, актив), поэтому общего у них только
    эти поля.
    """

    id: str
    rule_id: str
    subject: str
    severity: str
    status: str | None


@dataclass
class MatchReport:
    """Результат сопоставления: что совпало, что пропущено, что лишнее."""

    matched: list[MatchedFinding] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    unexpected: list[str] = field(default_factory=list)
    forbidden_hits: list[str] = field(default_factory=list)
    expected_positive: int = 0
    produced: int = 0

    @property
    def false_positives(self) -> int:
        """Лишние находки и срабатывания по запрещающим ассертам вместе."""
        return len(self.unexpected) + len(self.forbidden_hits)

    @property
    def true_positives(self) -> int:
        """Сколько ожидаемых находок агент действительно выдал."""
        return len(self.matched)


def _findings_path(path: Path) -> Path:
    if path.is_file():
        return path
    for candidate in (path / "findings.yaml", path / "expected" / "findings.yaml"):
        if candidate.is_file():
            return candidate
    raise DatasetError(path, "нет findings.yaml (ни в каталоге, ни в expected/)")


def _load_items(path: Path) -> list[ExpectedFinding]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise DatasetError(path, f"битый YAML: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise DatasetError(path, "ожидался непустой список ассертов")

    items: list[ExpectedFinding] = []
    seen: dict[tuple[str, str], str] = {}
    for index, record in enumerate(raw, start=1):
        try:
            item = ExpectedFinding.model_validate(record)
        except ValidationError as exc:
            first = exc.errors()[0]
            where = "/".join(str(part) for part in first["loc"]) or "запись"
            raise DatasetError(path, f"запись №{index} ({where}): {first['msg']}") from exc
        if item.key in seen:
            raise DatasetError(
                path,
                f"пара (rule, asset) встречается дважды: {item.key} — {seen[item.key]} и {item.id}",
            )
        seen[item.key] = item.id
        items.append(item)
    return items


def load_expected(
    target: str | Path,
    *,
    scenarios_dir: Path | None = None,
) -> list[ExpectedFinding]:
    """Загрузить и проверить ассерты сценария; `target` — ID, каталог или файл."""
    base = Path(scenarios_dir) if scenarios_dir is not None else DEFAULT_SCENARIOS
    path = Path(target)
    if not path.is_absolute() and not path.exists():
        path = base / path
    return _load_items(_findings_path(path))


def match(produced: Sequence[ProducedFinding], expected: list[ExpectedFinding]) -> MatchReport:
    """Сопоставить находки с ассертами по паре (rule, asset)."""
    report = MatchReport(
        expected_positive=sum(1 for item in expected if not item.forbidden),
        produced=len(produced),
    )
    by_key = {item.key: item for item in expected}
    matched_keys: set[tuple[str, str]] = set()

    for finding in produced:
        key = (finding.rule_id, finding.subject)
        item = by_key.get(key)
        if item is None:
            report.unexpected.append(finding.id)
            continue
        if item.forbidden:
            report.forbidden_hits.append(finding.id)
            continue
        if key in matched_keys:
            report.unexpected.append(finding.id)
            continue
        matched_keys.add(key)
        report.matched.append(
            MatchedFinding(
                expected_id=item.id,
                produced_id=finding.id,
                severity_ok=None if item.severity is None else item.severity == finding.severity,
                status_ok=None if item.status is None else item.status == finding.status,
            )
        )

    report.missed = [
        item.id for item in expected if not item.forbidden and item.key not in matched_keys
    ]
    return report


__all__ = [
    "DEFAULT_SCENARIOS",
    "DatasetError",
    "ExpectedFinding",
    "MatchReport",
    "MatchedFinding",
    "ProducedFinding",
    "load_expected",
    "match",
]
