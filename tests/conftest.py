from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def root() -> Path:
    return ROOT


def pytest_addoption(parser: pytest.Parser) -> None:
    """Флаг `--live`: живой слой с маркером `llm` без него только пропускается."""
    parser.addoption(
        "--live",
        action="store_true",
        default=False,
        help="разрешить живые вызовы модели (тесты с маркером llm, цель make eval-live)",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Без `--live` живые тесты не выполняются: один `-m llm` денег не тратит.

    Маркерный фильтр в `addopts` отсекает живой слой от `make test`, но `-m llm` можно
    набрать и руками. Второй замок поднимает это в причину пропуска.
    """
    if config.getoption("--live"):
        return
    skip_live = pytest.mark.skip(
        reason="живой вызов модели только с флагом --live (make eval-live)"
    )
    for item in items:
        if "llm" in item.keywords:
            item.add_marker(skip_live)
