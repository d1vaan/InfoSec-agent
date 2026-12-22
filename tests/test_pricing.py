"""Реестр цен: три модели, курс, арифметика стоимости и согласие с докой."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

from agent.pricing import DEFAULT_REGISTRY, PricingError, load_registry

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "models.md"
PROTOCOL = ROOT / "docs" / "12-protocol.md"
EXPECTED = {"deepseek-flash", "qwen-plus", "mimo-pro"}

BAD_NUMBER = [".nan", ".inf", "-.inf", "0.0", "-1.5"]
H2_ROW = re.compile(
    r"\|\s*`usd_per_scenario`\s*\|[^|\n]*\|\s*≤\s*\$(?P<usd>[0-9]+(?:[.,][0-9]+)?)\s*\|"
)
RUN_ROW = re.compile(
    r"\|\s*(?P<title>[^|]+?)\s*\|\s*(?P<rub>[0-9\s,.]+)\s*₽\s*≈\s*\$\s*(?P<usd>[0-9,.]+)\s*\|"
)
SERIES = re.compile(r"Вся серия[^*]*\*\*\$\s*(?P<usd>[0-9,.]+)\*\*")
BASE_REGISTRY = """
fx: {{rub_per_usd: {fx}, as_of: "2026-12-09"}}
models:
  - name: a
    title: A
    api_id: a-1
    api_key_env: A_API_KEY
    rub_per_mtok: {{input: {input}, cached_input: {cached_input}, output: {output}}}
