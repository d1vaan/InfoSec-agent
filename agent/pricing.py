"""Стоимость вызова LLM по реестру цен `eval/configs/models.yaml`.

Реестр — единственный источник цен: `litellm.completion_cost` не знает наших
провайдеров и возвращает ноль, поэтому стоимость считается здесь по файлу. Здесь же
потолок трат из `docs/12`: прогон останавливается на оценке следующего вызова, до
обращения к сети.
"""

from __future__ import annotations

import math
import os
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:
    from agent.llm.client import LLMClient, LlmResponse

ROOT = Path(__file__).resolve().parents[1]
# Реестр цен лежит с кодом, а не в рабочем каталоге: живой прогон обязан найти цену
# при любом `cwd` — тот же путь подставляет харнест в `Config.registry`.
DEFAULT_REGISTRY = ROOT / "eval" / "configs" / "models.yaml"


def _finite(value: object) -> bool:
    """Число, которое можно потратить: не строка, не `bool`, не `nan` и не `inf`."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class PricingError(Exception):
    """Реестр цен не прочитан, модель не найдена или счётчики токенов некорректны."""


class BudgetError(PricingError):
    """Прогон дороже предела: остановлен до обращения к сети."""


@dataclass(frozen=True)
class Price:
    """Модель эксперимента: идентификатор API, переменная ключа и три тарифа."""

    name: str
    title: str
    api_id: str
    api_key_env: str
    rub_in: float
    rub_cached: float
    rub_out: float


@dataclass(frozen=True)
class Registry:
    """Курс рубля к доллару и цены моделей эксперимента."""

    rub_per_usd: float
    as_of: str
    models: dict[str, Price]

    def __getitem__(self, name: str) -> Price:
        if name not in self.models:
            known = ", ".join(sorted(self.models))
            raise PricingError(f"модель {name!r} отсутствует в реестре цен; есть: {known}")
        return self.models[name]

    def cost_rub(
        self,
        name: str,
        *,
        tokens_in: int,
        tokens_out: int,
        tokens_cached: int = 0,
    ) -> float:
        """Стоимость вызова в рублях; `tokens_cached` — часть `tokens_in` из кэша."""
        price = self[name]
        for label, value in (
            ("tokens_in", tokens_in),
            ("tokens_out", tokens_out),
            ("tokens_cached", tokens_cached),
        ):
            if not _finite(value):
                raise PricingError(f"{label} не конечное число: {value!r}")
            if value < 0:
                raise PricingError(f"{label} отрицательный: {value}")
        if tokens_cached > tokens_in:
            raise PricingError(f"tokens_cached={tokens_cached} больше tokens_in={tokens_in}")

        fresh = tokens_in - tokens_cached
        rub = (
            fresh / 1_000_000 * price.rub_in
            + tokens_cached / 1_000_000 * price.rub_cached
            + tokens_out / 1_000_000 * price.rub_out
        )
        return round(rub, 6)

    def cost_usd(self, name: str, **tokens: int) -> float:
        """То же в долларах по курсу из реестра — в этой валюте написан протокол."""
        return round(self.cost_rub(name, **tokens) / self.rub_per_usd, 6)


def _prices(payload: dict, model: dict) -> Price:
    name = model.get("name")
    if not name:
        raise PricingError("у модели нет поля name")
    table = model.get("rub_per_mtok") or {}
    try:
        rub_in = float(table["input"])
        rub_cached = float(table["cached_input"])
        rub_out = float(table["output"])
    except (KeyError, TypeError, ValueError) as error:
        raise PricingError(f"{name}: неполный прайс rub_per_mtok ({error})") from error
    for label, value in (("input", rub_in), ("cached_input", rub_cached), ("output", rub_out)):
        if not _finite(value) or value <= 0:
            raise PricingError(
                f"{name}: цена {label} должна быть положительным конечным числом, "
                f"получено {value!r}"
            )
    if rub_cached > rub_in:
        raise PricingError(f"{name}: кэш дороже входа")
    api_id = str(model.get("api_id") or "").strip()
    if not api_id:
        raise PricingError(f"{name}: не задан api_id — прогон по догадке запрещён")
    api_key_env = str(model.get("api_key_env") or "").strip()
    if not api_key_env:
        raise PricingError(f"{name}: не задана переменная ключа api_key_env")
    return Price(
        name=name,
        title=model.get("title", name),
        api_id=api_id,
        api_key_env=api_key_env,
        rub_in=rub_in,
        rub_cached=rub_cached,
        rub_out=rub_out,
    )


def load_registry(path: Path = DEFAULT_REGISTRY) -> Registry:
    """Прочитать реестр цен; любое расхождение — `PricingError`."""
    if not Path(path).is_file():
        raise PricingError(f"нет реестра цен: {path}")
    payload = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}

    fx = payload.get("fx") or {}
    try:
        rub_per_usd = float(fx["rub_per_usd"])
    except (KeyError, TypeError, ValueError) as error:
        raise PricingError(f"курс рубля к доллару не задан ({error})") from error
    if not math.isfinite(rub_per_usd) or rub_per_usd <= 0:
        raise PricingError(f"курс должен быть положительным конечным числом: {rub_per_usd!r}")

    models: dict[str, Price] = {}
    for model in payload.get("models") or []:
        price = _prices(payload, model)
        if price.name in models:
            raise PricingError(f"модель {price.name!r} объявлена дважды")
        models[price.name] = price
    if not models:
        raise PricingError(f"в реестре нет ни одной модели: {path}")

    return Registry(rub_per_usd=rub_per_usd, as_of=str(fx.get("as_of", "")), models=models)


# --- потолок трат ------------------------------------------------------------

USD_PER_SCENARIO_LIMIT = 2.0
"""Предел стоимости сценария: `docs/12` § 4 (`usd_per_scenario`), он же порог H2."""

EXPERIMENT_BUDGET_USD = 50.0
"""Общий бюджет эксперимента из `docs/12` § 4: при превышении прогоны останавливаются."""

LIVE_BUDGET_ENV = "LIVE_BUDGET_USD"
"""Переменная, которой предел задают вручную (ноль — «не тратить ни цента»)."""

CHARS_PER_TOKEN = 2
"""Эвристика длины промпта до вызова: 2 символа на токен.

