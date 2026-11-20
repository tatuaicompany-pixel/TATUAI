from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

from ocr_engine.core.config import ALLOWED_DOCUMENT_EXTENSIONS, ALLOWED_EXTENSIONS, EngineConfig
from ocr_engine.core.exceptions import IngestionError, UnsupportedFormatError
from ocr_engine.core.logging_setup import get_logger

logger = get_logger("ingestion")

SIGNATURES = (
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"%PDF", ".pdf"),
    (b"BM", ".bmp"),
    (b"II*\x00", ".tif"),
    (b"MM\x00*", ".tif"),
    (b"RIFF", ".webp"),
)


def sniff_suffix(payload: bytes) -> str | None:
    if not payload:
        return None
    for magic, suffix in SIGNATURES:
        if payload.startswith(magic):
            if suffix == ".webp" and b"WEBP" not in payload[:16]:
                return None
            return suffix
    return None


def validate_upload(filename: str, payload: bytes, max_mb: int) -> str:
    if not filename or not str(filename).strip():
        raise IngestionError("Nome de arquivo ausente.")
    if not payload:
        raise IngestionError("Arquivo vazio.")
    if len(payload) > max_mb * 1024 * 1024:
        raise IngestionError(f"Arquivo excede {max_mb} MB.")
    declared = Path(filename).suffix.lower()
    sniffed = sniff_suffix(payload)
    if sniffed is None:
        raise IngestionError("Conteúdo do arquivo não corresponde a uma imagem ou PDF válido.")
    aliases = {
        ".jpg": {".jpg", ".jpeg"},
        ".tif": {".tif", ".tiff"},
        ".png": {".png"},
        ".pdf": {".pdf"},
        ".bmp": {".bmp"},
        ".webp": {".webp"},
    }
    allowed = aliases.get(sniffed, {sniffed})
    if declared and declared not in allowed:
        raise IngestionError(
            f"Extensão {declared} não corresponde ao conteúdo do arquivo ({sniffed})."
        )
    return sniffed


def resolve_input(path: Path, work_dir: Path, config: EngineConfig) -> Tuple[List[Path], dict]:
    suffix = path.suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise UnsupportedFormatError(
            f"Formato não suportado: {suffix or 'desconhecido'}. "
            f"Use: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        )
    if suffix in ALLOWED_DOCUMENT_EXTENSIONS:
        pages, meta = pdf_to_pages(path, work_dir, config.max_pdf_pages)
        return pages, meta
    return [path], {"page_count": 1, "pages_total": 1, "pdf": False, "truncated": False}


def pdf_to_pages(pdf_path: Path, output_dir: Path, max_pages: int = 20) -> Tuple[List[Path], dict]:
    try:
        import fitz
    except ImportError as exc:
        raise IngestionError("Suporte a PDF requer PyMuPDF. Instale requirements-web.txt.") from exc

    doc = fitz.open(pdf_path)
    try:
        if doc.page_count == 0:
            raise IngestionError("PDF sem páginas.")
        total = doc.page_count
        limit = min(total, max(1, max_pages))
        pages: List[Path] = []
        for index in range(limit):
            page = doc.load_page(index)
            pix = page.get_pixmap(matrix=fitz.Matrix(1.4, 1.4), alpha=False)
            out = output_dir / f"{pdf_path.stem}_page{index + 1}.png"
            pix.save(out)
            pages.append(out)
        logger.info("PDF convertido: %s páginas de %s (total %s)", len(pages), pdf_path.name, total)
        return pages, {
            "page_count": len(pages),
            "pages_total": total,
            "pdf": True,
            "truncated": total > limit,
        }
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError(f"PDF inválido ou corrompido: {exc}") from exc
    finally:
        doc.close()
