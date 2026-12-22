"""FR-9. Просмотр готовых снимков без запуска оценки или обращения к модели."""

import json
import os
import re
from html import escape
from pathlib import Path

import streamlit as st
import yaml
from pyvis.network import Network
from rdflib import RDF, Graph, Namespace

from agent.store import compact_iri, expand_iri

ROOT = Path(__file__).resolve().parents[1]
SEC = Namespace("https://uniit.ru/ontology/sec#")
LEVEL = {"high": "Высокая", "medium": "Средняя", "low": "Низкая", "critical": "Критическая"}
STATE = {
    "planned": "Мера запланирована",
    "unconfirmed": "Нет подтверждения",
    "failed": "Мера не работает",
    "missing": "Мера отсутствует",
    "X-CONTRADICTION": "Противоречие",
    "X-UNCLASSIFIED": "Не указана зона",
    "X-UNCONFIRMED": "Нет подтверждения",
}
REL = {
    "inZone": "Зона",
    "processes": "Обрабатывает",
    "protects": "Защищает",
    "status": "Статус",
    "runsOn": "Развёрнут на",
    "instanceOf": "Мера",
    "type": "Тип",
}


def sources(graph: Graph, finding: dict, claims: list[dict], control: str) -> dict:
    refs = [ref for c in claims for ref in c["cites"]] + finding["justified_by"]
    subject = expand_iri(finding["subject"])
    related = {subject}
    for ci in graph.subjects(SEC.protects, subject):
        if control and (ci, SEC.instanceOf, expand_iri(control)) in graph:
            related.add(ci)
    items = {}
    for stmt, doc in graph.subject_objects(SEC.assertedBy):
        sid = compact_iri(str(stmt))
        node = graph.value(stmt, RDF.subject)
        if sid not in refs and node not in related:
            continue
        path = graph.value(doc, SEC.path)
        quote = graph.value(stmt, SEC.quote)
        if not path or not quote:
            continue
        pred = str(graph.value(stmt, RDF.predicate)).split("#")[-1]
        items[sid] = (
            str(path),
            str(quote),
            compact_iri(str(node)),
            REL.get(pred, pred),
            compact_iri(str(graph.value(stmt, RDF.object))),
        )
    return dict(
        sorted(
            items.items(), key=lambda pair: (pair[1][3] != "Статус", pair[0] not in refs, pair[0])
        )
    )


def excerpt(folder: Path, path: str, quote: str) -> None:
    doc = (folder / path).resolve()
    if not doc.is_relative_to(folder.resolve()) or not doc.is_file():
        st.warning("Исходный документ недоступен.")
        st.text(quote)
        return
    text = doc.read_text(encoding="utf-8")
    match = re.search(r"\s+".join(map(re.escape, quote.split())), text)
    if not match:
        st.warning("Цитата из графа не найдена в текущей версии документа.")
        st.text(quote)
        return
    start, end = match.span()
    st.caption(f"{path}  ·  строка {text.count(chr(10), 0, start) + 1}")
    left = text[max(0, start - 120) : start]
    right = text[end : end + 120]
    st.markdown(
        f'<div class="quote">{escape(left)}<mark>{escape(match[0])}</mark>{escape(right)}</div>',
        unsafe_allow_html=True,
    )
    with st.expander("Весь документ"):
        st.text(text)


@st.cache_data(show_spinner=False, max_entries=64)
def diagram(edges: list[tuple[str, str, str]], selected: tuple) -> str:
    net = Network(height="280px", width="100%", directed=True, cdn_resources="in_line")
    for src, rel, dst in edges:
        for node in (src, dst):
            net.add_node(
                node,
                label=node,
                shape="box",
                margin=10,
                color="#99f6e4" if node in selected else "#e2e8f0",
            )
        net.add_edge(
            src,
            dst,
            label=rel,
            color="#0f766e" if (src, rel, dst) == selected else "#94a3b8",
            font={"size": 12, "align": "middle"},
        )
    net.set_options(
        '{"layout":{"randomSeed":7},"physics":{"barnesHut":{"springLength":195}},'
        '"interaction":{"zoomView":false}}'
    )
    # В режиме in_line PyVis всё ещё подключает Bootstrap с CDN.
    return re.sub(
        r'<link\s+href="https://cdn.jsdelivr.net/.*?</script>', "", net.generate_html(), flags=re.S
    )


