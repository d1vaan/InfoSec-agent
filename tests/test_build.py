"""Контракт U-14: сборка графа сценария одной командой."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agent.build import BuildBudget, BuildInvalid, BuildSummary, build_scenario, main
from agent.extract import build_prompt
from agent.ingest import IngestError, ingest_scenario
from agent.llm.client import LlmResponse, LLMUnavailable, RecordedClient
from agent.pricing import SpendLedger, load_registry
from agent.settings import Settings
from agent.store import open_store

ROOT = Path(__file__).resolve().parents[1]
S9 = ROOT / "data" / "scenarios" / "S9"
LLM_FIXTURES = ROOT / "data" / "fixtures" / "llm"
FIXTURES = LLM_FIXTURES / "extract-v1" / "S9"
GOLDEN = ROOT / "data" / "fixtures" / "graph" / "S9.expected.ttl"
GOLDEN_TRIPLES = 58
RUN_DATE = date(2026, 12, 9)
NOW = datetime(2026, 12, 9, 15, 30, 5, tzinfo=UTC)


def settings_for(root: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "llm_backend": "recorded",
        "extractor_model": "recorded",
        "explainer_model": "recorded",
        "fixtures_dir": FIXTURES,
        "prompt_version": "v1",
        "graph_dir": root / "data" / "graph",
        "runs_dir": root / "eval" / "results",
    }
    values.update(overrides)
    return Settings(**values)


def tamper_catalog(source: Path, target: Path, version: str) -> str:
    """Копия каталога записанных ответов под другой версией промпта; возвращает id запроса.

    Нужна для проверок «каталог назван версией промпта, а поле внутри врёт»:
    править ответы в репозитории нельзя, а подменить версию другим способом нельзя.
    """
    target.mkdir(parents=True, exist_ok=True)
    request_id = ""
    for item in sorted(source.glob("*.json")):
        payload = json.loads(item.read_text(encoding="utf-8"))
        payload["prompt_version"] = version
        request_id = str(payload["request_id"])
        (target / item.name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return request_id


class CountingClient:
    """Обёртка, считающая реальные вызовы модели (промахи кэша)."""

    def __init__(self, inner: RecordedClient) -> None:
        self._inner = inner
        self.calls = 0

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls += 1
        return self._inner.json(system=system, user=user, schema=schema, request_id=request_id)


class SelectiveClient:
    """Пустое извлечение для всех чанков; на перечисленных — отказ модели."""

    def __init__(self, fail: set[str] | None = None) -> None:
        self.fail = fail or set()
        self.calls = 0

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls += 1
        if request_id in self.fail:
            raise LLMUnavailable(f"отказ модели на {request_id}")
        doc_id = request_id.split("#")[0]
        return LlmResponse(
            data={
                "document_id": doc_id,
                "chunk_id": request_id,
                "entities": [],
                "relations": [],
                "warnings": [],
            },
            model="stub",
            tokens_in=0,
            tokens_out=0,
            usd=0.0,
            seconds=0.0,
        )


def bulk_scenario(root: Path, *, blocks: int = 20, scenario_id: str = "S8") -> Path:
    """Сценарий из одного длинного документа: много чанков для порога карантина."""
    scenario = root / "data" / "scenarios" / scenario_id
    (scenario / "docs").mkdir(parents=True)
    paragraph = "Актив описан в реестре и размещён в демилитаризованной зоне. "
    text = "".join(f"Запись {index:02d}. {paragraph * 8}\n\n" for index in range(blocks))
    (scenario / "docs" / "registry.md").write_text(text, encoding="utf-8")
    (scenario / "manifest.yaml").write_text(
        f"id: {scenario_id}\n"
        "title: Объёмная фикстура\n"
        "system:\n"
        "  id: sys-bulk\n"
        "  name: АИС «Объём»\n"
        "  zone: zone:dmz\n"
        "assets:\n"
        "  - id: asset:bulk-01\n"
        "    type: Host\n"
        "    name: Узел объёмной фикстуры\n"
        "    zone: zone:dmz\n"
        "documents:\n"
        "  - path: docs/registry.md\n"
        "    kind: registry\n",
        encoding="utf-8",
    )
    return scenario


# --- сборка ---------------------------------------------------------------


def test_build_summary_describes_run(tmp_path: Path) -> None:
    summary = build_scenario(
        S9, settings_for(tmp_path), RecordedClient(FIXTURES), run_date=RUN_DATE
    )

    assert isinstance(summary, BuildSummary)
    assert summary.scenario_id == "S9"
    assert summary.run_date == RUN_DATE
    assert (summary.documents, summary.chunks, summary.extracted) == (5, 6, 6)
    assert summary.quarantined_chunks == []
    assert summary.statements == 3
    assert summary.triples == GOLDEN_TRIPLES
    assert summary.quarantine_share == 0.0


def test_build_graph_matches_golden(tmp_path: Path) -> None:
    summary = build_scenario(
        S9, settings_for(tmp_path), RecordedClient(FIXTURES), run_date=RUN_DATE
    )

    golden = open_store(backend="memory")
    golden.load(GOLDEN.read_text(encoding="utf-8"))

    assert summary.canonical_hash == golden.canonical_hash()
    assert summary.triples == len(golden)


def test_build_writes_graph_shacl_and_extractions(tmp_path: Path) -> None:
    summary = build_scenario(
        S9, settings_for(tmp_path), RecordedClient(FIXTURES), run_date=RUN_DATE, now=NOW
    )

    runs = tmp_path / "eval" / "results" / summary.run_id
    assert summary.run_id == "20261209T153005Z__recorded__graph__t0"
    assert summary.graph_path == tmp_path / "data" / "graph" / "S9.ttl"
    assert summary.shacl_path == runs / "shacl.json"
    assert summary.extractions_path == runs / "extractions.json"
    assert summary.run_meta_path == runs / "run.json"

    turtle = summary.graph_path.read_text(encoding="utf-8")
    assert "sec:Statement" in turtle

    report = json.loads(summary.shacl_path.read_text(encoding="utf-8"))
    assert report["conforms"] is True
    assert report["quarantined"] == []

    extractions = json.loads(summary.extractions_path.read_text(encoding="utf-8"))
    assert [item["chunk_id"] for item in extractions] == [
        "doc:registry#c00",
        "doc:registry#c01",
        "doc:charter#c00",
        "doc:support-regulation#c00",
        "doc:safety-instruction#c00",
        "doc:order-2019#c00",
    ]

    meta = json.loads(summary.run_meta_path.read_text(encoding="utf-8"))
    assert meta["run_id"] == summary.run_id
    assert meta["architecture"] == "graph"
    assert meta["prompt_version"] == "v1"
    assert meta["rules_version"] == "1"
    assert meta["ontology_version"] == "0.1.4"
    assert meta["corpus_hash"] == summary.corpus_hash
    assert meta["max_output_tokens"] == 8192
    assert meta["reasoning_effort"] is None


def test_run_json_records_the_generation_parameters(tmp_path: Path) -> None:
    """`run.json` обязан содержать бюджет ответа и режим рассуждения (ADR-0017 § 4, F-29).

    Без этих двух полей прогон не повторяется: модель с другим бюджетом или другим
    режимом рассуждения даёт другой ответ, а паспорт выглядит одинаково.
    """
    settings = settings_for(tmp_path, max_output_tokens=4096, reasoning_effort="low")

    summary = build_scenario(S9, settings, RecordedClient(FIXTURES), run_date=RUN_DATE, now=NOW)

    meta = json.loads(summary.run_meta_path.read_text(encoding="utf-8"))
    assert meta["max_output_tokens"] == 4096
    assert meta["reasoning_effort"] == "low"


def test_build_run_meta_distinguishes_repeats(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    client = RecordedClient(FIXTURES)

    first = build_scenario(S9, settings, client, run_date=RUN_DATE, now=NOW)
    second = build_scenario(S9, settings, client, run_date=RUN_DATE, now=NOW + timedelta(seconds=1))

    assert first.run_id != second.run_id
    assert first.shacl_path.parent != second.shacl_path.parent
    assert first.corpus_hash == second.corpus_hash


def test_repeat_build_is_served_from_cache(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    client = CountingClient(RecordedClient(FIXTURES))

    first = build_scenario(S9, settings, client, run_date=RUN_DATE)
    calls_after_first = client.calls
    second = build_scenario(S9, settings, client, run_date=RUN_DATE)

    assert calls_after_first == 6
    assert client.calls == calls_after_first
    assert second.canonical_hash == first.canonical_hash


def test_build_numbered_repeat_gets_its_own_directory(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    client = RecordedClient(FIXTURES)

    base = build_scenario(S9, settings, client, run_date=RUN_DATE, now=NOW)
    repeat = build_scenario(S9, settings, client, run_date=RUN_DATE, now=NOW, repeat=2)

    assert base.run_id == "20261209T153005Z__recorded__graph__t0"
    assert repeat.run_id.endswith("__r2")
    assert repeat.shacl_path.parent != base.shacl_path.parent
    assert repeat.corpus_hash == base.corpus_hash


def test_build_without_cache_asks_the_model_again(tmp_path: Path) -> None:
    """Живой повтор обязан быть независимым: тот же ответ модели — не измерение."""
    settings = settings_for(tmp_path)
    client = CountingClient(RecordedClient(FIXTURES))

    build_scenario(S9, settings, client, run_date=RUN_DATE, now=NOW, use_cache=False)
    calls_after_first = client.calls
    build_scenario(S9, settings, client, run_date=RUN_DATE, now=NOW, repeat=2, use_cache=False)

    assert calls_after_first == 6
    assert client.calls == 2 * calls_after_first


def test_build_quarantines_failed_chunk_and_continues(tmp_path: Path) -> None:
    scenario = bulk_scenario(tmp_path)
    chunks = ingest_scenario(scenario).chunks
    assert len(chunks) >= 5
    victim = chunks[1].id

    summary = build_scenario(
        scenario, settings_for(tmp_path), SelectiveClient({victim}), run_date=RUN_DATE
    )

    assert summary.quarantined_chunks == [victim]
    assert summary.extracted == len(chunks) - 1
    assert summary.quarantine_share < 0.2
    assert summary.graph_path.is_file()
    assert any(warning.startswith(f"chunk_quarantined:{victim}") for warning in summary.warnings)


def test_record_dir_saves_answers_that_offline_replays(tmp_path: Path) -> None:
    """Живой прогон обязан оставлять то, чем он воспроизводится без сети (T-36)."""
    record = tmp_path / "extract-v2" / "S9"
    settings = settings_for(tmp_path, prompt_version="v2")

    live = build_scenario(
        S9, settings, SelectiveClient(), run_date=RUN_DATE, now=NOW, record_dir=record
    )
    assert live.extracted == 6
    assert len(list(record.glob("*.json"))) == 6
    written = json.loads(next(iter(record.glob("*.json"))).read_text(encoding="utf-8"))
    assert written["prompt_version"] == "extract-v2", "запись обязана знать свой промпт"

    replay = build_scenario(
        S9,
        settings,
        RecordedClient(record, prompt_version="extract-v2"),
        run_date=RUN_DATE,
        now=NOW + timedelta(hours=1),
        use_cache=False,
    )
    assert (replay.triples, replay.statements) == (live.triples, live.statements)
    assert replay.quarantined_chunks == live.quarantined_chunks


def test_replay_refuses_answers_recorded_for_another_prompt(tmp_path: Path) -> None:
    """Записи `extract-v2` не годятся прогону с другим промптом: прогон недействителен (F-35).

    Каждый чанк спотыкается о версию, карантин перевешивает порог, и `build` падает, а
    не выдаёт граф, молча собранный из ответов другой подсказки. Кэш выключен: иначе
    повтор получился бы из кэша первого прогона, а не из фикстур.
    """
    record = tmp_path / "extract-v2" / "S9"
    build_scenario(
        S9,
        settings_for(tmp_path, prompt_version="v2"),
        SelectiveClient(),
        run_date=RUN_DATE,
        now=NOW,
        record_dir=record,
    )

    with pytest.raises(BuildInvalid, match="карантин"):
        build_scenario(
            S9,
            settings_for(tmp_path, prompt_version="v2"),
            RecordedClient(record, prompt_version="extract-v1"),
            run_date=RUN_DATE,
            now=NOW,
            use_cache=False,
        )


def test_build_fails_when_quarantine_is_too_big(tmp_path: Path) -> None:
    scenario = bulk_scenario(tmp_path)
    chunks = ingest_scenario(scenario).chunks
    client = SelectiveClient({chunk.id for chunk in chunks})

    with pytest.raises(BuildInvalid) as exc:
        build_scenario(scenario, settings_for(tmp_path), client, run_date=RUN_DATE)

    assert "S8" in str(exc.value)
    assert not (tmp_path / "data" / "graph" / "S8.ttl").exists()


def test_build_rejects_directory_without_manifest(tmp_path: Path) -> None:
    with pytest.raises(IngestError):
        build_scenario(
            tmp_path / "missing",
            settings_for(tmp_path),
            RecordedClient(FIXTURES),
            run_date=RUN_DATE,
        )


# --- CLI ------------------------------------------------------------------


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "data" / "scenarios").mkdir(parents=True)
    shutil.copytree(S9, tmp_path / "data" / "scenarios" / "S9")
    shutil.copytree(FIXTURES, tmp_path / "data" / "fixtures" / "llm" / "extract-v1" / "S9")
    return tmp_path


def test_cli_offline_builds_scenario(workspace: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(workspace)

    code = main(["--scenario", "S9", "--offline", "--run-date", "2026-12-09"])

    graph = workspace / "data" / "graph" / "S9.ttl"
    assert code == 0
    assert graph.is_file() and graph.stat().st_size > 0
    out = capsys.readouterr().out
    assert "S9" in out and "42" in out


def test_cli_refuses_record_with_offline(workspace: Path, monkeypatch, capsys) -> None:
    """`--record` без живого вызова бессмысленен: записывать нечего."""
    monkeypatch.chdir(workspace)

    code = main(["--scenario", "S9", "--offline", "--record"])

    assert code == 2
    assert "--record" in capsys.readouterr().err


def test_cli_missing_scenario_exits_2(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)

    code = main(["--scenario", "S1", "--offline"])

    assert code == 2
    assert "S1" in capsys.readouterr().err


def test_cli_invalid_run_exits_3(workspace: Path, monkeypatch, capsys) -> None:
    fixtures = workspace / "data" / "fixtures" / "llm" / "extract-v1" / "S9"
    for item in fixtures.glob("*.json"):
        item.unlink()
    monkeypatch.chdir(workspace)

    code = main(["--scenario", "S9", "--offline"])

    assert code == 3
    assert "карантин" in capsys.readouterr().err


def test_cli_offline_refuses_answers_recorded_for_another_prompt(
    workspace: Path, monkeypatch, capsys
) -> None:
    """Офлайн-прогон не собирается из ответов, записанных под другую подсказку (F-35).

    Каталог `extract-v1` — единственное, что отличает ответы разных версий промпта:
    id чанков в сценариях общие. Без сверки версии такой прогон собрался бы и выглядел
    как честный, поэтому отказать должен именно вызов офлайн-клиента.
    """
    fixtures = workspace / "data" / "fixtures" / "llm" / "extract-v1" / "S9"
    tamper_catalog(fixtures, fixtures, "extract-v9")
    monkeypatch.chdir(workspace)

    code = main(["--scenario", "S9", "--offline"])

    assert code == 3
    assert "карантин" in capsys.readouterr().err


# --- потолок трат ----------------------------------------------------------

MODEL = "deepseek-flash"
LIVE_PROMPT = "extract-v1"
TEST_CHARS_PER_TOKEN = 2
"""Своя арифметика теста: 2 символа на токен. Тест сверяет поведение с этой оценкой,
а не с константой из `agent/pricing.py`, иначе проверка повторяла бы код."""


def live_settings(root: Path, **overrides: Any) -> Settings:
    """Настройки живого прогона: цена берётся из реестра по логическому имени модели."""
    values: dict[str, Any] = {
        "llm_backend": "cloud",
        "extractor_model": MODEL,
        "explainer_model": MODEL,
    }
    values.update(overrides)
    return settings_for(root, **values)


class PricedClient(SelectiveClient):
    """`SelectiveClient` с известными счётчиками токенов и лживым полем `usd`.

    Трата прогона считается по тарифу реестра из счётчиков токенов; `usd` в ответе —
    заведомо больше любого предела, чтобы подмена цены полем ответа стала видна.
    """

    def __init__(self, *, tokens_in: int, tokens_out: int, usd: float = 0.0) -> None:
        super().__init__()
        self.counter_in = tokens_in
        self.counter_out = tokens_out
        self.reported = usd

    def json(self, *, system: str, user: str, schema: dict, request_id: str) -> LlmResponse:
        self.calls += 1
        return LlmResponse(
            data={
                "document_id": request_id.split("#")[0],
                "chunk_id": request_id,
                "entities": [],
                "relations": [],
                "warnings": [],
            },
            model="stub",
            tokens_in=self.counter_in,
            tokens_out=self.counter_out,
            usd=self.reported,
            seconds=0.0,
        )


def call_estimate_usd(prompt_chars: int, *, max_output_tokens: int) -> float:
    """Оценка одного вызова своей арифметикой, независимо от `agent/pricing.py`.

    Формула, продублированная в тесте, — шпунт: поменяют порядок (возьмут цену из
    ответа модели или поделят на другой курс) — проверка покраснеет.
    """
    registry = load_registry()
    price = registry[MODEL]
    tokens_in = -(-prompt_chars // TEST_CHARS_PER_TOKEN)
    return (
        (tokens_in * price.rub_in + max_output_tokens * price.rub_out)
        / 1_000_000
        / registry.rub_per_usd
    )


def tokens_that_cost(usd: float) -> int:
    """Токены входа, которые по тарифу реестра стоят больше `usd`.

    Запас в тысячу токенов: стоимость округляется до микродоллара, и ровно посчитанное
    число токенов дало бы сумму, равную `usd`, а не большую неё.
    """
    registry = load_registry()
    price = registry[MODEL]
    tokens = round(usd * 1_000_000 * registry.rub_per_usd / price.rub_in) + 1_000
    assert registry.cost_usd(MODEL, tokens_in=tokens, tokens_out=0) > usd
    return tokens


def usd_for_input_tokens(tokens: int) -> float:
    """Стоимость токенов входа по тарифу реестра — своя арифметика теста."""
    registry = load_registry()
    return tokens * registry[MODEL].rub_in / 1_000_000 / registry.rub_per_usd


def first_prompt_chars(scenario: Path) -> int:
    """Длина промпта первого чанка: из неё тест считает оценку вызова."""
    chunk = ingest_scenario(scenario).chunks[0]
    system, user = build_prompt(chunk, prompt_version=LIVE_PROMPT)
    return len(system) + len(user)


def test_live_build_refuses_before_the_first_call_when_the_budget_is_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`LIVE_BUDGET_USD=0` — живой прогон не делает ни одного вызова и называет сумму."""
    monkeypatch.setenv("LIVE_BUDGET_USD", "0")
    client = SelectiveClient()

    with pytest.raises(BuildBudget) as error:
        build_scenario(S9, live_settings(tmp_path), client, run_date=RUN_DATE)

    assert client.calls == 0, f"прогон успел потратиться: {client.calls} вызовов"
    message = str(error.value)
    assert "$0.000000" in message, f"в отказе нет предела: {message}"
    assert "сети" in message, f"отказ не объясняет, что сеть не тронута: {message}"


