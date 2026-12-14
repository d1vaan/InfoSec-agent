"""Защитник маркера `llm` (F-49): живой слой не попадает в обычный прогон сборки.

До правки `addopts` было `"-q"`, а маркер `llm` объявлен и нигде не использован
(D-10/D-11): первый же живой тест начал бы дёргать модель и тратить деньги при каждой
проверке `make test`. Отсечение держится не договорённостью, а проверками ниже.

Проверки поведенческие: поднимают pytest подпроцессом с фактическим конфигом
репозитория, а не читают строчку из `pyproject.toml`. Кривое выражение маркеров
(`not lmm`) или цель `make eval-live` без `--live` краснеют здесь, а не в живом прогоне.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
MAKEFILE = ROOT / "Makefile"
LIVE_FILE = "tests/test_llm_live.py"


def _pytest(*args: str) -> subprocess.CompletedProcess[str]:
    """Запуск pytest подпроцессом с фактическим конфигом репозитория.

    Конфигурацию не подменяем: смысл проверки в том, что работает `make test`, а не
    что работает pytest с удачно подобранными флагами.
    """
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}
    env.pop("PYTEST_ADDOPTS", None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _file_counts(stdout: str) -> dict[str, int]:
    """Что собрал сбор: `--collect-only -q` печатает `путь: число`, а не списком узлов.

    `-q` приходит из `addopts`, поэтому разбор строим под этот формат; пустой словарь
    означает «ни одного теста не собрано».
    """
    counts: dict[str, int] = {}
    for line in stdout.splitlines():
        path, _, tail = line.rpartition(": ")
        if path.endswith(".py") and tail.isdigit():
            counts[path.replace("\\", "/")] = int(tail)
    return counts


def _is_live_marker(node: ast.expr) -> bool:
    """Декоратор `@pytest.mark.llm` — с круглыми скобками и без."""
    if isinstance(node, ast.Call):
        node = node.func
    if not (isinstance(node, ast.Attribute) and node.attr == "llm"):
        return False
    mark = node.value
    return (
        isinstance(mark, ast.Attribute)
        and mark.attr == "mark"
        and isinstance(mark.value, ast.Name)
        and mark.value.id == "pytest"
    )


def _marked_live_tests() -> list[str]:
    """Узлы помеченных тестов: AST-скан по `tests/test_*.py`.

    Скан нужен, чтобы сравнить с тем, что реально собирает `-m llm`: сверка с числом
    из головы прошла бы и при «один помечен, собирается ноль».
    """
    found: list[str] = []
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and any(
                _is_live_marker(decorator) for decorator in node.decorator_list
            ):
                found.append(f"tests/{path.name}::{node.name}")
    return sorted(found)


def _marked_live_counts() -> dict[str, int]:
    """То же пофайлово: ровно то, что обязан собрать `-m llm`."""
    counts: dict[str, int] = {}
    for node_id in _marked_live_tests():
        path = node_id.split("::", 1)[0]
        counts[path] = counts.get(path, 0) + 1
    return counts


def _make_recipe(target: str) -> list[str]:
    """Команды цели `Makefile` (строки, начинающиеся с табуляции)."""
    lines = MAKEFILE.read_text(encoding="utf-8").splitlines()
    recipe: list[str] = []
    inside = False
    for line in lines:
        if inside and line.startswith("\t"):
            recipe.append(line.strip())
        elif line.startswith(f"{target}:"):
            inside = True
        elif line and not line.startswith((" ", "\t", "#")):
            inside = False
    return recipe


def _make_phony() -> list[str]:
    """Список `.PHONY` одной строкой (в `Makefile` он один)."""
    lines = MAKEFILE.read_text(encoding="utf-8").splitlines()
    return [line.split(":", 1)[1].strip() for line in lines if line.startswith(".PHONY")]


def test_live_marker_is_declared_and_used() -> None:
    """Маркер и объявлен, и применён: иначе это мёртвая строка в конфиге (D-10)."""
    config = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    markers = config["tool"]["pytest"]["ini_options"]["markers"]
    declared = [marker for marker in markers if marker.startswith("llm:")]
    assert declared == ["llm: обращается к реальной модели, в make test не входит"]

    marked = _marked_live_tests()
    assert marked, (
        "ни один тест в tests/ не помечен llm — отличить «живых нет» от «фильтр сломан» нельзя"
    )


def test_default_collection_selects_no_live_tests() -> None:
    """Обычный сбор не собирает ни одного помеченного теста.

    Отсечение задаёт `addopts` (`-m "not llm"`), поэтому проверка — фактический код
    выхода pytest: 5 означает «ни одного теста не собрано». До правки здесь 0 и
    живой тест в списке.
    """
    proc = _pytest("--collect-only", "-q", LIVE_FILE)

    assert proc.returncode == 5, (
        f"сбор собрал живые тесты: {_file_counts(proc.stdout)}\n{proc.stdout[-800:]}"
    )
    assert _file_counts(proc.stdout) == {}


def test_live_selection_collects_exactly_the_marked_tests() -> None:
    """`-m llm` собирает ровно помеченные тесты — ни больше, ни меньше."""
    marked = _marked_live_counts()
    assert marked, "нет ни одного помеченного теста — сравнивать не с чем"

    proc = _pytest("--collect-only", "-q", "-m", "llm", "tests")

    assert proc.returncode == 0, f"отбор живых тестов не собрал ничего: {proc.stdout[-800:]}"
    assert _file_counts(proc.stdout) == marked


def test_live_selection_without_the_flag_spends_nothing() -> None:
    """`-m llm` без `--live` ничего не отправляет в модель: все живые тесты пропущены.

    Второй замок нужен потому, что `-m llm` можно набрать и по ошибке. Флаг `--live`
    ставит `make eval-live`; без него живой тест пропускается, и в причине назван флаг,
    которым живой слой включается.
    """
    proc = _pytest("-m", "llm", "-rs", LIVE_FILE)

    assert proc.returncode == 0, proc.stdout[-800:]
    assert "1 skipped" in proc.stdout, f"живой тест выполнен: {proc.stdout[-800:]}"
    assert "1 passed" not in proc.stdout
    assert "--live" in proc.stdout, (
        "причина пропуска не называет флаг, которым включается живой слой"
    )


def test_ordinary_tests_still_run_under_the_shared_config() -> None:
    """Общий конфиг не превращает обычные тесты в пропущенные.

    Второй замок (`--live`) и фильтр маркеров живут в общем конфиге, поэтому ошибиться
    ими легко в обе стороны: начать пропускать всё подряд или перестать отсекать живое.
    Здесь берётся дешёвый круг без сети и фикстур — `tests/test_pricing.py`.
    """
    proc = _pytest("tests/test_pricing.py")

    assert proc.returncode == 0, proc.stdout[-800:]
    assert "skipped" not in proc.stdout, f"обычные тесты пропущены: {proc.stdout[-800:]}"
    assert "passed" in proc.stdout


def test_live_flag_is_a_real_option() -> None:
    """Флаг из `make eval-live` действительно принят конфигом.

    Цель в `Makefile` и опция в `tests/conftest.py` живут в разных файлах: без этой
    проверки переименование опции оставило бы `make eval-live` нерабочим, а тест цели —
    зелёным, потому что тот сверяет только текст команды.
    """
    proc = _pytest("--live", "--collect-only", "-q", "tests/test_pricing.py")

    assert proc.returncode == 0, (
        f"конфиг не знает флаг --live: {(proc.stdout + proc.stderr)[-800:]}"
    )
    assert "unrecognized" not in proc.stdout + proc.stderr


def test_live_tier_has_its_own_make_target() -> None:
    """Живой слой запускается отдельной командой, и в `make test` его нет."""
    recipe = _make_recipe("eval-live")
    assert recipe, "в Makefile нет цели eval-live — живой слой нечем запустить"
    assert any("-m llm" in line for line in recipe), f"eval-live не отбирает живые тесты: {recipe}"
    assert any("--live" in line for line in recipe), f"eval-live не включает живые вызовы: {recipe}"
    assert "eval-live" in " ".join(_make_phony()).split(), ".PHONY не перечисляет eval-live"

    assert all("-m llm" not in line for line in _make_recipe("test")), (
        "make test сам отбирает живые тесты"
    )
