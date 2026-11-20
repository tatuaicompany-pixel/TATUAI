"""Identificação de formato pela assinatura binária (nunca pela extensão declarada)."""

from __future__ import annotations

from dataclasses import dataclass

from ..errors import UnsupportedFormat


@dataclass(frozen=True)
class FormatInfo:
    key: str
    media_type: str
    extension: str
    label: str


SUPPORTED_FORMATS: tuple[FormatInfo, ...] = (
    FormatInfo("png", "image/png", "png", "PNG"),
    FormatInfo("jpeg", "image/jpeg", "jpg", "JPG"),
    FormatInfo("bmp", "image/bmp", "bmp", "BMP"),
    FormatInfo("tiff", "image/tiff", "tiff", "TIFF"),
    FormatInfo("webp", "image/webp", "webp", "WEBP"),
    FormatInfo("pdf", "application/pdf", "pdf", "PDF"),
)
_BY_KEY = {fmt.key: fmt for fmt in SUPPORTED_FORMATS}


def sniff_format(head: bytes) -> FormatInfo:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return _BY_KEY["png"]
    if head.startswith(b"\xff\xd8\xff"):
        return _BY_KEY["jpeg"]
    if head.startswith(b"BM") and len(head) >= 14:
        return _BY_KEY["bmp"]
    if head.startswith((b"II*\x00", b"MM\x00*")):
        return _BY_KEY["tiff"]
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return _BY_KEY["webp"]
    # A especificação PDF tolera bytes antes do cabeçalho; aceitamos até 1 KiB de prefixo.
    if b"%PDF-" in head[:1024]:
        return _BY_KEY["pdf"]
    raise UnsupportedFormat(
        "Formato não suportado. Envie PNG, JPG, BMP, TIFF, WEBP ou PDF.",
        details={"accepted": [fmt.label for fmt in SUPPORTED_FORMATS]},
    )
