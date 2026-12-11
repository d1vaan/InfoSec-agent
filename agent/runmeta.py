"""Метаданные прогона: хэш корпуса, версии правил и онтологии, `run_id`.

Модуль ничего не считает по графу и не знает про оценку: он фиксирует, **что
именно** прогонялось, чтобы два результата можно было сравнить.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import yaml
from rdflib import Graph
from rdflib.namespace import OWL

from agent.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
ONTOLOGY_PATH = ROOT / "ontology" / "core.ttl"
RULES_PATH = ROOT / "rules" / "fstec17-core.yaml"

RUN_ID_TS = "%Y%m%dT%H%M%SZ"
_ARCHITECTURES = ("graph", "llm_only")
_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class RunMetaError(Exception):
    """Метаданные прогона не собраны: не хватает поля или файла."""

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(f"{field}: {reason}")
        self.field = field
        self.reason = reason


@dataclass(frozen=True)
class RunMeta:
    """Неизменяемый паспорт прогона."""

    run_id: str
    architecture: Literal["graph", "llm_only"]
    model: str
    model_version: str
    prompt_version: str
    temperature: float
    corpus_hash: str
    rules_version: str
    ontology_version: str
    started_at: datetime
    # параметры вызова, без которых прогон не повторить: бюджет ответа и режим
    # рассуждения reasoning-моделей (ADR-0017). Дефолтов здесь нет намеренно:
    # забытый параметр обязан отличаться от снятого, а не совпадать с ним
    max_output_tokens: int
    reasoning_effort: str | None
    repeat: int = 0  # 0 — базовый прогон; N≥1 — повтор с суффиксом __rN в run_id

    def __post_init__(self) -> None:
        for field in (
            "run_id",
            "model",
            "model_version",
            "prompt_version",
            "corpus_hash",
            "rules_version",
            "ontology_version",
        ):
            if not getattr(self, field):
                raise RunMetaError(field, "пустое поле прогона")
        if self.architecture not in _ARCHITECTURES:
            raise RunMetaError("architecture", f"допустимо {'|'.join(_ARCHITECTURES)}")
        if self.temperature < 0:
            raise RunMetaError("temperature", "температура не может быть отрицательной")
        if self.repeat < 0:
            raise RunMetaError("repeat", "номер повтора не может быть отрицательным")
        if self.max_output_tokens < 1:
            raise RunMetaError(
                "max_output_tokens",
                f"бюджет ответа должен быть положительным: {self.max_output_tokens}",
            )
        if self.reasoning_effort is not None and not self.reasoning_effort.strip():
            raise RunMetaError(
                "reasoning_effort",
                "пустая строка вместо режима рассуждения: нужен текст или None",
            )
        if not _SHA256_RE.match(self.corpus_hash):
            raise RunMetaError("corpus_hash", "ожидается sha256 в нижнем регистре")
        if self.started_at.tzinfo is None:
            raise RunMetaError("started_at", "время должно быть с часовым поясом")


@dataclass(frozen=True)
class RunIdParts:
    """Разобранный `run_id`; модель — в том виде, в каком она попала в имя."""

    started_at: datetime
    model: str
    architecture: str
    temperature: float
    repeat: int = 0


def corpus_hash(paths: Iterable[Path], *, root: Path | None = None) -> str:
    """sha256 содержимого файлов; пути сортируются, чтобы порядок не влиял."""
    files: list[tuple[str, Path]] = []
    for raw in paths:
        path = Path(raw)
        if not path.is_file():
            raise RunMetaError("corpus", f"нет файла: {path}")
        files.append((_relative_key(path, root), path))
    if not files:
        raise RunMetaError("corpus", "пустой корпус")

    digest = hashlib.sha256()
    for key, path in sorted(files):
        digest.update(key.encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _relative_key(path: Path, root: Path | None) -> str:
    """Путь внутри корпуса: переименование файла меняет хэш, перенос корня — нет."""
    if root is None:
        return path.as_posix()
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise RunMetaError("corpus", f"файл вне корпуса: {path}") from exc


def ontology_version(path: Path = ONTOLOGY_PATH) -> str:
    """Версия онтологии из `owl:versionInfo`."""
    if not path.is_file():
        raise RunMetaError("ontology_version", f"нет файла онтологии: {path}")
    graph = Graph()
    try:
        graph.parse(path, format="turtle")
    except Exception as exc:  # noqa: BLE001 — rdflib бросает разные типы
        raise RunMetaError("ontology_version", f"не разбирается {path}: {exc}") from exc
    versions = sorted(str(item) for item in graph.objects(None, OWL.versionInfo))
    if not versions:
        raise RunMetaError("ontology_version", f"нет owl:versionInfo: {path}")
    return versions[0]


def rules_version(path: Path = RULES_PATH) -> str:
    """Версия каталога правил из поля `version` в YAML."""
    if not path.is_file():
        raise RunMetaError("rules_version", f"нет каталога правил: {path}")
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise RunMetaError("rules_version", f"не разбирается {path}: {exc}") from exc
    version = payload.get("version") if isinstance(payload, dict) else None
    if version is None:
        raise RunMetaError("rules_version", f"нет поля version: {path}")
    return str(version)


def _slug(value: str) -> str:
    """Имя модели в виде, безопасном для имени каталога."""
    return _SLUG_RE.sub("-", value).strip("-")


def _temperature_tag(temperature: float) -> str:
    return f"{temperature:g}"


def _corpus_root(directory: Path, extra_dirs: Iterable[Path]) -> Path:
    """Общий корень корпуса и дополнительных каталогов: ключи не зависят от переноса."""
    return Path(os.path.commonpath([directory.resolve(), *(p.resolve() for p in extra_dirs)]))


def build_run_meta(
    settings: Settings,
    corpus: Path,
    *,
    architecture: Literal["graph", "llm_only"],
    model: str | None = None,
    model_version: str | None = None,
    now: datetime | None = None,
    extra_dirs: Iterable[Path] = (),
    repeat: int | None = None,
) -> RunMeta:
    """Собрать паспорт прогона по настройкам и каталогу корпуса.

    `extra_dirs` — каталоги, чьи файлы тоже входят в прогон (общий шум): они
    попадают в тот же хэш корпуса, иначе два разных корпуса получат один паспорт.
    `repeat` — номер повтора измерения: `None` — основной прогон, `n ≥ 1` — повтор
    с суффиксом `__rn` в `run_id`, чтобы повтор не перезаписал основной прогон.
    """
    if architecture not in _ARCHITECTURES:
        raise RunMetaError("architecture", f"допустимо {'|'.join(_ARCHITECTURES)}")
    if repeat is not None and repeat < 1:
        raise RunMetaError("repeat", f"номер повтора начинается с 1: {repeat}")

    directory = Path(corpus)
    if not directory.is_dir():
        raise RunMetaError("corpus", f"нет каталога корпуса: {directory}")
    extras: list[Path] = []
    for raw in extra_dirs:
        extra = Path(raw)
        if not extra.is_dir():
            raise RunMetaError("corpus", f"нет каталога шума: {extra}")
        extras.append(extra)

    files = sorted(path for path in directory.rglob("*") if path.is_file())
    for extra in extras:
        files.extend(sorted(path for path in extra.rglob("*") if path.is_file()))
    files = sorted(files)
    root = _corpus_root(directory, extras)

    started_at = now or datetime.now(UTC)
    if started_at.tzinfo is None:
        raise RunMetaError("started_at", "время должно быть с часовым поясом")
    started_at = started_at.astimezone(UTC).replace(microsecond=0)

    run_model = model or settings.extractor_model
    parts = [
        started_at.strftime(RUN_ID_TS),
        _slug(run_model),
        architecture,
        f"t{_temperature_tag(settings.temperature)}",
    ]
    if repeat:
        parts.append(f"r{repeat}")
    run_id = "__".join(parts)
    return RunMeta(
        run_id=run_id,
        architecture=architecture,
        model=run_model,
        model_version=model_version or run_model,
        prompt_version=settings.prompt_version,
        temperature=settings.temperature,
        corpus_hash=corpus_hash(files, root=root),
        rules_version=rules_version(),
        ontology_version=ontology_version(),
        started_at=started_at,
        repeat=repeat or 0,
        max_output_tokens=settings.max_output_tokens,
        reasoning_effort=settings.reasoning_effort,
    )


def parse_run_id(run_id: str) -> RunIdParts:
    """Разобрать `run_id` обратно в компоненты; модель — slug, а не исходная строка."""
    parts = run_id.split("__")
    if len(parts) not in (4, 5):
        raise RunMetaError("run_id", f"ожидается 4 или 5 частей через '__': {run_id!r}")
    stamp, model, architecture, temperature = parts[:4]
    repeat = 0
    if len(parts) == 5:
        tag = parts[4]
        if not re.fullmatch(r"r[1-9][0-9]*", tag):
            raise RunMetaError("repeat", f"нет номера повтора: {tag!r}")
        repeat = int(tag[1:])
    if not model:
        raise RunMetaError("run_id", "пустое имя модели")
    if architecture not in _ARCHITECTURES:
        raise RunMetaError("run_id", f"неизвестная архитектура: {architecture!r}")
    if not temperature.startswith("t"):
        raise RunMetaError("run_id", f"нет метки температуры: {temperature!r}")
    try:
        started_at = datetime.strptime(stamp, RUN_ID_TS).replace(tzinfo=UTC)
    except ValueError as exc:
        raise RunMetaError("run_id", f"нет метки времени UTC: {stamp!r}") from exc
    try:
        value = float(temperature[1:])
    except ValueError as exc:
        raise RunMetaError("run_id", f"температура не число: {temperature!r}") from exc
    if value < 0:
        raise RunMetaError("run_id", "температура не может быть отрицательной")
    return RunIdParts(
        started_at=started_at,
        model=model,
        architecture=architecture,
        temperature=value,
        repeat=repeat,
    )


__all__ = [
    "ONTOLOGY_PATH",
    "RULES_PATH",
    "RunIdParts",
    "RunMeta",
    "RunMetaError",
    "build_run_meta",
    "corpus_hash",
    "ontology_version",
    "parse_run_id",
    "rules_version",
]
