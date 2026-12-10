"""Реестр цен: три модели, курс, арифметика стоимости и согласие с докой."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from agent.pricing import DEFAULT_REGISTRY, PricingError, load_registry

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "models.md"
EXPECTED = {"deepseek-flash", "qwen-plus", "mimo-pro"}


def registry():
    return load_registry(ROOT / DEFAULT_REGISTRY)


def test_registry_has_exactly_the_three_chosen_models() -> None:
    assert set(registry().models) == EXPECTED


def test_prices_are_positive_and_cache_is_not_dearer_than_input() -> None:
    for price in registry().models.values():
        assert price.rub_in > 0 and price.rub_out > 0
        assert 0 < price.rub_cached <= price.rub_in


def test_fx_rate_is_pinned_with_a_date() -> None:
    reg = registry()

    assert reg.rub_per_usd == pytest.approx(83.7995)
    assert reg.as_of == "2026-12-09", "курс без даты невоспроизводим"


def test_cost_matches_hand_computed_qwen_plus() -> None:
    """1M входящих + 1M исходящих: 49.68 + 149.00 = 198.68 ₽."""
    reg = registry()

    assert reg.cost_rub("qwen-plus", tokens_in=1_000_000, tokens_out=1_000_000) == pytest.approx(
        198.68, abs=0.001
    )
    assert reg.cost_usd("qwen-plus", tokens_in=1_000_000, tokens_out=1_000_000) == pytest.approx(
        198.68 / 83.7995, abs=1e-4
    )


def test_cached_tokens_are_charged_at_the_cache_rate() -> None:
    """MiMo: 0.5M из кэша по 0.30, 0.5M свежих по 36.09, 1M на выход по 72.18."""
    reg = registry()

    rub = reg.cost_rub("mimo-pro", tokens_in=1_000_000, tokens_out=1_000_000, tokens_cached=500_000)
    assert rub == pytest.approx(18.045 + 0.15 + 72.18, abs=0.001)


def test_cost_of_a_scenario_is_far_below_the_protocol_threshold() -> None:
    """Порог H2 — $2 за сценарий; на нашем корпусе каждая модель дешевле на порядок."""
    reg = registry()
    for name in EXPECTED:
        usd = reg.cost_usd(name, tokens_in=24_000, tokens_out=34_000)
        assert usd < 0.5, f"{name}: {usd} — оценка изменилась, пересмотреть выводы H2"


@pytest.mark.parametrize(
    ("tokens_in", "tokens_out", "tokens_cached"),
    [(-1, 10, 0), (10, -1, 0), (10, 10, -1), (10, 0, 11)],
)
def test_bad_token_counts_are_rejected(tokens_in: int, tokens_out: int, tokens_cached: int) -> None:
    with pytest.raises(PricingError):
        registry().cost_rub(
            "qwen-plus", tokens_in=tokens_in, tokens_out=tokens_out, tokens_cached=tokens_cached
        )


def test_unknown_model_names_the_known_ones() -> None:
    with pytest.raises(PricingError, match="mimo-pro"):
        registry().cost_rub("gpt-9", tokens_in=1, tokens_out=1)


def test_missing_registry_is_an_error_not_an_empty_table(tmp_path: Path) -> None:
    with pytest.raises(PricingError, match="нет реестра цен"):
        load_registry(tmp_path / "models.yaml")


def test_duplicate_model_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "models.yaml"
    body = """
fx: {rub_per_usd: 80.0, as_of: "2026-12-09"}
models:
  - name: a
    title: A
    api_id: a-1
    api_key_env: A_API_KEY
    rub_per_mtok: {input: 1.0, cached_input: 1.0, output: 2.0}
  - name: a
    title: A2
    api_id: a-2
    api_key_env: A_API_KEY
    rub_per_mtok: {input: 1.0, cached_input: 1.0, output: 2.0}
"""
    path.write_text(body, encoding="utf-8")

    with pytest.raises(PricingError, match="дважды"):
        load_registry(path)


def test_cache_dearer_than_input_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "models.yaml"
    body = """
fx: {rub_per_usd: 80.0, as_of: "2026-12-09"}
models:
  - name: a
    title: A
    api_id: a-1
    api_key_env: A_API_KEY
    rub_per_mtok: {input: 1.0, cached_input: 5.0, output: 2.0}
"""
    path.write_text(body, encoding="utf-8")

    with pytest.raises(PricingError, match="кэш дороже входа"):
        load_registry(path)


def test_docs_describe_every_model_of_the_registry() -> None:
    text = DOCS.read_text(encoding="utf-8")

    for price in registry().models.values():
        assert price.title in text, f"в docs/models.md нет модели {price.title}"
        assert not math.isnan(price.rub_in)


def test_every_model_names_its_api_id_and_key_variable() -> None:
    """Имя модели в отчёте и id в API — разные вещи; подстановка по догадке запрещена."""
    for price in registry().models.values():
        assert price.api_id, f"{price.name}: пустой api_id"
        assert " " not in price.api_id, f"{price.name}: api_id с пробелом"
        assert price.api_key_env.endswith("_API_KEY"), price.api_key_env
        assert price.api_key_env.isupper(), price.api_key_env


def test_missing_api_id_is_rejected_before_any_run(tmp_path: Path) -> None:
    path = tmp_path / "models.yaml"
    path.write_text(
        """
fx: {rub_per_usd: 80.0, as_of: "2026-12-09"}
models:
  - name: a
    title: A
    api_id: null
    api_key_env: A_API_KEY
    rub_per_mtok: {input: 1.0, cached_input: 1.0, output: 2.0}
""",
        encoding="utf-8",
    )

    with pytest.raises(PricingError, match="api_id"):
        load_registry(path)
