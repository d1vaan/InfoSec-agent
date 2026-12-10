"""Оценка по правилам: граф → checklist, findings, coverage. Без LLM и текстов."""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from agent.meta import meta_findings
from agent.models import (
    AssessmentResult,
    ChecklistRow,
    CheckStatus,
    Coverage,
    DataGap,
    Finding,
)
from agent.store import GraphStore, compact_iri
from rules.compile import CompiledRule, Rule, compile_file

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RULES = ROOT / "rules" / "fstec17-core.yaml"
GRAPH_DIR = Path("data") / "graph"
RESULTS_DIR = Path("eval") / "results"

SEVERITY_WEIGHT: dict[str, int] = {
    "critical": 3,
    "high": 3,
    "medium": 2,
    "low": 1,
    "info": 1,
}
WEIGHT_LABEL: dict[int, str] = {3: "high", 2: "medium", 1: "low"}
SCORE: dict[CheckStatus, float] = {
    "compliant": 1.0,
    "unconfirmed": 0.5,
    "planned": 0.5,
    "failed": 0.0,
    "missing": 0.0,
    "unknown": 0.0,
}
PRIORITY: dict[CheckStatus, int] = {
    "compliant": 0,
    "unconfirmed": 1,
    "planned": 2,
    "failed": 3,
    "missing": 4,
    "unknown": 5,
}
STATUSES = frozenset({"planned", "implemented", "failed", "unconfirmed"})

QUERY_HEADER = """\
PREFIX sec: <https://uniit.ru/ontology/sec#>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX ctl: <https://uniit.ru/ontology/ctl#>
"""


class AssessError(Exception):
    """Некорректный вход оценки: нет правила, актив не того вида, битый узел."""


@dataclass(frozen=True)
class _Impl:
    ci: str
    status: str
    evidence: tuple[str, ...]


def _severity(rule: Rule) -> int:
    spec = rule.on_fail or rule.on_partial
    if spec is None:
        return 1
    return SEVERITY_WEIGHT[spec.severity]


def _status(impl: _Impl, rule: Rule) -> CheckStatus:
    acceptable = (
        set(rule.require.status) if rule.require and rule.require.status else {"implemented"}
    )
    if impl.status == "failed":
        return "failed"
    if impl.status == "planned":
        return "planned"
    if impl.status != "implemented" or impl.status not in acceptable:
        return "unconfirmed"
    required = rule.require is not None and rule.require.evidence == "required"
    return "compliant" if impl.evidence or not required else "unconfirmed"


def _implementations(store: GraphStore, rule: CompiledRule) -> dict[str, list[_Impl]]:
    """Строки SPARQL → внедрения меры по активам, без дублей доказательств."""
    grouped: dict[str, dict[str | None, tuple[str, set[str]]]] = defaultdict(dict)
    for row in store.query(rule.sparql):
        asset = compact_iri(row["asset"])
        if not asset.startswith("asset:"):
            raise AssessError(f"{rule.id}: {asset} не является активом (asset:<slug>)")
        ci = compact_iri(row["ci"]) if row.get("ci") else None
        if ci is not None and not ci.startswith("ci:"):
            raise AssessError(f"{rule.id}: {ci} не является внедрением меры (ci:<slug>)")
        status = row.get("status", "")
        status = status if status in STATUSES else "unconfirmed"
        evidence = row.get("evidence")
        entry = grouped[asset].setdefault(ci, (status, set()))
        if evidence:
            evidence_id = compact_iri(evidence)
            if not evidence_id.startswith("ev:"):
                raise AssessError(
                    f"{rule.id}: {evidence_id} не является доказательством (ev:<slug>)"
                )
            entry[1].add(evidence_id)

    result: dict[str, list[_Impl]] = {}
    for asset, implementations in grouped.items():
        result[asset] = [
            _Impl(ci=ci, status=status, evidence=tuple(sorted(items)))
            for ci, (status, items) in sorted(implementations.items(), key=lambda kv: kv[0] or "")
            if ci is not None
        ]
    return result


