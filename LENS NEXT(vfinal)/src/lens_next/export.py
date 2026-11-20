"""Exportação de resultados: TXT, JSON (contrato lens.result/1) e DOCX.

O conteúdo exportado vem exclusivamente do resultado persistido; nada é recalculado nem inventado.
"""

from __future__ import annotations

import io
import json
import re
from typing import Any, Literal

from .errors import InvalidDocument

ExportFormat = Literal["txt", "json", "docx"]
TextVariant = Literal["processed", "raw", "llm"]
_TXT_KEYS = {"processed": "processed", "raw": "raw", "llm": "llm_corrected"}
_TXT_SUFFIX = {"processed": "", "raw": "-bruto", "llm": "-revisado-llm"}

MEDIA_TYPES = {
    "txt": "text/plain; charset=utf-8",
    "json": "application/json",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

_XML_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def export_filename(result: dict[str, Any], fmt: str, variant: str = "processed") -> str:
    stem = re.sub(r"[^\w\-. ]+", "_", result["document"]["name"]).rsplit(".", 1)[0].strip() or "documento"
    suffix = _TXT_SUFFIX.get(variant, "") if fmt == "txt" else ""
    return f"{stem[:80]}{suffix}.{fmt}"


def export_txt(result: dict[str, Any], variant: TextVariant = "processed") -> bytes:
    text = result["text"].get(_TXT_KEYS[variant])
    if text is None:
        raise InvalidDocument("Texto revisado por LLM indisponível para esta leitura: solicite a revisão primeiro.")
    return ("﻿" + text).encode("utf-8")  # BOM: o Bloco de Notas reconhece UTF-8 com acentos


def export_json(result: dict[str, Any]) -> bytes:
    return json.dumps(result, ensure_ascii=False, indent=2).encode("utf-8")


def export_docx(result: dict[str, Any]) -> bytes:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    styles = doc.styles["Normal"]
    styles.font.name = "Calibri"
    styles.font.size = Pt(11)
    doc.core_properties.title = result["document"]["name"]
    doc.core_properties.comments = f"Gerado pelo TATU'AI LENS NEXT · {result['schema_version']} · tarefa {result['job_id']}"

    pages = [page for page in result["pages"] if page["status"] == "ok"]
    for position, page in enumerate(pages):
        if len(result["pages"]) > 1:
            doc.add_heading(f"Página {page['index'] + 1}", level=2)
        for block in page["blocks"]:
            doc.add_paragraph(_XML_INVALID.sub("", block["text"]))
        if position < len(pages) - 1:
            doc.add_page_break()

    doc.add_page_break()
    doc.add_heading("Informações do reconhecimento", level=2)
    metrics = result["metrics"]
    rows = [
        ("Documento", result["document"]["name"]),
        ("Concluído em", result["completed_at"]),
        ("Status", "Concluído" if result["status"] == "completed" else "Concluído parcialmente"),
        ("Motores", ", ".join(f"{e['name']} ({e['version']})" for e in result["engines_run"])),
        ("Idioma", result["language"]["language"] or result["language"]["status"]),
        ("Confiança do motor", "—" if metrics["engine_confidence"] is None else f"{metrics['engine_confidence']:.1%}"),
        ("Tipo de confiança", metrics["confidence_kind"]),
        ("Linhas incertas", str(metrics["uncertain_lines"])),
    ]
    table = doc.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    for label, value in rows:
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = _XML_INVALID.sub("", str(value))
    if result["routing"]["limitations"]:
        doc.add_paragraph("Limitações registradas:")
        for item in result["routing"]["limitations"]:
            doc.add_paragraph(item, style="List Bullet")

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def export_result(result: dict[str, Any], fmt: str, variant: str = "processed") -> tuple[bytes, str, str]:
    if fmt == "txt":
        if variant not in _TXT_KEYS:
            raise InvalidDocument("Variante de texto inválida.")
        data = export_txt(result, variant)  # type: ignore[arg-type]
    elif fmt == "json":
        data = export_json(result)
    elif fmt == "docx":
        data = export_docx(result)
    else:
        raise InvalidDocument("Formato de exportação não suportado.")
    return data, MEDIA_TYPES[fmt], export_filename(result, fmt, variant)
