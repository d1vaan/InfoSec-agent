"""Контракт U-13: подграф обоснования и объяснение с проверкой ссылок."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from agent import explain as explain_module
from agent.build import build_scenario
from agent.explain import (
    MAX_TRIPLES,
    PROMPT_VERSION,
    ExplainError,
    allowed_ids,
    build_prompt,
    build_subgraph,
    explain,
    main,
    postcheck,
    unsupported_claim_rate,
)
from agent.llm.client import LlmResponse, LLMResponseError, LLMUnavailable, RecordedClient
from agent.models import Claim, Explanation, Finding
from agent.settings import Settings
from agent.store import compact_iri, expand_iri, open_store

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "data" / "fixtures" / "graph" / "S9.expected.ttl"
FIXTURES = ROOT / "data" / "fixtures" / "llm" / "explain-v1" / "S9"
CATALOG = ROOT / "rules" / "fstec17-core.yaml"
ALLOWED_HEADER = "Допустимые ID"

# Состав подграфа обоснования для FINDING в S9 — записан, а не вычислен: это то, что
# видит модель и что проходит постпроверку. Снимок с `S9.expected.ttl`.
S9_SUBGRAPH = [
    "asset:db-pdn-s2 rdf:type sec:Database",
    "asset:db-pdn-s2 sec:inZone zone:dmz",
    "asset:db-pdn-s2 sec:processes cat:PDn",
    "stmt:ac8fd2f6b074f124 rdf:object zone:dmz",
    "stmt:ac8fd2f6b074f124 rdf:subject asset:db-pdn-s2",
    "stmt:ac8fd2f6b074f124 rdf:type sec:Statement",
    "stmt:ac8fd2f6b074f124 sec:assertedBy doc:registry",
    "stmt:f34e03385b62b38b rdf:object cat:PDn",
    "stmt:f34e03385b62b38b rdf:subject asset:db-pdn-s2",
    "stmt:f34e03385b62b38b rdf:type sec:Statement",
    "stmt:f34e03385b62b38b sec:assertedBy doc:registry",
]

# Ссылки, разрешённые для объяснения этой находки: узлы подграфа, которые выглядят
# как ID сущности. Классы онтологии (`sec:Database`) и литералы сюда не входят.
S9_ALLOWED_IDS = [
    "asset:db-pdn-s2",
    "cat:PDn",
    "doc:registry",
    "stmt:ac8fd2f6b074f124",
    "stmt:f34e03385b62b38b",
    "zone:dmz",
]

SUBGRAPH_DRIVER = '''
"""Собрать подграф обоснования в чистом процессе и напечатать компактными строками."""

import json
import sys
from pathlib import Path

from agent.explain import build_subgraph
from agent.models import Finding
from agent.store import compact_iri, open_store

subject = sys.argv[1]
finding = Finding(
    id="fnd:probe",
    rule_id="FSTEC17-IAF.1",
    subject=subject,
    type="missing_control",
    severity="high",
    status="missing",
    justified_by=[subject],
)
store = open_store(backend="memory")
store.load(Path(sys.argv[2]).read_text(encoding="utf-8"))
triples = build_subgraph(store, finding)
print(json.dumps([" ".join(compact_iri(v) for v in t) for t in triples]))
'''


FINDING = Finding(
    id="fnd:FSTEC17-IAF.1-db-pdn-s2",
    rule_id="FSTEC17-IAF.1",
    subject="asset:db-pdn-s2",
    type="missing_control",
    severity="high",
    status="missing",
    justified_by=[
        "asset:db-pdn-s2",
        "stmt:ac8fd2f6b074f124",
        "stmt:f34e03385b62b38b",
        "req:FSTEC17-IAF.1",
    ],
)


@pytest.fixture(scope="module")
def golden():
    store = open_store(backend="memory")
    store.load(GOLDEN.read_text(encoding="utf-8"))
    return store


class StubClient:
    """Клиент, отдающий заранее заданные ответы по порядку; помнит каждый промпт."""

    def __init__(self, *answers: dict) -> None:
        self._answers = list(answers)
        self.calls = 0
        self.prompts: list[str] = []

    @property
    def last_user(self) -> str:
        return self.prompts[-1] if self.prompts else ""

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls += 1
        self.prompts.append(user)
        data = self._answers[min(self.calls - 1, len(self._answers) - 1)]
        return LlmResponse(data=data, model="stub", tokens_in=0, tokens_out=0, usd=0.0, seconds=0.0)


class RaisingClient:
    """Клиент, который всегда отказывается; считает вызовы, чтобы ловить лишние ретраи."""

    def __init__(self, error: Exception) -> None:
        self._error = error
        self.calls = 0

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls += 1
        raise self._error


def claim(text: str, *cites: str) -> Claim:
    return Claim.model_validate({"text": text, "cites": list(cites)})


def subgraph_lines(triples: list) -> list[str]:
    """Подграф строками «субъект предикат объект» — в том виде, в каком его видит модель."""
    return [" ".join(compact_iri(value) for value in triple) for triple in triples]


def allowed_block(prompt: str) -> list[str]:
    """Список после заголовка «Допустимые ID»: только эти ссылки разрешены в `cites`."""
    tail = prompt.split(ALLOWED_HEADER, 1)[1]
    return [item.strip() for item in tail.splitlines()[1].split(",") if item.strip()]


# --- подграф --------------------------------------------------------------


def test_subgraph_contains_asset_facts(golden) -> None:
    triples = build_subgraph(golden, FINDING)

    assert (
        "https://uniit.ru/id/asset/db-pdn-s2",
        "https://uniit.ru/ontology/sec#inZone",
        "https://uniit.ru/ontology/zone#dmz",
    ) in triples
    assert any("db-pdn-s2" in subject for subject, _, _ in triples)


def test_subgraph_reaches_statements_of_finding(golden) -> None:
    triples = build_subgraph(golden, FINDING)

    subjects = {subject for subject, _, _ in triples}
    assert "https://uniit.ru/id/stmt/ac8fd2f6b074f124" in subjects
    assert "https://uniit.ru/id/stmt/f34e03385b62b38b" in subjects


def test_subgraph_skips_unrelated_asset(golden) -> None:
    triples = build_subgraph(golden, FINDING)

    assert not any("web-pay-01" in " ".join(triple) for triple in triples)


def test_subgraph_matches_the_recorded_composition(golden) -> None:
    """Обход обязан давать записанный состав, а не «сам себе равный дважды за процесс».

    Два вызова одной функции в одном процессе не видят зависимости от порядка
    обхода словарей и множеств: поэтому состав подграфа здесь записан.
    """
    assert subgraph_lines(build_subgraph(golden, FINDING)) == S9_SUBGRAPH


def test_subgraph_composition_survives_a_fresh_process(tmp_path: Path) -> None:
    """Тот же состав — в чистом процессе с другим `PYTHONHASHSEED` (ADR-0006 § 1)."""
    script = tmp_path / "subgraph_driver.py"
    script.write_text(SUBGRAPH_DRIVER, encoding="utf-8")
    process = subprocess.run(
        [sys.executable, str(script), FINDING.subject, str(GOLDEN)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONHASHSEED": "7", "PYTHONPATH": str(ROOT)},
        cwd=ROOT,
        timeout=600,
    )

    assert process.returncode == 0, process.stderr[-2000:]
    assert json.loads(process.stdout.strip().splitlines()[-1]) == S9_SUBGRAPH


def test_subgraph_limit_is_the_adr_value() -> None:
    """Лимит обоснования — 40 троек (ADR-0006): больше модель не видит, и это контракт."""
    assert MAX_TRIPLES == 40


def test_subgraph_stops_at_max_triples(golden) -> None:
    """При остановке на лимите важнен состав: модель видит первые тройки по порядку."""
    triples = build_subgraph(golden, FINDING, max_triples=3)

    assert subgraph_lines(triples) == S9_SUBGRAPH[:3]
    assert triples == sorted(triples)


def test_subgraph_rejects_non_positive_limit(golden) -> None:
    with pytest.raises(ValueError):
        build_subgraph(golden, FINDING, max_triples=0)


def test_subgraph_of_missing_node_is_empty(golden) -> None:
    stranger = FINDING.model_copy(update={"subject": "asset:ghost-01"})

    assert build_subgraph(golden, stranger) == []


def test_explain_refuses_an_empty_subgraph() -> None:
    """Пустой подграф — отказ, а не вызов модели: объяснять было нечем (U-13)."""
    client = StubClient({"summary": "выдумка", "claims": []})

    with pytest.raises(ExplainError, match="пустой подграф"):
        explain(FINDING, [], client)

    assert client.calls == 0


def test_prompt_lists_only_graph_ids(golden) -> None:
    subgraph = build_subgraph(golden, FINDING)

    system, user = build_prompt(FINDING, subgraph)

    assert "asset:db-pdn-s2" in user
    assert "stmt:ac8fd2f6b074f124" in user
    assert "zone:dmz" in user
    assert "asset:web-pay-01" not in user
    assert "JSON" in system


# --- допустимые ссылки -----------------------------------------------------


def test_allowed_ids_are_the_entity_nodes_of_the_subgraph(golden) -> None:
    """Разрешить ссылаться можно только на узлы подграфа-сущности (ADR-0006 § 3)."""
    subgraph = build_subgraph(golden, FINDING)

    assert sorted(allowed_ids(subgraph)) == S9_ALLOWED_IDS


def test_allowed_ids_ignore_classes_and_literals() -> None:
    """Класс онтологии и литерал — не ссылка: их нельзя ни сослать, ни проверить."""
    subgraph = [
        (
            str(expand_iri("asset:probe-a")),
            str(expand_iri("rdf:type")),
            str(expand_iri("sec:Database")),
        ),
        (
            str(expand_iri("asset:probe-a")),
            str(expand_iri("sec:inZone")),
            str(expand_iri("zone:dmz")),
        ),
        (str(expand_iri("asset:probe-a")), str(expand_iri("sec:owner")), "Иванов И. И."),
        (
            str(expand_iri("asset:probe-a")),
            str(expand_iri("sec:homepage")),
            "https://example.org/page",
        ),
    ]

    assert allowed_ids(subgraph) == {"asset:probe-a", "zone:dmz"}


def test_prompt_block_lists_exactly_the_allowed_ids(golden) -> None:
    """Модель обязана видеть перечень разрешённых ID: без него блок в промпте пуст.

    Подстрока ID встречается и в блоке троек, поэтому «`zone:dmz` есть в промпте»
    не отличает удалённый перечень от присутствующего.
    """
    subgraph = build_subgraph(golden, FINDING)

    _, user = build_prompt(FINDING, subgraph)

    assert f"{ALLOWED_HEADER} (только они разрешены в cites):" in user
    assert allowed_block(user) == S9_ALLOWED_IDS


# --- постпроверка ---------------------------------------------------------


def allowed_of(store, finding) -> set[str]:
    return {
        compact_iri(value)
        for triple in build_subgraph(store, finding)
        for value in (triple[0], triple[2])
        if value.startswith("https://uniit.ru/id/")
    }


def test_postcheck_keeps_valid_claims() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        summary="Мера отсутствует",
        claims=[claim("База в демилитаризованной зоне", "asset:db-pdn-s2", "zone:dmz")],
    )

    result = postcheck(explanation, {"asset:db-pdn-s2", "zone:dmz"})

    assert result.claims == explanation.claims
    assert result.dropped == []


def test_postcheck_drops_foreign_citation() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        claims=[
            claim("База в демилитаризованной зоне", "asset:db-pdn-s2"),
            claim("Политика требует MFA", "doc:policy-2025"),
        ],
    )

    result = postcheck(explanation, {"asset:db-pdn-s2"})

    assert [item.text for item in result.claims] == ["База в демилитаризованной зоне"]
    assert result.dropped == ["Политика требует MFA"]


def test_postcheck_drops_empty_cites() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        claims=[claim("Мера не внедрена"), claim("Зона — dmz", "zone:dmz")],
    )

    result = postcheck(explanation, {"zone:dmz"})

    assert [item.text for item in result.claims] == ["Зона — dmz"]
    assert result.dropped == ["Мера не внедрена"]


def test_postcheck_drops_claim_with_one_bad_cite() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        claims=[claim("База в зоне", "asset:db-pdn-s2", "doc:policy-2025")],
    )

    result = postcheck(explanation, {"asset:db-pdn-s2"})

    assert result.claims == []
    assert result.dropped == ["База в зоне"]


def test_postcheck_preserves_total_claims() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        claims=[claim("а", "asset:db-pdn-s2"), claim("б", "doc:ghost"), claim("в")],
        dropped=["старое"],
    )

    result = postcheck(explanation, {"asset:db-pdn-s2"})

    before = len(explanation.claims) + len(explanation.dropped)
    after = len(result.claims) + len(result.dropped)
    assert before == after == 4


def test_unsupported_rate_is_share_of_dropped() -> None:
    explanation = Explanation(
        finding_id=FINDING.id,
        claims=[claim("а", "asset:db-pdn-s2")],
        dropped=["б", "в"],
    )

    assert unsupported_claim_rate(explanation) == round(2 / 3, 4)


def test_unsupported_rate_without_claims_is_zero() -> None:
    assert unsupported_claim_rate(Explanation(finding_id=FINDING.id)) == 0.0


# --- вызов модели ---------------------------------------------------------


def test_explain_uses_fixture_and_drops_broken_claim() -> None:
    subgraph = build_subgraph(_golden_store(), FINDING)

    result = explain(FINDING, subgraph, RecordedClient(FIXTURES))

    assert result.finding_id == FINDING.id
    assert result.status == "ok"
    assert len(result.claims) == 2
    assert result.dropped == ["Политика 2025 требует MFA для всех баз с ПДн"]
    assert all(item.cites for item in result.claims)


def test_explain_passes_allowed_ids_to_prompt() -> None:
    """Объяснение отправляет модели перечень из подграфа, а не «что-то похожее»."""
    client = StubClient({"summary": "", "claims": [{"text": "Зона — dmz", "cites": ["zone:dmz"]}]})
    subgraph = build_subgraph(_golden_store(), FINDING)

    explain(FINDING, subgraph, client)

    assert allowed_block(client.last_user) == sorted(allowed_ids(subgraph))


def test_explain_retries_once_on_invalid_answer() -> None:
    client = StubClient(
        {"summary": 1, "claims": []},
        {"summary": "ok", "claims": [{"text": "Зона — dmz", "cites": ["zone:dmz"]}]},
    )

    result = explain(FINDING, build_subgraph(_golden_store(), FINDING), client)

    assert client.calls == 2
    assert len(result.claims) == 1


def test_explain_retry_carries_the_validation_errors() -> None:
    """Ретрай — это «вот что не прошло», а не та же просьба молча (U-13, AGENTS.md)."""
    client = StubClient(
        {"summary": 1, "claims": []},
        {"summary": "ok", "claims": [{"text": "Зона — dmz", "cites": ["zone:dmz"]}]},
    )

    explain(FINDING, build_subgraph(_golden_store(), FINDING), client)

    first, second = client.prompts
    assert "Предыдущий ответ отклонён валидатором" not in first
    assert second.startswith(first), "второй промпт обязан сохранить исходную задачу"
    assert "Предыдущий ответ отклонён валидатором" in second
    assert "summary: 1 is not of type 'string'" in second
    assert allowed_block(second) == allowed_block(first), "ретрай не теряет подграф"


def test_explain_gives_up_after_retry() -> None:
    client = StubClient({"summary": 1, "claims": []})

    with pytest.raises(ExplainError, match="not of type") as exc:
        explain(FINDING, build_subgraph(_golden_store(), FINDING), client)

    assert client.calls == 2
    assert FINDING.id in str(exc.value)


def test_explain_wraps_unavailable_model(tmp_path: Path) -> None:
    with pytest.raises(ExplainError, match="нет фикстуры"):
        explain(FINDING, build_subgraph(_golden_store(), FINDING), RecordedClient(tmp_path))


def test_explain_does_not_retry_when_the_model_is_unavailable() -> None:
    """Отказ «модель недоступна» не повторяется: живой ретрай был бы платным вызовом."""
    client = RaisingClient(LLMUnavailable("шлюз не отвечает"))

    with pytest.raises(ExplainError, match="шлюз не отвечает"):
        explain(FINDING, build_subgraph(_golden_store(), FINDING), client)

    assert client.calls == 1


def test_explain_turns_a_refused_answer_into_a_failed_finding() -> None:
    """Обрезанный ответ (ADR-0017 § 3) — отказ по находке, а не ошибка всего прогона.

    `LLMResponseError` — тот же класс, что и у битой фикстуры: без конвертации он
    разрывал `main` целиком, и `explain.json` не записывался ни для одной находки.
    """
    client = RaisingClient(LLMResponseError('{"summary": "об', "ответ обрезан на лимите 4000"))

    with pytest.raises(ExplainError, match="обрезан") as exc:
        explain(FINDING, build_subgraph(_golden_store(), FINDING), client)

    assert client.calls == 1
    assert exc.value.finding_id == FINDING.id


def test_explain_turns_a_broken_fixture_into_a_failed_finding(tmp_path: Path) -> None:
    """Файл с испорченным JSON читается как отказ находки, а не как падение прогона."""
    path = tmp_path / f"{FINDING.id.replace(':', '_')}.json"
    path.write_text('{"request_id": "x", "data": ', encoding="utf-8")

    with pytest.raises(ExplainError, match="битая фикстура"):
        explain(FINDING, build_subgraph(_golden_store(), FINDING), RecordedClient(tmp_path))


def _golden_store():
    store = open_store(backend="memory")
    store.load(GOLDEN.read_text(encoding="utf-8"))
    return store


# --- CLI ------------------------------------------------------------------


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "data" / "graph").mkdir(parents=True)
    (tmp_path / "data" / "graph" / "S9.ttl").write_text(
        GOLDEN.read_text(encoding="utf-8"), encoding="utf-8"
    )
    target = tmp_path / "data" / "fixtures" / "llm" / "explain-v1" / "S9"
    target.mkdir(parents=True)
    for item in FIXTURES.glob("*.json"):
        (target / item.name).write_text(item.read_text(encoding="utf-8"), encoding="utf-8")
    return tmp_path


def test_cli_explains_every_finding(workspace: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(workspace)

    code = main(["--scenario", "S9"])

    out = workspace / "eval" / "results" / "S9-explain" / "explain.json"
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0
    assert payload["scenario_id"] == "S9"
    # СП-2: в S9 ни одна требуемая мера не заявлена — все строки no_data,
    # находок нет, объяснять нечего.
    assert payload["explanations"] == []
    assert payload["unsupported_claim_rate"] == 0
    assert "S9" in capsys.readouterr().out


def test_cli_missing_graph_exits_2(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)

    code = main(["--scenario", "S1"])

    assert code == 2
    assert "S1" in capsys.readouterr().err


def test_cli_live_and_record_conflict_exits_2(tmp_path: Path, monkeypatch, capsys) -> None:
    """`--record` сам объясняет живым вызовом, `--live` рядом с ним — ошибка конфига."""
    (tmp_path / "data" / "graph").mkdir(parents=True)
    (tmp_path / "data" / "graph" / "S9.ttl").write_text(
        GOLDEN.read_text(encoding="utf-8"), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)

    code = main(["--scenario", "S9", "--live", "--record"])

    assert code == 2
    assert "--record" in capsys.readouterr().err


class StubLiveClient:
    """«Живой» объяснитель: отдаёт один и тот же ответ, сеть не трогает."""

    def __init__(self, settings: Any = None, model: str = "stub") -> None:
        self.model = model

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        return LlmResponse(
            data={
                "summary": "Мера не подтверждена доказательством.",
                "claims": [{"text": "Документов, подтверждающих меру, нет.", "cites": []}],
            },
            model=self.model,
            tokens_in=10,
            tokens_out=5,
            usd=0.0,
            seconds=0.1,
        )


class TwoOfThreeClient:
    """«Живой» объяснитель с известной долей отбраковки: 2 ссылки из подграфа, 1 из головы."""

    def __init__(self, settings: Any = None, model: str = "stub") -> None:
        self.model = model

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        allowed = allowed_block(user)
        assert len(allowed) >= 2, f"{request_id}: в подграфе нет двух допустимых ID"
        return LlmResponse(
            data={
                "summary": "Мера не подтверждена доказательством.",
                "claims": [
                    {"text": "Актив стоит в указанной зоне", "cites": [allowed[0]]},
                    {"text": "Данные актива — персональные", "cites": [allowed[1]]},
                    {"text": "Политика требует MFA для всех баз", "cites": ["doc:policy-no-such"]},
                ],
            },
            model=self.model,
            tokens_in=10,
            tokens_out=5,
            usd=0.0,
            seconds=0.1,
        )


def s2_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Граф S2 и «живой» объяснитель в песочнице: ответы записываются в песочницу."""
    s2 = ROOT / "data" / "scenarios" / "S2"
    s2_fixtures = ROOT / "data" / "fixtures" / "llm" / "extract-v1" / "S2"
    settings = Settings(
        llm_backend="recorded",
        extractor_model="recorded",
        explainer_model="stub",
        fixtures_dir=s2_fixtures,
        prompt_version="v1",
        graph_dir=tmp_path / "data" / "graph",
        runs_dir=tmp_path / "eval" / "results",
    )
    summary = build_scenario(s2, settings, RecordedClient(s2_fixtures), run_date=date(2026, 12, 9))
    assert summary.graph_path.is_file()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(explain_module, "load_settings", lambda **_: settings)
    monkeypatch.setattr(explain_module, "LiteLLMClient", StubLiveClient)


