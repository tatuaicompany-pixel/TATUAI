from __future__ import annotations

from pathlib import Path

import pytest

from ocr_engine.core.exceptions import IngestionError
from ocr_engine.core.jsonutil import json_safe
from ocr_engine.core.models import DiagnosticsReport
from ocr_engine.exporting import export_docx
from ocr_engine.ingestion.document_loader import pdf_to_pages, sniff_suffix, validate_upload


def test_sniff_png_and_pdf():
    assert sniff_suffix(b"\x89PNG\r\n\x1a\nrest") == ".png"
    assert sniff_suffix(b"%PDF-1.7") == ".pdf"
    assert sniff_suffix(b"not-a-file") is None


def test_validate_rejects_empty_and_mismatch():
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 20
    try:
        validate_upload("", png, 25)
        assert False
    except IngestionError:
        pass
    try:
        validate_upload("a.txt", png, 25)
        assert False
    except IngestionError:
        pass
    try:
        validate_upload("x.png", b"", 25)
        assert False
    except IngestionError:
        pass
    assert validate_upload("foto.jpg", b"\xff\xd8\xff" + b"\x00" * 10, 25) == ".jpg"


def test_json_safe_numpy_like():
    class Fake:
        def item(self):
            return 0.91

    assert json_safe({"v": Fake(), "pts": [(1, 2)]}) == {"v": 0.91, "pts": [[1, 2]]}


def test_export_docx(tmp_path: Path):
    report = DiagnosticsReport(text="Linha 1\nLinha 2", request_file_name="doc.png")
    path = export_docx(report, tmp_path / "out.docx")
    assert path.exists()
    assert path.stat().st_size > 20


def test_pdf_multipage(tmp_path: Path):
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    for text in ("Pagina um TATUAI", "Pagina dois OCR"):
        page = doc.new_page(width=400, height=300)
        page.insert_text((40, 80), text)
    pdf_path = tmp_path / "multi.pdf"
    doc.save(pdf_path)
    doc.close()
    pages, meta = pdf_to_pages(pdf_path, tmp_path, max_pages=20)
    assert meta["pages_total"] == 2
    assert len(pages) == 2
    assert all(p.exists() for p in pages)