def main() -> None:
    st.set_page_config(page_title="Аудит ИБ", layout="wide", page_icon="🛡️")
    st.markdown(
        """<style>
    .block-container{max-width:1350px;padding-top:3.7rem}
    .quote{background:#f1f5f9;color:#334155;padding:16px 20px;border-radius:10px;
    white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.65}
    mark{background:#99f6e4;color:#134e4a;padding:2px 0}
    div.stButton button{justify-content:flex-start;text-align:left;border-radius:10px}
    div.stButton button[kind=primary]{background:#115e59;border-color:#115e59}
    </style>""",
        unsafe_allow_html=True,
    )
    snapshot = os.getenv("UI_SNAPSHOT")
    scenarios = ["S2", "S3", "S1", "S9"]
    default = os.getenv("UI_SCENARIO", "S2")
    head, menu = st.columns([3, 1])
    scenario = menu.selectbox("Сценарий", scenarios, index=scenarios.index(default))
    folder = ROOT / "data/scenarios" / scenario
    manifest = yaml.safe_load((folder / "manifest.yaml").read_text())
    head.caption("INFOSEC   /   АУДИТ ЗАЩИЩЁННОСТИ" + ("   /   ДЕМО" if snapshot else ""))
    head.header(manifest["system"]["name"])
    out = Path(snapshot) / scenario if snapshot else ROOT / "eval/results"
    graph_file = (out if snapshot else ROOT / "data/graph") / f"{scenario}.ttl"
    assessment = (out if snapshot else out / f"{scenario}-assess") / "assess.json"
    explanation = (out if snapshot else out / f"{scenario}-explain") / "explain.json"
    if not assessment.exists() or not graph_file.exists():
        st.info(f"Нет готового снимка. Запустите make ui S={scenario}")
        return
    data = json.loads(assessment.read_text())
    answers = json.loads(explanation.read_text()) if explanation.exists() else {}
    if data["scenario_id"] != scenario or answers.get("scenario_id", scenario) != scenario:
        st.error("Артефакты относятся к разным сценариям.")
        return
    findings = data["findings"]
    cov = data["coverage"]
    a, b, c = st.columns(3)
    a.metric("Находки", len(findings))
    b.metric("Покрытие требований", f"{cov['coverage']:.0%}")
    c.metric("Полнота данных", f"{cov['data_coverage']:.0%}")
    st.divider()
    if not findings:
        st.info("Нет данных для оценки." if not cov["assessed_rows"] else "Находок нет.")
        return
    graph = Graph().parse(graph_file, format="turtle")
    names = {asset["id"]: asset["name"] for asset in manifest["assets"]}
    rules = {
        r["id"]: r for r in yaml.safe_load((ROOT / "rules/fstec17-core.yaml").read_text())["rules"]
    }
    left, right = st.columns([1, 2], gap="large")
    with left:
        level = st.selectbox(
            "Критичность",
            ["Все", *dict.fromkeys(LEVEL[f["severity"]] for f in findings)],
            key=f"level-{scenario}",
        )
        visible = [f for f in findings if level in ("Все", LEVEL[f["severity"]])]
        key = f"active-{scenario}"
        if st.session_state.get(key) not in [f["id"] for f in visible]:
            st.session_state[key] = visible[0]["id"]
        for f in visible:
            subject = f["subject"]
            name = names.get(subject) or graph.value(expand_iri(subject), SEC.name) or subject
            label = f"**{name}**  \n{f['rule_id']} · {LEVEL[f['severity']]}"
            st.button(
                label,
                key=f["id"],
                use_container_width=True,
                type="primary" if st.session_state[key] == f["id"] else "secondary",
                on_click=st.session_state.update,
                args=({key: f["id"]},),
            )
    with right:
        f = next(x for x in visible if x["id"] == st.session_state[key])
        rule = rules[f["rule_id"]]
        status = STATE.get(f["status"] or f["rule_id"], "Требует проверки")
        tone = "red" if f["severity"] == "high" else "orange"
        st.markdown(f":{tone}[**{LEVEL[f['severity']]} критичность**]   ·   {status}")
        st.subheader(rule["description"])
        st.caption(f"{f['subject']}  ·  {rule.get('ref', f['rule_id'])}")
        if f["message"]:
            st.write(f["message"])
        answer = next(
            (
                x
                for x in answers.get("explanations", [])
                if x["finding_id"] == f["id"] and x["status"] == "ok"
            ),
            {},
        )
        claims = answer.get("claims", [])
        items = sources(graph, f, claims, rule.get("require", {}).get("control", ""))
        why, network = st.tabs(["Почему", "Граф связей"])
        with why:
            if not answer:
                st.caption("Готового объяснения нет. Ниже — данные графа.")
            if items:
                ids = list(items)

                def label_for(sid: str) -> str:
                    path, _, _, rel, obj = items[sid]
                    return (
                        f"{ids.index(sid) + 1}. {rel} · {STATE.get(obj, obj)} — {Path(path).name}"
                    )

                chosen = st.selectbox(
                    "Источник утверждения", ids, format_func=label_for, key=f"source-{f['id']}"
                )
                path, quote, src, rel, obj = items[chosen]
                st.caption(f"{src} → {rel} → {obj}   ·   {chosen}")
                if chosen not in f["justified_by"] and not any(
                    chosen in c["cites"] for c in claims
                ):
                    st.caption("Связанный факт из графа · контекст находки")
                excerpt(folder, path, quote)
            else:
                st.info("В графе нет цитат для этой находки.")
            with st.expander("Объяснение и ссылки", expanded=not items):
                st.caption(f["id"])
                if answer:
                    st.write(answer["summary"])
                for idx, claim in enumerate(claims):
                    st.write(claim["text"])
                    st.caption(" · ".join(claim["cites"]))
                    for ref in claim["cites"]:
                        if ref in items:
                            st.button(
                                "К цитате · " + ref,
                                key=f"jump-{f['id']}-{ref}-{idx}",
                                on_click=st.session_state.update,
                                args=({f"source-{f['id']}": ref},),
                            )
                st.caption("Основания оценки · " + " · ".join(f["justified_by"]))
        with network:
            edges = list(dict.fromkeys(v[2:] for v in items.values()))
            if edges:
                st.caption("Бирюзовым выделена связь из выбранного источника.")
                st.components.v1.html(diagram(edges, items[chosen][2:]), height=310)
            else:
                st.info("Нет связей с цитатами.")


main()
