"""Метрики эксперимента: чистые функции без LLM, документов и правил.

Всё, что здесь считается, считается по графу, находкам, объяснениям и счётчикам
вызовов. «Не определено» возвращается как `None` — ноль означал бы измеренное
отсутствие, которого в этих случаях нет (`docs/05-eval.md`).
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import get_args

from agent.models import EntityType, Explanation, ExtractionResult, Finding
from agent.store import GraphStore, StoreError, compact_iri, expand_iri

GOLD_PREDICATES = (
    "sec:inZone",
    "sec:runsOn",
    "sec:processes",
    "sec:instanceOf",
    "sec:protects",
    "sec:evidencedBy",
)
ENTITY_CLASSES = frozenset(f"sec:{name}" for name in get_args(EntityType))
_QUOTE_WARNING = "quote_not_found:"

METRIC_NAMES = (
    "entity_precision",
    "entity_recall",
    "entity_f1",
    "relation_precision",
    "relation_recall",
    "relation_f1",
    "source_acc",
    "schema_validity",
    "finding_recall",
    "finding_precision",
    "severity_acc",
    "unconfirmed_recall",
    "citation_cov",
    "unsupported_rate",
    "trace_depth",
    "latency_p50_ms",
    "latency_p95_ms",
    "usd",
    "tokens_in",
    "tokens_out",
    "stability",
    "failure_rate",
)


@dataclass(frozen=True)
class Scores:
    """Точность, полнота и F1; `None` — знаменатель нулевой."""

    precision: float | None
    recall: float | None
    f1: float | None


def scores(tp: int, produced: int, expected: int) -> Scores:
    """Счёт по правилу `docs/05-eval.md`: F1 = 2·tp / (выдано + ожидалось)."""
    for label, value in (("tp", tp), ("produced", produced), ("expected", expected)):
        if value < 0:
            raise ValueError(f"{label} отрицательный: {value}")
    if tp > produced:
        raise ValueError(f"tp={tp} больше produced={produced}")
    if tp > expected:
        raise ValueError(f"tp={tp} больше expected={expected}")

    return Scores(
        precision=round(tp / produced, 4) if produced else None,
        recall=round(tp / expected, 4) if expected else None,
        f1=round(2 * tp / (produced + expected), 4) if produced + expected else None,
    )


def _is_node(value: str) -> bool:
    """Узел графа, а не литерал: литерал не разворачивается в IRI."""
    try:
        expand_iri(value)
    except StoreError:
        return False
    return True


def entity_set(store: GraphStore) -> set[tuple[str, str]]:
    """Пары (тип, канонический ID). Провенанс — `sec:Statement`/`sec:Document` — не сущность."""
    result: set[tuple[str, str]] = set()
    for subject, predicate, obj in store.triples():
        if compact_iri(predicate) != "rdf:type" or not _is_node(obj):
            continue
        entity_class = compact_iri(obj)
        if entity_class in ENTITY_CLASSES:
            result.add((entity_class, compact_iri(subject)))
    return result


def relation_set(store: GraphStore) -> set[tuple[str, str, str]]:
    """Тройки (субъект, предикат, объект) по шести связям gold; без реификации."""
    result: set[tuple[str, str, str]] = set()
    for subject, predicate, obj in store.triples():
        if not _is_node(obj):
            continue
        name = compact_iri(predicate)
        if name not in GOLD_PREDICATES:
            continue
        head, tail = compact_iri(subject), compact_iri(obj)
        if head.startswith(("stmt:", "doc:")) or tail.startswith("doc:"):
            continue
        result.add((head, name.split(":", 1)[1], tail))
    return result


def extraction_scores(gold: GraphStore, built: GraphStore) -> dict[str, float | None]:
    """P/R/F1 по сущностям и связям относительно gold-графа сценария.

    Нет gold — нет эталона: обе группы метрик «не определено», а не ноль.
    """
    expected_entities = entity_set(gold)
    expected_relations = relation_set(gold)
    if not expected_entities:
        return dict.fromkeys(
            (
                "entity_precision",
                "entity_recall",
                "entity_f1",
                "relation_precision",
                "relation_recall",
                "relation_f1",
            )
        )

    produced_entities = entity_set(built)
    produced_relations = relation_set(built)
    entity = scores(
        tp=len(expected_entities & produced_entities),
        produced=len(produced_entities),
        expected=len(expected_entities),
    )
    relation = scores(
        tp=len(expected_relations & produced_relations),
        produced=len(produced_relations),
        expected=len(expected_relations),
    )
    return {
        "entity_precision": entity.precision,
        "entity_recall": entity.recall,
        "entity_f1": entity.f1,
        "relation_precision": relation.precision,
        "relation_recall": relation.recall,
        "relation_f1": relation.f1,
    }


def source_accuracy(extractions: Iterable[ExtractionResult]) -> float | None:
    """Доля фактов, чья цитата нашлась в чанке (по предупреждениям `quote_not_found:`)."""
    total = 0
    missing = 0
    for result in extractions:
        total += len(result.entities) + len(result.relations)
        missing += sum(1 for warning in result.warnings if warning.startswith(_QUOTE_WARNING))
    if not total:
        return None
    if missing > total:
        raise ValueError(f"предупреждений о цитатах {missing} больше фактов {total}")
    return round(1 - missing / total, 4)


def schema_validity(*, answers: int, retried: int) -> float | None:
    """Доля ответов, прошедших схему с первой попытки; повтор — вызов с тем же request_id."""
    if answers < 0 or retried < 0:
        raise ValueError("счётчики ответов не могут быть отрицательными")
    if retried > answers:
        raise ValueError(f"повторов {retried} больше ответов {answers}")
    if not answers:
        return None
    return round(1 - retried / answers, 4)


def assessment_scores(report, expected: Sequence) -> dict[str, float | None]:
    """Полнота и точность находок, severity и «не подтверждено» относительно ассертов."""
    matched = report.matched
    asserted = [item for item in matched if item.severity_ok is not None]
    wanted_unconfirmed = {item.id: item.status for item in expected if item.status == "unconfirmed"}
    unconfirmed = [
        item for item in matched if wanted_unconfirmed.get(item.expected_id) == "unconfirmed"
    ]

    return {
        "finding_recall": (
            round(report.true_positives / report.expected_positive, 4)
            if report.expected_positive
            else None
        ),
        "finding_precision": (
            round(report.true_positives / report.produced, 4) if report.produced else None
        ),
        "severity_acc": (
            round(sum(1 for item in asserted if item.severity_ok) / len(asserted), 4)
            if asserted
            else None
        ),
        "unconfirmed_recall": (
            round(sum(1 for item in unconfirmed if item.status_ok) / len(unconfirmed), 4)
            if unconfirmed
            else None
        ),
    }


def claims_metrics(kept: int, dropped: int) -> dict[str, float | None]:
    """Доля утверждений с валидной ссылкой; счёт — по утверждениям, не по ссылкам.

    Общая формула для обеих архитектур: в `graph` проверка ссылки идёт против
    подграфа обоснования, в `llm_only`— против корпуса (`docs/05`).
    """
    total = kept + dropped
    if total <= 0:
        return {"citation_cov": None, "unsupported_rate": None}
    return {
        "citation_cov": round(kept / total, 4),
        "unsupported_rate": round(dropped / total, 4),
    }


def citation_metrics(explanations: Iterable[Explanation]) -> dict[str, float | None]:
    """Доля утверждений с валидной ссылкой после постпроверки; счёт — по утверждениям."""
    kept = 0
    dropped = 0
    for item in explanations:
        kept += len(item.claims)
        dropped += len(item.dropped)
    return claims_metrics(kept, dropped)


def _adjacency(store: GraphStore) -> dict[str, set[str]]:
    """Неориентированный граф узлов; литералы (атрибуты) дугами не считаются."""
    graph: dict[str, set[str]] = defaultdict(set)
    for subject, predicate, obj in store.triples():
        if not _is_node(obj):
            continue
        head, _, tail = compact_iri(subject), predicate, compact_iri(obj)
        graph[head].add(tail)
        graph[tail].add(head)
    return graph


def _distance(graph: dict[str, set[str]], start: str) -> dict[str, int]:
    """Длины кратчайших путей от узла до всех достижимых."""
    origin = compact_iri(str(expand_iri(start)))
    seen = {origin: 0}
    queue = deque([origin])
    while queue:
        node = queue.popleft()
        for neighbour in graph.get(node, ()):
            if neighbour not in seen:
                seen[neighbour] = seen[node] + 1
                queue.append(neighbour)
    return seen


def trace_depth(store: GraphStore, findings: Iterable[Finding]) -> float | None:
    """Средняя длина кратчайшего пути находка → документ; без пути — не участвует."""
    graph = _adjacency(store)
    lengths: list[int] = []
    for item in findings:
        distances = _distance(graph, item.subject)
        reachable = [
            length for node, length in distances.items() if compact_iri(node).startswith("doc:")
        ]
        if reachable:
            lengths.append(min(reachable))
    if not lengths:
        return None
    return round(sum(lengths) / len(lengths), 4)


def stability(sets: Sequence[set[str]]) -> float | None:
    """Средний попарный Jaccard множеств находок между повторами."""
    values: list[float] = []
    for left in range(len(sets)):
        for right in range(left + 1, len(sets)):
            union = sets[left] | sets[right]
            if union:
                values.append(len(sets[left] & sets[right]) / len(union))
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def percentile(values: Sequence[float], quantile: float) -> float | None:
    """Перцентиль линейной интерполяцией; пустой ряд — «не определено»."""
    if not 0 <= quantile <= 100:
        raise ValueError(f"перцентиль вне диапазона 0–100: {quantile}")
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile / 100
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return round(float(ordered[low]), 4)
    weight = position - low
    return round(ordered[low] * (1 - weight) + ordered[high] * weight, 4)


def latency(seconds: Sequence[float]) -> dict[str, float | None]:
    """p50/p95 задержки вызова в миллисекундах."""
    return {
        "latency_p50_ms": _ms(percentile(seconds, 50)),
        "latency_p95_ms": _ms(percentile(seconds, 95)),
    }


def _ms(value: float | None) -> float | None:
    return None if value is None else round(value * 1000, 1)


__all__ = [
    "ENTITY_CLASSES",
    "GOLD_PREDICATES",
    "METRIC_NAMES",
    "Scores",
    "assessment_scores",
    "citation_metrics",
    "claims_metrics",
    "entity_set",
    "extraction_scores",
    "latency",
    "percentile",
    "relation_set",
    "schema_validity",
    "scores",
    "source_accuracy",
    "stability",
    "trace_depth",
]
