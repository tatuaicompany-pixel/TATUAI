from __future__ import annotations

import csv
import json
import zipfile
from pathlib import Path
from typing import Dict
from xml.sax.saxutils import escape

from ocr_engine.core.models import DiagnosticsReport


def export_txt(report: DiagnosticsReport, path: Path) -> Path:
    path.write_text(report.text or "", encoding="utf-8")
    return path


def export_json(report: DiagnosticsReport, path: Path) -> Path:
    path.write_text(report.to_json(), encoding="utf-8")
    return path


def export_csv(report: DiagnosticsReport, path: Path) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["field", "value"])
        writer.writerow(["text", report.text])
        writer.writerow(["quality_score", report.quality_score])
        writer.writerow(["engine_confidence", report.engine_confidence])
        writer.writerow(["variant", report.preprocessing_variant])
        writer.writerow(["latency_ms", report.actual_latency_ms])
        writer.writerow(["pages", report.page_count])
    return path


def export_docx(report: DiagnosticsReport, path: Path) -> Path:
    paragraphs = (report.text or "").splitlines() or [""]
    body = []
    for line in paragraphs:
        body.append(
            "<w:p><w:r><w:t xml:space=\"preserve\">"
            + escape(line)
            + "</w:t></w:r></w:p>"
        )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        + "".join(body)
        + "</w:body></w:document>"
    )
    content_types = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>
"""
    rels = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document_xml)
    return path


def export_bundle(report: DiagnosticsReport, directory: Path, stem: str) -> Dict[str, str]:
    directory.mkdir(parents=True, exist_ok=True)
    return {
        "txt": str(export_txt(report, directory / f"{stem}.txt")),
        "json": str(export_json(report, directory / f"{stem}.json")),
        "csv": str(export_csv(report, directory / f"{stem}.csv")),
        "docx": str(export_docx(report, directory / f"{stem}.docx")),
    }
