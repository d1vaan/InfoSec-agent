"""Границы модулей (docs/13 § 6): AST-скан запрещённых импортов и файлового ввода.

Покрывает два инварианта: «LLM не вызывается вне `extract`/`explain`» и «`assess` не читает
документы», плюс инвариант ветки A («`llm_only` не строит граф»), которого в § 6 раньше не было.
Сканер сознательно консервативен: sees относительные и динамические импорты, чтение через
`open(`, `read_text`, `read_bytes` и `path.open()`; исключение — только явно разрешённая функция.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOC_PLAN = ROOT / "docs" / "13-build-plan.md"

LLM_AND_TEXT: tuple[str, ...] = ("litellm", "agent.llm", "agent.ingest")
NETWORK: tuple[str, ...] = ("socket", "ssl", "http.client", "urllib.request", "requests", "httpx")
NO_GRAPH: tuple[str, ...] = ("agent.graph", "agent.store")

#: Модули, которым запрещены модель, текст и сеть.
BOUNDARIES: dict[str, tuple[str, ...]] = {
    "agent/assess.py": LLM_AND_TEXT + NETWORK,
    "agent/graph.py": LLM_AND_TEXT + NETWORK,
    "agent/meta.py": LLM_AND_TEXT + NETWORK,
    "rules/compile.py": LLM_AND_TEXT + NETWORK,
}

#: Где файловый ввод разрешён: модуль → имена функций. Всё остальное — нарушение.
#: `main` в оценке читает граф из `--graph`; компилятор правил читает сам каталог и схему —
#: это не корпус документов, поэтому исключение названо именами двух загрузчиков.
FILE_READS_ALLOWED: dict[str, tuple[str, ...]] = {
    "agent/assess.py": ("main",),
    "agent/graph.py": (),
    "agent/meta.py": (),
    "rules/compile.py": ("_schema", "load_rules"),
}
BASELINE = "eval/baselines/llm_only.py"
READ_METHODS = frozenset({"read_text", "read_bytes", "open"})


def _tree(rel: str) -> ast.Module:
    """Разобрать модуль из репозитория."""
    return ast.parse((ROOT / rel).read_text(encoding="utf-8"))


def _resolve(rel: str, node: ast.ImportFrom) -> list[str]:
    """Полные имена модулей из `from … import …`, включая относительные импорты."""
    if node.level == 0:
        base = node.module or ""
    else:
        pkg = list(Path(rel).with_suffix("").parts[:-1])
        parent = ".".join(pkg[: max(0, len(pkg) - node.level + 1)])
        base = f"{parent}.{node.module}" if node.module else parent
    # `from agent import store` — это и подмодуль, и имя: проверяем обе формы
    return [base, *(f"{base}.{alias.name}" for alias in node.names if base)]


def _is_dynamic(node: ast.AST) -> bool:
    """`importlib.import_module("…")` и `__import__("…")` — импорт, которого нет в `import`."""
    if not isinstance(node, ast.Call):
        return False
    if isinstance(node.func, ast.Name):
        return node.func.id == "__import__"
    return isinstance(node.func, ast.Attribute) and node.func.attr == "import_module"


def _imported(rel: str, tree: ast.AST) -> list[tuple[int, str]]:
    """Имена модулей, которые код делает доступными, с номерами строк."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            found += [(node.lineno, name) for name in _resolve(rel, node)]
        elif _is_dynamic(node):
            for arg in node.args[:1]:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found.append((node.lineno, arg.value))
    return found


def _banned_imports(rel: str, tree: ast.AST, banned: tuple[str, ...]) -> list[str]:
    """Список «импорт под запретом» — пустой означает, что граница цела."""
    return [
        f"{rel}:{line}: импорт {name}"
        for line, name in _imported(rel, tree)
        if any(name == item or name.startswith(f"{item}.") for item in banned)
    ]


def _scan_reads(node: ast.AST, scope: str) -> list[tuple[int, str, str]]:
    """Чтение файлов с именами ближайшей enclosing-функции."""
    hits: list[tuple[int, str, str]] = []
    for child in ast.iter_child_nodes(node):
        inner = child.name if isinstance(child, ast.FunctionDef) else scope
        if isinstance(child, ast.Name) and child.id == "open":
            hits.append((child.lineno, scope, "open()"))
        elif isinstance(child, ast.Attribute) and child.attr in READ_METHODS:
            hits.append((child.lineno, scope, f".{child.attr}()"))
        hits += _scan_reads(child, inner)
    return hits


def _reads_outside(tree: ast.AST, allowed: tuple[str, ...], rel: str = "<исходник>") -> list[str]:
    """Чтение файлов вне разрешённых функций."""
    return [
        f"{rel}:{line}: {how} вне {sorted(allowed)}"
        for line, scope, how in _scan_reads(tree, "<модуль>")
        if scope not in allowed
    ]


# --- сами границы ----------------------------------------------------------


@pytest.mark.parametrize("rel", sorted(BOUNDARIES))
def test_boundary_module_has_no_forbidden_imports(rel: str) -> None:
    assert _banned_imports(rel, _tree(rel), BOUNDARIES[rel]) == []


@pytest.mark.parametrize("rel", sorted(FILE_READS_ALLOWED))
def test_module_reads_files_only_where_allowed(rel: str) -> None:
    assert _reads_outside(_tree(rel), FILE_READS_ALLOWED[rel], rel) == []


