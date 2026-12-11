"""Стоимость вызова LLM по реестру цен `eval/configs/models.yaml`.

Реестр — единственный источник цен: `litellm.completion_cost` не знает наших
провайдеров и возвращает ноль, поэтому стоимость считается здесь по файлу.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_REGISTRY = Path("eval/configs/models.yaml")


def _finite(value: object) -> bool:
    """Число, которое можно потратить: не строка, не `bool`, не `nan` и не `inf`."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class PricingError(Exception):
    """Реестр цен не прочитан, модель не найдена или счётчики токенов некорректны."""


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


__all__ = ["DEFAULT_REGISTRY", "Price", "PricingError", "Registry", "load_registry"]
