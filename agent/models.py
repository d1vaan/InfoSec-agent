"""Модели контрактов. Ни I/O, ни логики, ни импортов из `agent.*`."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

DateT = date

Confidence = Literal["EXTRACTED", "INFERRED", "AMBIGUOUS"]
Severity = Literal["critical", "high", "medium", "low", "info"]
CheckStatus = Literal["compliant", "unconfirmed", "planned", "failed", "missing", "unknown"]
FindingType = Literal[
    "missing_control",
    "unconfirmed_control",
    "failed_control",
    "contradiction",
    "data_gap",
    "orphan_asset",
]
EntityType = Literal[
    "System",
    "Zone",
    "Host",
    "Service",
    "Application",
    "Database",
    "Account",
    "NetworkDevice",
    "DataCategory",
    "Requirement",
    "Threat",
    "Control",
    "ControlImplementation",
    "Evidence",
    "Risk",
]
AssetType = Literal["Host", "Service", "Application", "Database", "Account", "NetworkDevice"]
Predicate = Literal[
    "hosts",
    "runsOn",
    "inZone",
    "processes",
    "requires",
    "applicableTo",
    "implements",
    "mitigates",
    "instanceOf",
    "protects",
    "evidencedBy",
    "derivedFrom",
]
DocumentKind = Literal["registry", "architecture", "policy", "config", "evidence", "noise"]
Architecture = Literal["graph", "llm_only"]

ID_PATTERNS: dict[str, re.Pattern[str]] = {
    "asset": re.compile(r"^asset:[a-z0-9][a-z0-9-]*$"),
    "zone": re.compile(r"^zone:[a-z0-9][a-z0-9-]*$"),
    "ctl": re.compile(r"^ctl:[A-Za-z][A-Za-z0-9]*$"),
    "cat": re.compile(r"^cat:[A-Za-z][A-Za-z0-9]*$"),
    "req": re.compile(r"^req:[A-Za-z0-9][A-Za-z0-9._-]*$"),
    "ci": re.compile(r"^ci:[a-z0-9][a-z0-9-]*$"),
    "ev": re.compile(r"^ev:[a-z0-9][a-z0-9-]*$"),
    "doc": re.compile(r"^doc:[a-z0-9][a-z0-9-]*$"),
    "fnd": re.compile(r"^fnd:[A-Za-z0-9][A-Za-z0-9._-]*$"),
    "stmt": re.compile(r"^stmt:[0-9a-f]{16}$"),
}

_ASSET = "asset"
_ENTITY_KINDS = ("asset", "zone", "ctl", "cat", "req", "ci", "ev", "doc")
_REF_KINDS = (*_ENTITY_KINDS, "stmt", "fnd")


def _id_validator(*kinds: str):
    """Строит валидатор ID с разрешёнными префиксами."""

    def check(value: str) -> str:
        prefix, _, rest = value.partition(":")
        if not rest or prefix not in kinds:
            allowed = ", ".join(sorted(kinds))
            raise ValueError(f"недопустимый ID {value!r}: ожидался префикс из [{allowed}]")
        if not ID_PATTERNS[prefix].match(value):
            pattern = ID_PATTERNS[prefix].pattern
            raise ValueError(f"ID {value!r} не соответствует шаблону {pattern}")
        return value

    return check


AssetId = Annotated[str, AfterValidator(_id_validator(_ASSET))]
DocId = Annotated[str, AfterValidator(_id_validator("doc"))]
EntityId = Annotated[str, AfterValidator(_id_validator(*_ENTITY_KINDS))]
RefId = Annotated[str, AfterValidator(_id_validator(*_REF_KINDS))]
StatementId = Annotated[str, AfterValidator(_id_validator("stmt"))]
FindingId = Annotated[str, AfterValidator(_id_validator("fnd"))]
CiId = Annotated[str, AfterValidator(_id_validator("ci"))]
EvId = Annotated[str, AfterValidator(_id_validator("ev"))]
CtlId = Annotated[str, AfterValidator(_id_validator("ctl"))]
ChunkId = Annotated[
    str,
    AfterValidator(
        lambda value: (
            value
            if re.match(r"^doc:[a-z0-9][a-z0-9-]*#c[0-9]{2,3}$", value)
            else _raise_chunk_id(value)
        )
    ),
]

RuleCode = Annotated[str, Field(pattern=r"^[A-Z][A-Za-z0-9.-]*$")]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def _raise_chunk_id(value: str) -> str:
    raise ValueError(f"ID чанка {value!r} должен иметь вид doc:<slug>#cNN")


class _Strict(BaseModel):
    """Базовая модель: лишние поля запрещены."""

    model_config = ConfigDict(extra="forbid")


class SourceRef(_Strict):
    doc: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    span: tuple[Annotated[int, Field(ge=0)], Annotated[int, Field(ge=0)]] | None = None
    quote: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def _span_grows(self) -> SourceRef:
        if self.span is not None and self.span[1] <= self.span[0]:
            raise ValueError("span: конец должен быть больше начала")
        return self


class Document(_Strict):
    id: DocId
    path: str = Field(min_length=1)
    kind: DocumentKind
    date: DateT | None = None
    text: str
    meta: dict[str, str] = Field(default_factory=dict)


class Chunk(_Strict):
    id: ChunkId
    doc_id: DocId
    text: str
    span: tuple[Annotated[int, Field(ge=0)], Annotated[int, Field(ge=0)]]
    page: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _consistent(self) -> Chunk:
        if self.span[1] <= self.span[0]:
            raise ValueError("span: конец должен быть больше начала")
        if not self.id.startswith(f"{self.doc_id}#"):
            raise ValueError(f"ID чанка {self.id!r} не принадлежит документу {self.doc_id!r}")
        return self


class ExtractedEntity(_Strict):
    local_id: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,63}$")
    type: EntityType
    name: str = Field(min_length=1, max_length=200)
    attributes: dict[str, str | int | float | bool] = Field(default_factory=dict)
    confidence: Confidence = "EXTRACTED"
    source: SourceRef


class ExtractedRelation(_Strict):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: str = Field(alias="from", min_length=1)
    predicate: Predicate
    to: str = Field(min_length=1)
    confidence: Confidence = "EXTRACTED"
    source: SourceRef


class ExtractionResult(_Strict):
    document_id: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    entities: list[ExtractedEntity] = Field(default_factory=list, max_length=60)
    relations: list[ExtractedRelation] = Field(default_factory=list, max_length=120)
    warnings: list[str] = Field(default_factory=list)


class Entity(_Strict):
    id: EntityId
    type: EntityType
    name: str = Field(min_length=1, max_length=200)
    attributes: dict[str, str | int | float | bool] = Field(default_factory=dict)
    aliases: list[str] = Field(default_factory=list)
    confidence: Confidence = "EXTRACTED"
    sources: list[SourceRef] = Field(default_factory=list)


class Statement(_Strict):
    id: StatementId
    subject: EntityId
    predicate: Predicate
    object: EntityId
    valid_from: DateT | None = None
    valid_to: DateT | None = None
    recorded_at: DateT
    asserted_by: DocId
    confidence: Confidence
    quote: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validity_order(self) -> Statement:
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to не может быть раньше valid_from")
        return self


class Finding(_Strict):
    id: FindingId
    rule_id: RuleCode
    subject: EntityId
    type: FindingType
    severity: Severity
    status: CheckStatus | None = None
    justified_by: list[RefId] = Field(min_length=1)
    message: str | None = None


class DataGap(_Strict):
    """Правило, по которому нет данных: в графе нет ни одного внедрения нужного типа меры."""

    rule_id: RuleCode
    control: str = Field(min_length=1)
    assets: list[AssetId] = Field(default_factory=list)


class ChecklistRow(_Strict):
    rule_id: RuleCode
    asset_id: AssetId
    status: CheckStatus
    severity_weight: int = Field(ge=1, le=3)
    score: float = Field(ge=0.0, le=1.0)
    ci_id: CiId | None = None
    evidence: list[EvId] = Field(default_factory=list)
    alternatives: list[CiId] = Field(default_factory=list)
    reason: Literal["no_data", "ambiguous"] | None = None


class Coverage(_Strict):
    coverage: float = Field(ge=0.0, le=1.0)
    coverage_by_severity: dict[str, float] = Field(default_factory=dict)
    data_coverage: float = Field(ge=0.0, le=1.0)
    top_gaps: list[str] = Field(default_factory=list)
    assessed_rows: int = Field(default=0, ge=0)


class Claim(_Strict):
    text: str = Field(min_length=1)
    cites: list[RefId] = Field(default_factory=list)


class Explanation(_Strict):
    finding_id: FindingId
    summary: str = ""
    claims: list[Claim] = Field(default_factory=list)
    dropped: list[str] = Field(default_factory=list)
    status: Literal["ok", "failed"] = "ok"


class Violation(_Strict):
    focus_node: str
    path: str | None = None
    message: str
    severity: Literal["Violation", "Warning"]


class ValidationReport(_Strict):
    conforms: bool
    violations: list[Violation] = Field(default_factory=list)
    warnings: list[Violation] = Field(default_factory=list)
    quarantined: list[str] = Field(default_factory=list)


class AssessmentResult(_Strict):
    scenario_id: str = Field(min_length=1)
    checklist: list[ChecklistRow] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    coverage: Coverage
    data_gaps: list[DataGap] = Field(default_factory=list)


class SystemSpec(_Strict):
    id: str = Field(pattern=r"^sys-[a-z0-9-]+$")
    name: str = Field(min_length=1)
    zone: str | None = None


class AssetSpec(_Strict):
    id: AssetId
    type: AssetType
    name: str = Field(min_length=1)
    zone: str = Field(min_length=1)
    data_categories: list[Literal["cat:PDn", "cat:KII", "cat:ST"]] = Field(default_factory=list)
    description: str | None = None


class ControlSpec(_Strict):
    id: CiId
    control: CtlId
    protects: AssetId
    status: Literal["planned", "implemented", "failed", "unconfirmed"]
    evidence: list[str] = Field(default_factory=list)


class DocumentSpec(_Strict):
    path: str = Field(min_length=1)
    kind: DocumentKind
    date: DateT | None = None
    conflict_with: str | None = None


class Manifest(_Strict):
    id: str = Field(pattern=r"^S[0-9]+$")
    title: str = Field(min_length=1)
    system: SystemSpec
    assets: list[AssetSpec] = Field(min_length=1)
    controls: list[ControlSpec] = Field(default_factory=list)
    documents: list[DocumentSpec] = Field(min_length=1)


class ScenarioResult(_Strict):
    findings: list[Finding] = Field(default_factory=list)
    coverage: Coverage
    metrics: dict[str, float] = Field(default_factory=dict)
    metrics_undefined: list[str] = Field(default_factory=list)


class AdmissionStats(_Strict):
    """Счётчики приёмки за прогон: что отбито и сколько раз модель переспросили."""

    retried: int = Field(default=0, ge=0)
    refused_chunks: int = Field(default=0, ge=0)
    dropped_relations: int = Field(default=0, ge=0)
    dropped_entities: int = Field(default=0, ge=0)


class RunResult(_Strict):
    run_id: str = Field(min_length=1)
    architecture: Architecture
    model: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    temperature: float
    corpus_hash: Sha256
    rules_version: str = Field(min_length=1)
    ontology_version: str = Field(min_length=1)
    scenarios: dict[str, ScenarioResult] = Field(default_factory=dict)
    metrics: dict[str, float] = Field(default_factory=dict)
    costs: dict[str, float] = Field(default_factory=dict)
    started_at: datetime | None = None
    repeat: int = Field(default=0, ge=0)
    admission: AdmissionStats = Field(default_factory=AdmissionStats)


__all__ = [
    "AdmissionStats",
    "Architecture",
    "AssessmentResult",
    "AssetId",
    "AssetSpec",
    "AssetType",
    "CheckStatus",
    "ChecklistRow",
    "Chunk",
    "CiId",
    "Claim",
    "Confidence",
    "ControlSpec",
    "Coverage",
    "CtlId",
    "DocId",
    "Document",
    "DocumentKind",
    "DocumentSpec",
    "Entity",
    "EntityId",
    "EntityType",
    "EvId",
    "Explanation",
    "ExtractedEntity",
    "ExtractedRelation",
    "ExtractionResult",
    "Finding",
    "FindingId",
    "FindingType",
    "Manifest",
    "Predicate",
    "ID_PATTERNS",
    "RefId",
    "RunResult",
    "ScenarioResult",
    "Severity",
    "SourceRef",
    "Statement",
    "StatementId",
    "SystemSpec",
    "ValidationReport",
    "Violation",
]