def test_cli_record_saves_explanations_that_replay_offline(tmp_path: Path, monkeypatch) -> None:
    """Живое объяснение обязано оставлять то, чем оно воспроизводится без сети (T-36)."""
    s2_workspace(tmp_path, monkeypatch)

    live = main(["--scenario", "S2", "--record"])
    recorded = sorted((tmp_path / "data" / "fixtures" / "llm" / "explain-v1" / "S2").glob("*.json"))
    live_payload = json.loads(
        (tmp_path / "eval" / "results" / "S2-explain" / "explain.json").read_text(encoding="utf-8")
    )

    assert live == 0
    assert len(recorded) == len(live_payload["explanations"]) > 0
    for item in recorded:
        body = json.loads(item.read_text(encoding="utf-8"))
        assert body["prompt_version"] == PROMPT_VERSION, "запись обязана знать свой промпт"

    replay = main(["--scenario", "S2"])
    replay_payload = json.loads(
        (tmp_path / "eval" / "results" / "S2-explain" / "explain.json").read_text(encoding="utf-8")
    )

    assert replay == 0
    assert replay_payload["explanations"] == live_payload["explanations"]


def explain_payload(tmp_path: Path, scenario: str = "S2") -> dict[str, Any]:
    """Содержимое `explain.json` прогона из песочницы."""
    path = tmp_path / "eval" / "results" / f"{scenario}-explain" / "explain.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_cli_exits_2_when_findings_have_no_fixtures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Находки есть, объяснять нечем: без каталога ответов прогон не стартует (U-13).

    Иначе прогон дал бы код 0 и полный список отказов — «всё объяснено, только ничем».
    """
    s2_workspace(tmp_path, monkeypatch)

    code = main(["--scenario", "S2"])

    errors = capsys.readouterr().err
    assert code == 2
    assert "фикстур" in errors
    assert not (tmp_path / "eval" / "results" / "S2-explain" / "explain.json").exists()


def test_cli_marks_only_the_broken_finding_as_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Один испорченный ответ — отказ одной находки, остальные объясняются (ADR-0017 § 3).

    До правки `LLMResponseError` проходил мимо `main`: падал весь CLI, и `explain.json`
    не записывался ни для одной находки корпуса.
    """
    s2_workspace(tmp_path, monkeypatch)
    assert main(["--scenario", "S2", "--record"]) == 0
    catalog = tmp_path / "data" / "fixtures" / "llm" / "explain-v1" / "S2"
    broken = sorted(catalog.glob("*.json"))[0]
    victim = str(json.loads(broken.read_text(encoding="utf-8"))["request_id"])
    broken.write_text('{"request_id": ', encoding="utf-8")

    code = main(["--scenario", "S2"])

    rows = explain_payload(tmp_path)["explanations"]
    captured = capsys.readouterr()
    assert code == 0
    assert len(rows) == len(list(catalog.glob("*.json")))
    assert [row["finding_id"] for row in rows if row["status"] == "failed"] == [victim]
    assert "битая фикстура" in next(row for row in rows if row["finding_id"] == victim)["summary"]
    assert all(row["status"] == "ok" for row in rows if row["finding_id"] != victim)
    assert victim in captured.err
    assert "объяснений 8, отказов 1" in captured.out


