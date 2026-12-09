"""Контракт U-05: сценарий → манифест, документы, чанки со смещениями."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from agent.ingest import (
    IngestError,
    chunk_document,
    ingest_scenario,
    load_document,
    load_manifest,
)
from agent.models import Document, DocumentSpec

ROOT = Path(__file__).resolve().parents[1]
S9 = ROOT / "data" / "scenarios" / "S9"


def make_doc(text: str) -> Document:
    return Document(id="doc:test", path="test.md", kind="registry", date=None, text=text)


def test_markdown_and_txt_are_read_as_is(tmp_path: Path) -> None:
    (tmp_path / "a.md").write_text("# Заголовок\n\nТекст.", encoding="utf-8")
    (tmp_path / "b.txt").write_text("Просто текст", encoding="utf-8")

    md = load_document(tmp_path, DocumentSpec(path="a.md", kind="registry"))
    txt = load_document(tmp_path, DocumentSpec(path="b.txt", kind="registry"))

    assert md.id == "doc:a"
    assert "Заголовок" in md.text
    assert txt.text == "Просто текст"


def test_csv_rows_joined_by_pipe(tmp_path: Path) -> None:
    (tmp_path / "r.csv").write_text("host,zone\nweb01,dmz\n", encoding="utf-8")

    doc = load_document(tmp_path, DocumentSpec(path="r.csv", kind="registry"))

    assert "host | zone" in doc.text
    assert "web01 | dmz" in doc.text


def test_docx_is_read(tmp_path: Path) -> None:
    from docx import Document as DocxDocument

    docx = DocxDocument()
    docx.add_paragraph("Первый абзац")
    docx.add_paragraph("Второй абзац")
    docx.save(tmp_path / "d.docx")

    doc = load_document(tmp_path, DocumentSpec(path="d.docx", kind="policy"))

    assert "Первый абзац" in doc.text
    assert doc.text.index("Первый") < doc.text.index("Второй")


def test_unknown_extension_raises(tmp_path: Path) -> None:
    (tmp_path / "x.pdf").write_bytes(b"%PDF-1.4")

    with pytest.raises(IngestError) as info:
        load_document(tmp_path, DocumentSpec(path="x.pdf", kind="registry"))

    assert "pdf" in str(info.value)


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(IngestError):
        load_document(tmp_path, DocumentSpec(path="nope.md", kind="registry"))


def test_span_invariant_on_every_chunk() -> None:
    text = "# Реестр\n\nХост web01 в зоне ДМЗ.\n\nБаза данных db01 хранит ПДн.\n"
    doc = make_doc(text)

    chunks = chunk_document(doc, max_chars=200)

    assert chunks
    for chunk in chunks:
        assert doc.text[chunk.span[0] : chunk.span[1]] == chunk.text


def test_chunks_cover_full_text() -> None:
    text = "# Заголовок\n\nПервый абзац.\n\nВторой абзац.\n\nТретий.\n"
    doc = make_doc(text)

    chunks = chunk_document(doc, max_chars=200)

    assert chunks[0].span[0] == 0
    assert chunks[-1].span[1] == len(text)
    for left, right in zip(chunks, chunks[1:], strict=False):
        assert left.span[1] == right.span[0]


def test_chunk_ids_are_sequential() -> None:
    doc = make_doc("# A\n\nблок один\n\nблок два\n\nблок три\n")

    chunks = chunk_document(doc, max_chars=200)

    assert [c.id for c in chunks] == [f"doc:test#c{i:02d}" for i in range(len(chunks))]


def test_max_chars_is_respected() -> None:
    doc = make_doc("абзац. " * 200)

    chunks = chunk_document(doc, max_chars=100)

    assert len(chunks) > 1
    assert all(len(c.text) <= 100 for c in chunks)


def test_long_paragraph_split_without_loss() -> None:
    doc = make_doc("Предложение номер один. " * 30)

    chunks = chunk_document(doc, max_chars=80)

    rejoined = "".join(c.text for c in chunks)
    assert rejoined == doc.text


def test_empty_document_gives_no_chunks() -> None:
    doc = make_doc("")

    assert chunk_document(doc) == []


def test_whitespace_only_document_gives_no_chunks() -> None:
    doc = make_doc("   \n\n  \n")

    assert chunk_document(doc) == []


def test_manifest_requires_valid_id(tmp_path: Path) -> None:
    payload = {
        "id": "S1-mini",
        "title": "Плохой id",
        "system": {"id": "sys-a", "name": "Система"},
        "assets": [{"id": "asset:a1", "type": "Host", "name": "A", "zone": "zone:lan"}],
        "documents": [{"path": "a.md", "kind": "registry"}],
    }
    (tmp_path / "manifest.yaml").write_text(yaml.safe_dump(payload), encoding="utf-8")
    (tmp_path / "a.md").write_text("текст", encoding="utf-8")

    with pytest.raises(IngestError):
        load_manifest(tmp_path)


def test_manifest_unknown_field_rejected(tmp_path: Path) -> None:
    payload = {
        "id": "S7",
        "title": "Лишнее поле",
        "system": {"id": "sys-a", "name": "Система"},
        "assets": [{"id": "asset:a1", "type": "Host", "name": "A", "zone": "zone:lan"}],
        "documents": [{"path": "a.md", "kind": "registry"}],
        "extra": 1,
    }
    (tmp_path / "manifest.yaml").write_text(yaml.safe_dump(payload), encoding="utf-8")
    (tmp_path / "a.md").write_text("текст", encoding="utf-8")

    with pytest.raises(IngestError):
        load_manifest(tmp_path)


def test_manifest_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(IngestError):
        load_manifest(tmp_path)


def test_ingest_scenario_end_to_end(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "registry.md").write_text(
        "# Реестр\n\nБаза данных db01 хранит ПДн.\n", encoding="utf-8"
    )
    payload = {
        "id": "S7",
        "title": "Мини-сценарий",
        "system": {"id": "sys-a", "name": "Система"},
        "assets": [{"id": "asset:db01", "type": "Database", "name": "БД", "zone": "zone:dmz"}],
        "documents": [{"path": "docs/registry.md", "kind": "registry"}],
    }
    (tmp_path / "manifest.yaml").write_text(yaml.safe_dump(payload), encoding="utf-8")

    result = ingest_scenario(tmp_path)

    assert result.manifest.id == "S7"
    assert [d.id for d in result.documents] == ["doc:registry"]
    assert {c.doc_id for c in result.chunks} == {"doc:registry"}
    assert result.warnings == []


def test_ingest_scenario_warns_on_empty_document(tmp_path: Path) -> None:
    (tmp_path / "empty.md").write_text("", encoding="utf-8")
    payload = {
        "id": "S7",
        "title": "Пустой документ",
        "system": {"id": "sys-a", "name": "Система"},
        "assets": [{"id": "asset:a1", "type": "Host", "name": "A", "zone": "zone:lan"}],
        "documents": [{"path": "empty.md", "kind": "noise"}],
    }
    (tmp_path / "manifest.yaml").write_text(yaml.safe_dump(payload), encoding="utf-8")

    result = ingest_scenario(tmp_path)

    assert result.chunks == []
    assert any("empty" in w for w in result.warnings)


def test_s9_fixture_ingests() -> None:
    if not S9.is_dir():
        pytest.skip("фикстура S9 отсутствует")

    result = ingest_scenario(S9)

    assert result.manifest.id == "S9"
    assert len(result.documents) == 1
    assert result.chunks
    for chunk in result.chunks:
        doc = next(d for d in result.documents if d.id == chunk.doc_id)
        assert doc.text[chunk.span[0] : chunk.span[1]] == chunk.text


def test_manifest_schema() -> None:
    import json

    import jsonschema

    schema = json.loads((ROOT / "schemas" / "scenario.schema.json").read_text(encoding="utf-8"))
    data = yaml.safe_load((S9 / "manifest.yaml").read_text(encoding="utf-8"))

    jsonschema.validate(instance=data, schema=schema)


def test_max_chars_must_be_positive() -> None:
    doc = make_doc("текст")

    with pytest.raises(ValueError):
        chunk_document(doc, max_chars=0)