def test_recorded_build_ignores_the_live_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Записанные ответы — не деньги: нулевой предел не ломает офлайн-сборку."""
    monkeypatch.setenv("LIVE_BUDGET_USD", "0")
    client = CountingClient(RecordedClient(FIXTURES))

    summary = build_scenario(S9, settings_for(tmp_path), client, run_date=RUN_DATE)

    assert summary.chunks > 0
    assert client.calls > 0, "офлайн-сборка вообще не обратилась к записанным ответам"


def test_default_limit_is_two_dollars_per_scenario_from_the_protocol(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Без переопределения предел — $2 на сценарий из `docs/12`, а не «сколько потратится».

    Вызов стоит $1.485 по тарифу реестра: второй проходит (1.49 <= 2), третий обязан
    быть остановлен, поэтому ожидаемое число вызовов — ровно два.
    """
    monkeypatch.delenv("LIVE_BUDGET_USD", raising=False)
    scenario = bulk_scenario(tmp_path, blocks=20)
    assert len(ingest_scenario(scenario).chunks) >= 3
    client = PricedClient(tokens_in=1_000_000, tokens_out=1_000_000)

    with pytest.raises(BuildBudget) as error:
        build_scenario(scenario, live_settings(tmp_path), client, run_date=RUN_DATE)

    assert client.calls == 2, f"предел $2 сработал на {client.calls}-м вызове"
    assert "$2.000000" in str(error.value), f"в отказе нет предела протокола: {error.value}"