def test_rule_catalog_reads_are_exactly_the_two_loaders() -> None:
    """Исключение компилятора не шире двух загрузчиков каталога: больше — уже чтение корпуса."""
    scopes = {scope for _, scope, _ in _scan_reads(_tree("rules/compile.py"), "<модуль>")}
    assert scopes == set(FILE_READS_ALLOWED["rules/compile.py"])


def test_llm_only_baseline_does_not_build_graph() -> None:
    """Ветка A не имеет доступа к графу: ей неоткуда подмешать выводы ветки B."""
    assert _banned_imports(BASELINE, _tree(BASELINE), NO_GRAPH) == []


def test_doc_plan_names_exactly_the_scanned_modules() -> None:
    """`docs/13` § 6 и список выше не разъезжаются: документ обещает ровно эту защиту."""
    section = DOC_PLAN.read_text(encoding="utf-8").split("## 6. Сквозные инварианты", 1)[1]
    body = section.split("\n## ", 1)[0]
    rows = [line for line in body.splitlines() if "test_boundaries.py" in line]
    assert rows, "в docs/13 § 6 не осталось строк про test_boundaries.py"
    listed = {m for row in rows for m in re.findall(r"`((?:agent|rules)/[\w/.-]+\.py)`", row)}
    assert listed == set(BOUNDARIES)


# --- зубья сканера: каждая запрещённая форма должна быть найдена -----------


@pytest.mark.parametrize(
    ("source", "name"),
    [
        pytest.param("import litellm\n", "litellm", id="прямой импорт litellm"),
        pytest.param(
            "from litellm.types.utils import ModelResponse\n",
            "litellm.types.utils",
            id="подмодуль litellm",
        ),
        pytest.param(
            "from agent.llm.client import LLMClient\n",
            "agent.llm.client",
            id="импорт клиента модели",
        ),
        pytest.param(
            "def f():\n    from agent.ingest import ingest_scenario\n",
            "agent.ingest",
            id="импорт текста в теле функции",
        ),
        pytest.param(
            "from .ingest import ingest_scenario\n",
            "agent.ingest",
            id="относительный импорт текста",
        ),
        pytest.param(
            "from . import ingest\n",
            "agent.ingest",
            id="относительный импорт пакета",
        ),
        pytest.param(
            "from agent import ingest\n",
            "agent.ingest",
            id="импорт подмодуля из пакета",
        ),
        pytest.param(
            "import importlib\n\nimportlib.import_module('agent.llm.cache')\n",
            "agent.llm.cache",
            id="динамический импорт importlib",
        ),
        pytest.param(
            "__import__('agent.llm.client')\n",
            "agent.llm.client",
            id="динамический импорт __import__",
        ),
        pytest.param("import socket\n", "socket", id="прямой сокет"),
        pytest.param("import requests\n\nrequests.get('http://x')\n", "requests", id="requests"),
    ],
)
def test_guard_finds_every_form_of_forbidden_import(source: str, name: str) -> None:
    """Сканер не декорация: любую из этих форм он обязан назвать по имени модуля."""
    hits = _banned_imports("agent/assess.py", ast.parse(source), BOUNDARIES["agent/assess.py"])
    assert hits, f"пропущена форма импорта: {source!r}"
    assert name in hits[0]


def test_guard_treats_same_prefix_names_as_different_modules() -> None:
    """`agent.assess_helper` не «агентский llm»: запрет действует по границе имени."""
    source = "from agent.assess import assess\nimport llmkit\n"
    assert _banned_imports("agent/meta.py", ast.parse(source), BOUNDARIES["agent/meta.py"]) == []


def test_guard_finds_graph_and_store_imported_by_name_from_package() -> None:
    """`from agent import store` опасен так же, как `import agent.store`: форма не спасает."""
    for source in ("from agent import store\n", "from agent.graph import GraphStore\n"):
        hits = _banned_imports(BASELINE, ast.parse(source), NO_GRAPH)
        assert hits and hits[0].startswith(f"{BASELINE}:"), f"пропущена форма: {source!r}"


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("def helper(p):\n    return p.read_text(encoding='utf-8')\n", id="read_text"),
        pytest.param("def helper(p):\n    return p.read_bytes()\n", id="read_bytes"),
        pytest.param(
            "def helper(p):\n    with open(p, encoding='utf-8') as h:\n        return h.read()\n",
            id="встроенный open",
        ),
        pytest.param("def helper(p):\n    return p.open(encoding='utf-8')\n", id="path.open"),
        pytest.param("DATA = (p / 'x.ttl').read_text(encoding='utf-8')\n", id="на уровне модуля"),
        pytest.param(
            "def main():\n    def inner(p):\n        return p.read_text()\n    return inner\n",
            id="вложенная функция внутри main",
        ),
    ],
)
def test_guard_finds_reads_outside_main(source: str) -> None:
    assert _reads_outside(ast.parse(source), ("main",))


def test_guard_allows_the_documented_exception() -> None:
    """Единственное исключение — чтение `--graph` в `main`: оно разрешено."""
    source = "def main(argv=None):\n    return graph_path.read_text(encoding='utf-8')\n"
    assert _reads_outside(ast.parse(source), ("main",)) == []