def _statements_by_asset(store: GraphStore) -> dict[str, list[str]]:
    rows = store.query(
        QUERY_HEADER + "SELECT ?stmt ?asset WHERE { ?stmt a sec:Statement ; rdf:subject ?asset }"
    )
    result: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        result[compact_iri(row["asset"])].append(compact_iri(row["stmt"]))
    return {asset: sorted(items) for asset, items in result.items()}


def _ambiguous_assets(store: GraphStore) -> set[str]:
    rows = store.query(QUERY_HEADER + 'SELECT ?asset WHERE { ?asset sec:confidence "AMBIGUOUS" }')
    return {compact_iri(row["asset"]) for row in rows}


def _any_control_exists(store: GraphStore, control_iri: str) -> bool:
    """True если в графе есть хотя бы одно внедрение меры с instanceOf `control_iri`."""
    rows = store.query(
        QUERY_HEADER
        + "SELECT ?ci WHERE {"
        + f"  ?ci a sec:ControlImplementation ; sec:instanceOf {control_iri}"
        + "} LIMIT 1"
    )
    return len(rows) > 0


def _finding(rule: Rule, asset: str, status: CheckStatus, justified: list[str]) -> Finding | None:
    if status in {"missing", "failed"}:
        spec = rule.on_fail
    elif status in {"unconfirmed", "planned"}:
        spec = rule.on_partial or rule.on_fail
    else:
        spec = None
    if spec is None:
        return None
    return Finding(
        id=f"fnd:{rule.id}-{asset.removeprefix('asset:')}",
        rule_id=rule.id,
        subject=asset,
        type=spec.type,
        severity=spec.severity,
        status=status,
        justified_by=justified,
    )


def assess(
    store: GraphStore,
    compiled: list[CompiledRule],
    *,
    only_rule: str | None = None,
    scenario_id: str = "unknown",
) -> AssessmentResult:
    """Проверить граф правилами и собрать checklist, находки и покрытие."""
    known = {item.id: item for item in compiled}
    if only_rule is not None and only_rule not in known:
        raise AssessError(f"правила {only_rule!r} нет в каталоге")

    rules = [known[only_rule]] if only_rule else compiled
    control_rules = [item for item in rules if item.kind != "meta"]
    meta_rules = [item for item in rules if item.kind == "meta"]

    statements = _statements_by_asset(store)
    ambiguous = _ambiguous_assets(store)

    rows: list[ChecklistRow] = []
    findings: list[Finding] = []
    data_gaps: list[DataGap] = []

    for compiled_rule in control_rules:
        rule = compiled_rule.rule
        weight = _severity(rule)
        control_iri: str = rule.require.control if rule.require else ""
        any_exists = _any_control_exists(store, control_iri) if control_iri else True
        no_data_assets: list[str] = []

        for asset, implementations in _implementations(store, compiled_rule).items():
            if asset in ambiguous:
                rows.append(
                    ChecklistRow(
                        rule_id=rule.id,
                        asset_id=asset,
                        status="unknown",
                        severity_weight=weight,
                        score=0.0,
                        reason="ambiguous",
                    )
                )
                continue

            if not implementations and not any_exists:
                rows.append(
                    ChecklistRow(
                        rule_id=rule.id,
                        asset_id=asset,
                        status="unknown",
                        severity_weight=weight,
                        score=0.0,
                        reason="no_data",
                    )
                )
                no_data_assets.append(asset)
                continue

            justified = [asset, *statements.get(asset, []), f"req:{rule.id}"]
            if not implementations:
                status: CheckStatus = "missing"
                winner = None
                alternatives: list[str] = []
                evidence: list[str] = []
            else:
                impl_scored = [(_status(item, rule), item) for item in implementations]
                status, winner = min(impl_scored, key=lambda pair: (PRIORITY[pair[0]], pair[1].ci))
                alternatives = [item.ci for _, item in impl_scored if item.ci != winner.ci]
                forbidden = rule.require is not None and rule.require.evidence == "forbidden"
                evidence = [] if forbidden else list(winner.evidence)

            rows.append(
                ChecklistRow(
                    rule_id=rule.id,
                    asset_id=asset,
                    status=status,
                    severity_weight=weight,
                    score=SCORE[status],
                    ci_id=winner.ci if winner else None,
                    evidence=evidence,
                    alternatives=alternatives,
                )
            )
            finding = _finding(rule, asset, status, justified)
            if finding is not None:
                findings.append(finding)

        if no_data_assets and control_iri:
            data_gaps.append(DataGap(rule_id=rule.id, control=control_iri, assets=no_data_assets))

    findings.extend(meta_findings(store, [item.rule for item in meta_rules]))
    rows.sort(key=lambda item: (item.rule_id, item.asset_id))
    findings.sort(key=lambda item: (item.rule_id, item.id))
    return AssessmentResult(
        scenario_id=scenario_id,
        checklist=rows,
        findings=findings,
        coverage=coverage(rows),
        data_gaps=data_gaps,
    )