def test_live_build_counts_the_registry_tariff_and_stops_at_the_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Потраченное — по тарифу реестра, а не по полю `usd` ответа; на пределе — стоп.

    Ответ врёт: `usd=999`. Если учёт возьмёт это поле, отказ придёт на первом вызове
    вместо третьего — тест видит это по числу вызовов.
    """
    max_output_tokens = 64
    scenario = bulk_scenario(tmp_path, blocks=20)
    prompt_chars = first_prompt_chars(scenario)
    estimate = call_estimate_usd(prompt_chars, max_output_tokens=max_output_tokens)
    monkeypatch.setenv("LIVE_BUDGET_USD", f"{2.5 * estimate:.10f}")
    client = PricedClient(
        tokens_in=-(-prompt_chars // TEST_CHARS_PER_TOKEN),
        tokens_out=max_output_tokens,
        usd=999.0,
    )

    with pytest.raises(BuildBudget) as error:
        build_scenario(
            scenario,
            live_settings(tmp_path, max_output_tokens=max_output_tokens),
            client,
            run_date=RUN_DATE,
        )

    assert client.calls == 2, f"учёт не совпадает с тарифом реестра: {client.calls} вызовов"
    assert "предел" in str(error.value), f"отказ не называет предел: {error.value}"


def test_live_build_refuses_a_model_the_price_registry_does_not_know(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Нет модели в реестре цен — нет и живой сборки: цена не может быть неизвестной."""
    monkeypatch.delenv("LIVE_BUDGET_USD", raising=False)
    client = SelectiveClient()

    with pytest.raises(BuildBudget) as error:
        build_scenario(
            S9, live_settings(tmp_path, extractor_model="gpt-4o"), client, run_date=RUN_DATE
        )

    assert client.calls == 0
    assert "gpt-4o" in str(error.value), f"отказ не называет модель: {error.value}"