"""


def registry():
    return load_registry(ROOT / DEFAULT_REGISTRY)


def written(tmp_path: Path, **overrides: str) -> Path:
    """Реестр на диске с заменённым значением: курс или тариф поля из `rub_per_mtok`."""
    fields = {"fx": "80.0", "input": "1.0", "cached_input": "1.0", "output": "2.0"}
    fields.update(overrides)
    path = tmp_path / "models.yaml"
    path.write_text(BASE_REGISTRY.format(**fields), encoding="utf-8")
    return path


def number(text: str) -> float:
    """Число по-русски: запятая как разделитель, пробелы и `&nbsp;` как разделители разрядов."""
    return float(text.replace("\u00a0", "").replace(" ", "").replace(",", "."))


def doc_section(heading: str) -> str:
    """Текст доки от заголовка до следующего заголовка того же уровня."""
    text = DOCS.read_text(encoding="utf-8")
    assert heading in text, f"в docs/models.md нет раздела {heading!r}"
    rest = text.split(heading, 1)[1]
    return rest.split("\n## ", 1)[0]


def documented_estimate() -> tuple[int, int, int, int]:
    """Оценка токенов на прогон из доки: (вх min, вх max, исх min, исх max)."""
    match = re.search(
        r"≈\s*(\d+)\s*[–—-]\s*(\d+)\s*тыс\.\s*входящих\s*и\s*(\d+)\s*[–—-]\s*(\d+)\s*тыс\."
        r"\s*исходящих",
        doc_section("## Сколько стоит серия"),
    )
    assert match is not None, "в docs/models.md нет диапазона оценки токенов на прогон"
    low_in, high_in, low_out, high_out = (int(item) for item in match.groups())
    return low_in * 1000, high_in * 1000, low_out * 1000, high_out * 1000


def documented_tariffs() -> dict[str, tuple[tuple[float, ...], tuple[float, ...]]]:
    """Тарифы из таблицы «Состав»: имя реестра → (₽ за 1M, $ за 1M) по трём полям."""
    rows: dict[str, tuple[tuple[float, ...], tuple[float, ...]]] = {}
    for line in doc_section("## Состав").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 6 or not cells[0].startswith("`"):
            continue
        rub = tuple(number(item) for item in cells[4].split("·"))
        usd = tuple(number(item) for item in cells[5].split("·"))
        assert len(rub) == len(usd) == 3, f"в таблице не три тарифа: {line}"
        rows[cells[0].strip("`")] = (rub, usd)
    return rows


def documented_run_cost(title: str) -> tuple[float, float]:
    """Оценка одного прогона сценария из доки: (₽, $)."""
    for line in doc_section("## Сколько стоит серия").splitlines():
        match = RUN_ROW.match(line.strip())
        if match and match.group("title") == title:
            return number(match.group("rub")), number(match.group("usd"))
    raise AssertionError(f"в docs/models.md нет строки оценки прогона для {title!r}")


def documented_series_total() -> float:
    """Итог «вся серия по трём моделям» в долларах."""
    match = SERIES.search(doc_section("## Сколько стоит серия"))
    assert match is not None, "в docs/models.md нет итога «Вся серия» в долларах"
    return number(match.group("usd"))


def h2_budget_usd() -> float:
    """Порог стоимости сценария из таблицы порогов `docs/12-protocol.md`."""
    text = PROTOCOL.read_text(encoding="utf-8")
    match = H2_ROW.search(text)
    assert match is not None, (
        "в docs/12-protocol.md нет строки `usd_per_scenario` в таблице порогов"
    )
    return number(match.group("usd"))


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


def test_cost_matches_hand_computed_deepseek_flash() -> None:
    """1M входящих + 1M исходящих: 24.89 + 99.55 = 124.44 ₽; кэш в 50 раз дешевле входа."""
    reg = registry()

    assert reg.cost_rub(
        "deepseek-flash", tokens_in=1_000_000, tokens_out=1_000_000
    ) == pytest.approx(124.44, abs=0.001)
    assert reg.cost_usd("deepseek-flash", tokens_in=1_000_000, tokens_out=1_000_000) == (
        pytest.approx(124.44 / 83.7995, abs=1e-4)
    )
    half_cached = reg.cost_rub(
        "deepseek-flash", tokens_in=1_000_000, tokens_out=1_000_000, tokens_cached=500_000
    )
    assert half_cached == pytest.approx(0.25 + 12.445 + 99.55, abs=0.001)


def test_cached_tokens_are_charged_at_the_cache_rate() -> None:
    """MiMo: 0.5M из кэша по 0.30, 0.5M свежих по 36.09, 1M на выход по 72.18."""
    reg = registry()

    rub = reg.cost_rub("mimo-pro", tokens_in=1_000_000, tokens_out=1_000_000, tokens_cached=500_000)
    assert rub == pytest.approx(18.045 + 0.15 + 72.18, abs=0.001)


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


@pytest.mark.parametrize("field", ["input", "cached_input", "output"])
@pytest.mark.parametrize("value", BAD_NUMBER)
def test_registry_rejects_a_price_that_is_not_a_positive_number(
    tmp_path: Path, field: str, value: str
) -> None:
    """`.nan`, `.inf`, ноль и минус в тарифе запрещены.

    YAML читает `.nan` и `.inf` как числа, поэтому прежняя проверка «положительная
    цена» их пропускала: стоимость прогона становилась `nan` и молча уходила в отчёт.
    """
    with pytest.raises(PricingError, match="положительным конечным числом"):
        load_registry(written(tmp_path, **{field: value}))


@pytest.mark.parametrize("value", BAD_NUMBER)
def test_registry_rejects_an_fx_rate_that_is_not_a_positive_number(
    tmp_path: Path, value: str
) -> None:
    """Курс — часть условий воспроизводимости: по `nan` нельзя пересчитать доллары."""
    with pytest.raises(PricingError, match="курс должен быть положительным конечным числом"):
        load_registry(written(tmp_path, fx=value))


@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
@pytest.mark.parametrize("field", ["tokens_in", "tokens_out", "tokens_cached"])
def test_cost_rejects_token_counters_that_are_not_finite(field: str, value: float) -> None:
    """Счётчик токенов мог прийти из ответа модели: `nan` надо отклонить, а не умножить.

    Иначе в метрике `usd` оказывается `nan`, среднее по прогонам тоже `nan`, и
    сравнение моделей перестаёт существовать.
    """
    reg = registry()
    args: dict[str, float] = {"tokens_in": 100, "tokens_out": 50}
    args[field] = value

    with pytest.raises(PricingError, match="не конечное число"):
        reg.cost_rub("deepseek-flash", **args)


def test_docs_tariffs_are_the_registry_numbers() -> None:
    """Тарифы в таблице `docs/models.md` — это числа реестра, а не пересказ.

    Проверяются значения, а не порядки: рубли с точностью до копейки таблицы и
    доллары как рубли по курсу реестра.
    """
    reg = registry()
    table = documented_tariffs()

    assert set(table) == set(reg.models)
    for name, price in reg.models.items():
        rub, usd = table[name]
        assert rub == pytest.approx((price.rub_in, price.rub_cached, price.rub_out), abs=5e-3), (
            f"{name}: цена в docs/models.md расходится с eval/configs/models.yaml"
        )
        assert usd == pytest.approx(
            tuple(
                value / reg.rub_per_usd for value in (price.rub_in, price.rub_cached, price.rub_out)
            ),
            abs=5e-4,
        ), f"{name}: доллары в доке не сходятся с рублями по курсу реестра"


def test_docs_estimate_of_a_run_follows_the_registry() -> None:
    """«Один прогон сценария = N ₽» в доке обязано вытекать из тарифов и диапазона токенов."""
    reg = registry()
    low_in, high_in, low_out, high_out = documented_estimate()
    series_usd = 0.0

    for name, price in reg.models.items():
        rub, usd = documented_run_cost(price.title)
        cheap = reg.cost_rub(name, tokens_in=low_in, tokens_out=low_out)
        dear = reg.cost_rub(name, tokens_in=high_in, tokens_out=high_out)
        assert cheap <= rub <= dear, (
            f"{name}: дока обещает {rub} ₽ за прогон, а реестр по диапазону "
            f"{low_in}–{high_in} входящих и {low_out}–{high_out} исходящих даёт "
            f"{cheap:.2f}–{dear:.2f} ₽"
        )
        assert usd == pytest.approx(rub / reg.rub_per_usd, abs=1e-3), (
            f"{name}: доллары за прогон не сходятся с рублями по курсу реестра"
        )
        series_usd += 9 * dear / reg.rub_per_usd

    assert series_usd == pytest.approx(documented_series_total(), rel=0.5), (
        "итог «вся серия» в docs/models.md не сходится с 9 прогонами по трём моделям"
    )


def test_cost_cannot_be_the_model_criterion_and_the_doc_says_it() -> None:
    """Запас до порога H2 таков, что стоимость не различает модели — вывод зафиксирован.

    Тест держит не только арифметику, но и вывод: если цены вырастут так, что запас
    станет меньше пяти раз, критерий снова начнёт различать модели, и выводы в
    `docs/models.md` и `docs/12-protocol.md` придётся переписывать.
    """
    reg = registry()
    _, high_in, _, high_out = documented_estimate()
    budget = h2_budget_usd()
    dearest = max(reg.cost_usd(name, tokens_in=high_in, tokens_out=high_out) for name in reg.models)

    assert dearest <= budget, f"самый дорогой прогон (${dearest:.3f}) дороже бюджета H2 (${budget})"
    assert budget / dearest >= 5, (
        f"запас до порога H2 только {budget / dearest:.1f}x — критерий стоимости снова "
        "различает модели, вывод в docs/models.md и docs/12-protocol.md надо пересматривать"
    )
    assert "не различает" in doc_section("## Сколько стоит серия"), (
        "docs/models.md обязана предупреждать, что по цене модель не выбрать"
    )