Русский текст в современных токенизаторах — примерно 2.5 символа на токен, JSON ещё
плотнее. Берём 2: ошибка в сторону запаса, то есть оценка может отказать раньше, чем
нужно, но не пропустит расход выше предела.
"""


def live_budget_usd(
    environ: Mapping[str, str] | None = None, *, default: float = USD_PER_SCENARIO_LIMIT
) -> float:
    """Предел трат прогона: лимит `docs/12`, переопределённый `LIVE_BUDGET_USD`."""
    source = os.environ if environ is None else environ
    raw = source.get(LIVE_BUDGET_ENV)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = float(str(raw).strip())
    except ValueError as error:
        raise PricingError(f"{LIVE_BUDGET_ENV} должен быть числом, получено {raw!r}") from error
    if not math.isfinite(value) or value < 0:
        raise PricingError(
            f"{LIVE_BUDGET_ENV} должен быть неотрицательным конечным числом, получено {raw!r}"
        )
    return value


def tokens_from_chars(chars: int) -> int:
    """Оценка числа токенов по длине текста — консервативная, в сторону запаса."""
    if not _finite(chars):
        raise PricingError(f"длина промпта не конечное число: {chars!r}")
    if chars < 0:
        raise PricingError(f"длина промпта отрицательная: {chars}")
    return -(-chars // CHARS_PER_TOKEN)


@dataclass
class SpendLedger:
    """Сколько уже потрачено и до скольки можно: счётчик с пределом и родителем.

    Родитель — бюджет более крупного контура: прогон сценария платит и в бюджет
    эксперимента, поэтому оба предела из `docs/12` не надо складывать руками.
    """

    limit_usd: float
    label: str = "прогон"
    spent_usd: float = 0.0
    calls: int = 0
    parent: SpendLedger | None = None

    def chain(self) -> Iterator[SpendLedger]:
        """Этот счётчик и все родительские — от прогона к эксперименту."""
        node: SpendLedger | None = self
        while node is not None:
            yield node
            node = node.parent

    def check(self, next_usd: float, *, scope: str) -> None:
        """Остановить прогон до обращения к сети, если следующий вызов выводит за предел."""
        if not _finite(next_usd):
            raise PricingError(f"оценка вызова не конечное число: {next_usd!r}")
        if next_usd < 0:
            raise PricingError(f"оценка вызова отрицательная: {next_usd}")
        for node in self.chain():
            total = node.spent_usd + next_usd
            if total > node.limit_usd:
                raise BudgetError(
                    f"{scope}: остановлено до обращения к сети — следующий вызов оценён в "
                    f"${next_usd:.6f}, потрачено ${node.spent_usd:.6f}, с ним будет "
                    f"${total:.6f}, а предел «{node.label}» ${node.limit_usd:.6f}"
                )

    def charge(self, usd: float) -> None:
        """Записать потраченное в себя и во все родительские счётчики."""
        if not _finite(usd):
            raise PricingError(f"стоимость вызова не конечное число: {usd!r}")
        if usd < 0:
            raise PricingError(f"стоимость вызова отрицательная: {usd}")
        node: SpendLedger | None = self
        while node is not None:
            node.spent_usd = round(node.spent_usd + usd, 6)
            node.calls += 1
            node = node.parent


@dataclass
class BudgetedClient:
    """Обёртка клиента LLM: не пропускает вызов, если он выводит прогон за предел.

    Оценка верхняя: длина входа — по фактическому промпту (он уже в руках), длина
    выхода — по потолку `max_output_tokens`. Фактическая стоимость берётся из тарифа
    реестра по счётчикам токенов ответа: поле `usd` в ответе — не источник правды.
    """

    inner: LLMClient
    registry: Registry
    model: str
    ledger: SpendLedger
    max_output_tokens: int

    def json(
        self, *, system: str, user: str, schema: dict[str, Any], request_id: str
    ) -> LlmResponse:
        """Проверить предел, позвать модель и записать её стоимость в счётчик."""
        self.ledger.check(
            self.registry.cost_usd(
                self.model,
                tokens_in=tokens_from_chars(len(system) + len(user)),
                tokens_out=self.max_output_tokens,
            ),
            scope=request_id,
        )
        response = self.inner.json(system=system, user=user, schema=schema, request_id=request_id)
        self.ledger.charge(
            self.registry.cost_usd(
                self.model,
                tokens_in=int(response.tokens_in),
                tokens_out=int(response.tokens_out),
            )
        )
        return response

    def __getattr__(self, name: str) -> Any:
        """Обёртка прозрачна для остальных атрибутов клиента (кэш и запись их читают)."""
        return getattr(self.inner, name)


__all__ = [
    "CHARS_PER_TOKEN",
    "DEFAULT_REGISTRY",
    "EXPERIMENT_BUDGET_USD",
    "LIVE_BUDGET_ENV",
    "Price",
    "PricingError",
    "Registry",
    "USD_PER_SCENARIO_LIMIT",
    "BudgetedClient",
    "BudgetError",
    "SpendLedger",
    "live_budget_usd",
    "load_registry",
    "tokens_from_chars",
]