def test_cli_live_refusal_exits_two_without_a_paid_request(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI живого прогона за пределом — код 2 и сумма в stderr, а не сетевой таймаут.

    `BASE_URL` смотрит на закрытый порт: если guard отключат, прогон уйдёт в сеть и
    покажет код 3 («прогон недействителен»), а не отказ по бюджету.
    """
    monkeypatch.chdir(workspace)
    monkeypatch.setenv("LLM_BACKEND", "cloud")
    monkeypatch.setenv("EXTRACTOR_MODEL", MODEL)
    monkeypatch.setenv("EXPLAINER_MODEL", MODEL)
    monkeypatch.setenv("API_KEY", "sk-test")
    monkeypatch.setenv("BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("LIVE_BUDGET_USD", "0")

    code = main(["--scenario", "S9", "--run-date", "2026-12-09"])

    err = capsys.readouterr().err
    assert code == 2, f"это не отказ по бюджету: код {code}, stderr {err!r}"
    assert "$0.000000" in err, f"в stderr нет предела: {err}"


@pytest.mark.parametrize("value", ["две тысячи", "-1", "nan", "inf", "-inf", "1e999"])
def test_bogus_live_budget_refuses_the_live_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """Перебитый предел — отказ с именем переменной, а не тихий ноль и не «без предела».

    `float()` понимает `nan`, `inf` и `1e999`; пропустить их означало бы молча потратить
    столько, сколько попросит модель. Ноль при этом легален: это «не тратить ни цента».
    """
    monkeypatch.setenv("LIVE_BUDGET_USD", value)
    client = SelectiveClient()

    with pytest.raises(BuildBudget) as error:
        build_scenario(S9, live_settings(tmp_path), client, run_date=RUN_DATE)

    assert client.calls == 0, f"предел не разобран, но прогон тратится: {client.calls} вызовов"
    assert "LIVE_BUDGET_USD" in str(error.value), f"отказ не называет переменную: {error.value}"


def test_blank_live_budget_falls_back_to_the_protocol_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Пустое `LIVE_BUDGET_USD` — «не задано», а не «ноль»: предел остаётся $2."""
    monkeypatch.setenv("LIVE_BUDGET_USD", "   ")
    scenario = bulk_scenario(tmp_path, blocks=20)
    client = PricedClient(tokens_in=1_000_000, tokens_out=1_000_000)

    with pytest.raises(BuildBudget) as error:
        build_scenario(scenario, live_settings(tmp_path), client, run_date=RUN_DATE)

    assert client.calls == 2, f"пустой предел обнулил лимит: {client.calls} вызовов"
    assert "$2.000000" in str(error.value), f"в отказе нет предела протокола: {error.value}"


def test_a_call_whose_answer_ceiling_exceeds_the_limit_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Оценка вызова обязана учитывать потолок ответа, а не только длину промпта.

    Модель ещё не ответила, а деньги уже могут быть дороже предела: потолок ответа —
    `max_output_tokens`. Здесь он 200 000 токенов, счётчики ответа обнулены, поэтому
    фактическая трата прогона — ноль. Предел вчетверо больше оценки одного входа: если
    потолок ответа в оценку не входит, прогон спокойно проходит все шесть чанков.
    """
    prompt_chars = first_prompt_chars(S9)
    input_only = call_estimate_usd(prompt_chars, max_output_tokens=0)
    monkeypatch.setenv("LIVE_BUDGET_USD", f"{4 * input_only:.10f}")
    client = PricedClient(tokens_in=0, tokens_out=0)

    with pytest.raises(BuildBudget) as error:
        build_scenario(
            S9, live_settings(tmp_path, max_output_tokens=200_000), client, run_date=RUN_DATE
        )

    message = str(error.value)
    assert client.calls == 0, f"потолок ответа не учтён: прогон сделал {client.calls} вызовов"
    assert "оценён в $" in message, f"отказ не называет оценку: {message}"
    assert f"${4 * input_only:.6f}" in message, f"в отказе нет предела: {message}"


def test_the_estimate_of_the_prompt_is_conservative(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Оценка входа не оптимистичнее фактической длины промпта: 2 символа на токен.

    Предел — 80 % от оценки, которую тест считает сам. Потолок ответа сброшен до одного
    токена, счётчики ответа обнулены, поэтому прогон тратит ровно ноль: остановить его
    может только верхняя оценка входа. Захочется считать «4 символа на токен» — прогон
    уйдёт в сеть, потому что оценка станет вдвое меньше того, что возьмёт провайдер.
    """
    estimate = call_estimate_usd(first_prompt_chars(S9), max_output_tokens=1)
    monkeypatch.setenv("LIVE_BUDGET_USD", f"{0.8 * estimate:.10f}")
    client = PricedClient(tokens_in=0, tokens_out=0)

    with pytest.raises(BuildBudget) as error:
        build_scenario(S9, live_settings(tmp_path, max_output_tokens=1), client, run_date=RUN_DATE)

    assert client.calls == 0, f"оценка оптимистичнее фактической длины: {client.calls} вызовов"
    assert "S9" in str(error.value), f"отказ не называет остановленный прогон: {error.value}"


def test_a_live_answer_from_the_cache_is_not_paid_for_twice(tmp_path: Path) -> None:
    """Повтор из кэша — не трата и не отказ: обёртка предела стоит под кэшем.

    Первый прогон платит за шесть чанков по доллару, и предел выставлен впритык — ровно
    на эти шесть вызовов с половиной оценки одного вызова. Второй прогон обязан
    обслужиться кэшем: модель не зовётся, денег не тратится, лимит уже выбран. Обёртка
    над кэшем проверяла бы предел и на попаданиях — и отказала бы на первом же чанке
    повтора, хотя сети там нет.
    """
    per_call = usd_for_input_tokens(tokens_that_cost(1.0))
    estimate = call_estimate_usd(first_prompt_chars(S9), max_output_tokens=8192)
    settings = live_settings(tmp_path)
    client = PricedClient(tokens_in=tokens_that_cost(1.0), tokens_out=0)
    budget = SpendLedger(
        limit_usd=6 * per_call + estimate / 2, label="прогон S9 (тест: шесть вызовов)"
    )

    first = build_scenario(S9, settings, client, run_date=RUN_DATE, budget=budget)
    spent = budget.spent_usd
    calls = client.calls

    second = build_scenario(S9, settings, client, run_date=RUN_DATE, budget=budget)

    assert calls == 6, f"первый прогон звал модель {calls} раз"
    assert spent == pytest.approx(6 * per_call, abs=1e-4), f"зачёт не по тарифу: ${spent}"
    assert client.calls == calls, "кэш не обслужил повтор"
    assert budget.spent_usd == spent, "повтор из кэша снова списал бюджет"
    assert second.canonical_hash == first.canonical_hash