def test_cli_reports_the_share_of_dropped_claims(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`unsupported_claim_rate` в отчёте — доля отброшенных утверждений, а не ноль.

    Одна и та же заглушка даёт на каждую находку три утверждения, одно из которых
    сослано вне подграфа: значит, в отчёте обязано лежать 1/3.
    """
    s2_workspace(tmp_path, monkeypatch)
    monkeypatch.setattr(explain_module, "LiteLLMClient", TwoOfThreeClient)

    code = main(["--scenario", "S2", "--live"])

    payload = explain_payload(tmp_path)
    rows = payload["explanations"]
    assert code == 0
    assert rows and all(row["status"] == "ok" for row in rows)
    assert all(len(row["claims"]) == 2 and len(row["dropped"]) == 1 for row in rows)
    assert payload["unsupported_claim_rate"] == pytest.approx(1 / 3, abs=1e-4), (
        "агрегат округляется до четырёх знаков"
    )
    assert not (tmp_path / "data" / "fixtures" / "llm" / "explain-v1" / "S2").exists(), (
        "ответы оставляет только --record: --live не должен менять фикстуры"
    )


def test_cli_offline_refuses_explanations_recorded_for_another_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Объяснение, записанное под другую подсказку, офлайн не принимается (F-35).

    id находок повторяются между корпусами, поэтому чужой ответ выглядит правдоподобно:
    отличает его только версия промпта рядом с `request_id`. Отказ клиента стал отказом
    находки (F-30), поэтому прогон не падает, а остаётся без единого объяснения — и
    пишет в каждую строку причину с чужой версией.
    """
    s2_workspace(tmp_path, monkeypatch)
    assert main(["--scenario", "S2", "--record"]) == 0
    for item in (tmp_path / "data" / "fixtures" / "llm" / "explain-v1" / "S2").glob("*.json"):
        body = json.loads(item.read_text(encoding="utf-8"))
        body["prompt_version"] = "explain-v9"
        item.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")

    code = main(["--scenario", "S2"])

    rows = explain_payload(tmp_path)["explanations"]
    captured = capsys.readouterr()
    assert rows
    assert code == 0
    assert all(row["status"] == "failed" for row in rows)
    assert all("explain-v9" in row["summary"] for row in rows)
    assert all(row["claims"] == [] for row in rows), "чужим текстом объяснения не пишутся"
    assert "объяснений 0, отказов" in captured.out
