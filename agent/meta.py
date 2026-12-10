"""Сквозные проверки качества графа (`X-*`): находки без LLM и без селекторов."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

from agent.models import Finding, FindingType, Severity
from agent.store import GraphStore, compact_iri
from rules.compile import Rule

HEADER = """\
PREFIX sec: <https://uniit.ru/ontology/sec#>
PREFIX ctl: <https://uniit.ru/ontology/ctl#>
PREFIX cat: <https://uniit.ru/ontology/cat#>
PREFIX zone: <https://uniit.ru/ontology/zone#>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
"""

ASSET_TYPES = ("Host", "Service", "Application", "Database", "Account", "NetworkDevice")


class MetaError(Exception):
    """Мета-правило без `check`/`on_fail`, неизвестная функция или битый узел графа."""


@dataclass(frozen=True)
class _Spec:
    severity: Severity
    type: FindingType


def _spec(rule: Rule) -> _Spec:
    if rule.on_fail is None:
        raise MetaError(f"{rule.id}: meta-правило без on_fail (severity/type)")
    return _Spec(severity=rule.on_fail.severity, type=rule.on_fail.type)


def _slug(value: str) -> str:
    return value.partition(":")[2] or value


def _finding(
    rule: Rule,
    *,
    suffix: str,
    subject: str,
    justified_by: Iterable[str],
    message: str,
) -> Finding:
    spec = _spec(rule)
    return Finding(
        id=f"fnd:{rule.id}-{suffix}",
        rule_id=rule.id,
        subject=subject,
        type=spec.type,
        severity=spec.severity,
        justified_by=sorted(set(justified_by)),
        message=message,
    )


def unconfirmed(store: GraphStore, rule: Rule) -> list[Finding]:
    """Мера заявлена `implemented`, но ни одного доказательства нет."""
    rows = store.query(
        HEADER
        + """SELECT ?ci ?asset ?ctl WHERE {
  ?ci a sec:ControlImplementation ;
      sec:status "implemented" ;
      sec:instanceOf ?ctl .
  OPTIONAL { ?ci sec:protects ?asset }
  FILTER NOT EXISTS { ?ci sec:evidencedBy ?ev }
}"""
    )
    findings: list[Finding] = []
    seen_suffixes: dict[str, int] = {}
    for row in sorted(rows, key=lambda item: compact_iri(item["ci"])):
        ci = compact_iri(row["ci"])
        asset = compact_iri(row["asset"]) if row.get("asset") else None
        ctl = compact_iri(row["ctl"])
        target = asset or "активу без владельца"
        base_suffix = ci.partition(":")[2]
        count = seen_suffixes.get(base_suffix, 0)
        seen_suffixes[base_suffix] = count + 1
        suffix = base_suffix if count == 0 else f"{base_suffix}-{count}"
        findings.append(
            _finding(
                rule,
                suffix=suffix,
                subject=ci,
                justified_by={ci, ctl} | ({asset} if asset else set()),
                message=(
                    f"мера {ctl} объявлена внедрённой для {target}, "
                    f"но доказательства ({ci}) в корпусе отсутствуют"
                ),
            )
        )
    return findings


def _interval(row: dict[str, str]) -> tuple[date | None, date | None]:
    return _date(row.get("from")), _date(row.get("to"))


def _date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError as exc:
        raise MetaError(f"дата {value!r} не разбирается как ISO") from exc


def _overlap(left: tuple[date | None, date | None], right: tuple[date | None, date | None]) -> bool:
    left_from, left_to = left
    right_from, right_to = right
    if left_to is not None and right_from is not None and left_to < right_from:
        return False
    return not (right_to is not None and left_from is not None and right_to < left_from)


def contradiction(store: GraphStore, rule: Rule) -> list[Finding]:
    """Одно (субъект, предикат) с разными объектами и пересекающимися периодами."""
    rows = store.query(
        HEADER
        + """SELECT ?stmt ?subject ?predicate ?object ?from ?to WHERE {
  ?stmt a sec:Statement ;
      rdf:subject ?subject ;
      rdf:predicate ?predicate ;
      rdf:object ?object .
  OPTIONAL { ?stmt sec:validFrom ?from }
  OPTIONAL { ?stmt sec:validTo ?to }
}"""
    )
    grouped: dict[tuple[str, str], list[tuple[str, str, tuple[date | None, date | None]]]] = (
        defaultdict(list)
    )
    for row in rows:
        key = (compact_iri(row["subject"]), compact_iri(row["predicate"]))
        grouped[key].append((compact_iri(row["stmt"]), compact_iri(row["object"]), _interval(row)))

    findings: list[Finding] = []
    for (subject, predicate), items in sorted(grouped.items()):
        values = {obj for _, obj, _ in items}
        if len(values) < 2:
            continue
        involved: set[str] = set()
        for index, (stmt_left, obj_left, period_left) in enumerate(items):
            for stmt_right, obj_right, period_right in items[index + 1 :]:
                if obj_left == obj_right or not _overlap(period_left, period_right):
                    continue
                involved.update({stmt_left, stmt_right})
        if not involved:
            continue
        findings.append(
            _finding(
                rule,
                suffix=f"{_slug(subject)}-{predicate.partition(':')[2]}",
                subject=subject,
                justified_by={subject, *involved},
                message=(
                    f"{subject} {predicate}: источники дают разные значения "
                    f"({', '.join(sorted(values))}); нужен разбор человеком, "
                    f"граф не выбирает «более свежий» документ сам"
                ),
            )
        )
    return findings


def unclassified(store: GraphStore, rule: Rule) -> list[Finding]:
    """Актив с ПДн не отнесён ни к одной зоне."""
    types = " ".join(f"sec:{name}" for name in ASSET_TYPES)
    rows = store.query(
        HEADER
        + f"""SELECT ?asset WHERE {{
  ?asset sec:processes cat:PDn .
  ?asset a ?type . VALUES ?type {{ {types} }}
  FILTER NOT EXISTS {{ ?asset sec:inZone ?zone }}
}}"""
    )
    return [
        _finding(
            rule,
            suffix=_slug(compact_iri(row["asset"])),
            subject=compact_iri(row["asset"]),
            justified_by={compact_iri(row["asset"])},
            message="актив обрабатывает персональные данные, но его зона в корпусе не указана",
        )
        for row in sorted(rows, key=lambda item: compact_iri(item["asset"]))
    ]


def orphan(store: GraphStore, rule: Rule) -> list[Finding]:
    """Интернет-доступный сервис без ответственного хоста."""
    rows = store.query(
        HEADER
        + """SELECT ?asset WHERE {
  ?asset a ?type . VALUES ?type { sec:Service sec:Application }
  ?asset sec:inZone zone:internet-facing .
  FILTER NOT EXISTS { ?asset sec:runsOn ?host }
  FILTER NOT EXISTS { ?owner sec:hosts ?asset }
}"""
    )
    return [
        _finding(
            rule,
            suffix=_slug(compact_iri(row["asset"])),
            subject=compact_iri(row["asset"]),
            justified_by={compact_iri(row["asset"])},
            message="интернет-доступный сервис не привязан к хосту: владелец и периметр неизвестны",
        )
        for row in sorted(rows, key=lambda item: compact_iri(item["asset"]))
    ]


FUNCTIONS: dict[str, Callable[[GraphStore, Rule], list[Finding]]] = {
    "unconfirmed": unconfirmed,
    "contradiction": contradiction,
    "unclassified": unclassified,
    "orphan": orphan,
}


def meta_findings(store: GraphStore, rules: Iterable[Rule]) -> list[Finding]:
    """Прогнать все meta-правила каталога и вернуть находки по возрастанию ID."""
    findings: list[Finding] = []
    for rule in rules:
        if rule.kind != "meta":
            continue
        if rule.check is None:
            raise MetaError(f"{rule.id}: meta-правило без check.function")
        function = FUNCTIONS.get(rule.check.function)
        if function is None:
            raise MetaError(f"{rule.id}: неизвестная функция {rule.check.function!r}")
        findings.extend(function(store, rule))

    seen: set[str] = set()
    for item in findings:
        if item.id in seen:
            raise MetaError(f"{item.id}: две находки с одним ID")
        seen.add(item.id)
    return sorted(findings, key=lambda item: item.id)


__all__ = [
    "MetaError",
    "contradiction",
    "meta_findings",
    "orphan",
    "unclassified",
    "unconfirmed",
]