def coverage(rows: list[ChecklistRow]) -> Coverage:
    """Покрытие по формуле ADR-0003; `unknown` — вне знаменателя."""
    scored = [row for row in rows if row.status != "unknown"]
    total = sum(row.severity_weight for row in scored)
    earned = sum(row.severity_weight * row.score for row in scored)

    by_severity: dict[str, float] = {}
    for weight, label in WEIGHT_LABEL.items():
        group = [row for row in scored if row.severity_weight == weight]
        if group:
            denominator = sum(row.severity_weight for row in group)
            numerator = sum(row.severity_weight * row.score for row in group)
            by_severity[label] = round(numerator / denominator, 4)

    losses: dict[str, float] = defaultdict(float)
    for row in scored:
        losses[row.rule_id] += row.severity_weight * (1.0 - row.score)
    ranked = sorted(losses.items(), key=lambda pair: (-pair[1], pair[0]))
    top_gaps = [rule_id for rule_id, loss in ranked if loss > 0][:5]

    total_rows = len(rows)
    assessed_rows = len(scored)
    return Coverage(
        coverage=round(earned / total, 4) if total else 0.0,
        coverage_by_severity=by_severity,
        data_coverage=round(assessed_rows / total_rows, 4) if total_rows else 0.0,
        top_gaps=top_gaps,
        assessed_rows=assessed_rows,
    )


def _print_result(result: AssessmentResult) -> None:
    print(f"{'Правило':<20} {'Актив':<22} {'Статус':<12} {'Вес':>4} {'Балл':>5}")
    for row in result.checklist:
        print(
            f"{row.rule_id:<20} {row.asset_id:<22} {row.status:<12}"
            f" {row.severity_weight:>4} {row.score:>5.1f}"
        )
    parts = [f"покрытие {result.coverage.coverage:.2f}"]
    parts += [f"{key} {value:.2f}" for key, value in result.coverage.coverage_by_severity.items()]
    parts.append(f"data_coverage {result.coverage.data_coverage:.2f}")
    print(" | ".join(parts))


def main(argv: list[str] | None = None) -> int:
    """CLI: граф сценария → assess.json, таблица и покрытие в stdout."""
    parser = argparse.ArgumentParser(prog="python -m agent.assess")
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--only-rule", default=None)
    parser.add_argument("--graph", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--rules", type=Path, default=DEFAULT_RULES)
    args = parser.parse_args(argv)

    graph_path = args.graph or GRAPH_DIR / f"{args.scenario}.ttl"
    out_path = args.out or RESULTS_DIR / f"{args.scenario}-assess" / "assess.json"
    if not graph_path.is_file():
        print(f"нет графа сценария: {graph_path}", file=sys.stderr)
        return 2

    store = _open_store()
    try:
        store.load(graph_path.read_text(encoding="utf-8"))
        result = assess(
            store,
            compile_file(args.rules),
            only_rule=args.only_rule,
            scenario_id=args.scenario,
        )
    except AssessError as exc:
        print(f"оценка не выполнена: {exc}", file=sys.stderr)
        return 2

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    _print_result(result)
    print(f"записано: {out_path}")
    return 0


def _open_store() -> GraphStore:
    from agent.store import open_store

    return open_store(backend="memory")


if __name__ == "__main__":
    raise SystemExit(main())
