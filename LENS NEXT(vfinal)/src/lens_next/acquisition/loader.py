"""Validação profunda e rasterização de páginas (imagens, TIFF multipágina e PDF).

Garante: decodificação completa, limite de pixels (proteção contra bombas de descompressão), limite de
páginas, orientação EXIF aplicada, transparência composta sobre branco e lado máximo por página.
"""

from __future__ import annotations

import hashlib
import io
import warnings
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from ..config import LimitSettings
from ..errors import DocumentTooLarge, InvalidDocument
from .formats import FormatInfo, sniff_format


@dataclass
class PageImage:
    index: int
    image: Image.Image  # RGB

    def as_array(self) -> np.ndarray:
        return np.asarray(self.image)


@dataclass
class LoadedDocument:
    path: Path
    format: FormatInfo
    size_bytes: int
    sha256: str
    page_count: int
    warnings: list[str] = field(default_factory=list)
    _limits: LimitSettings | None = None

    def pages(self) -> Iterator[PageImage]:
        assert self._limits is not None
        if self.format.key == "pdf":
            yield from _iter_pdf_pages(self.path, self._limits)
        else:
            yield from _iter_image_pages(self.path, self._limits)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _to_rgb(image: Image.Image) -> Image.Image:
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        background.alpha_composite(rgba)
        return background.convert("RGB")
    if image.mode == "I;16" or image.mode.startswith("I;16"):
        array = np.asarray(image, dtype=np.uint16)
        return Image.fromarray((array >> 8).astype(np.uint8)).convert("RGB")
    if image.mode == "I":
        array = np.asarray(image, dtype=np.int64)
        array = np.clip(array, 0, 65535)
        scale = 255.0 / max(1, int(array.max()))
        return Image.fromarray((array * scale).astype(np.uint8)).convert("RGB")
    return image.convert("RGB")


def _limit_side(image: Image.Image, max_side: int) -> Image.Image:
    longest = max(image.size)
    if longest <= max_side:
        return image
    scale = max_side / longest
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    return image.resize(size, Image.Resampling.LANCZOS)


def _open_image(path: Path, limits: LimitSettings) -> Image.Image:
    Image.MAX_IMAGE_PIXELS = limits.max_image_megapixels * 1_000_000
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(path)
            if image.width * image.height > limits.max_image_megapixels * 1_000_000:
                raise DocumentTooLarge(
                    f"Imagem com resolução acima do limite de {limits.max_image_megapixels} megapixels."
                )
            return image
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise DocumentTooLarge(
            f"Imagem com resolução acima do limite de {limits.max_image_megapixels} megapixels."
        ) from exc
    except UnidentifiedImageError as exc:
        raise InvalidDocument("A imagem está corrompida ou não pôde ser decodificada.") from exc


def _count_image_frames(path: Path, limits: LimitSettings) -> int:
    image = _open_image(path, limits)
    try:
        frames = getattr(image, "n_frames", 1)
        # Decodificação completa do primeiro quadro para detectar truncamento.
        image.load()
    except OSError as exc:
        raise InvalidDocument("A imagem está corrompida ou truncada.") from exc
    finally:
        image.close()
    return int(frames)


def _iter_image_pages(path: Path, limits: LimitSettings) -> Iterator[PageImage]:
    image = _open_image(path, limits)
    try:
        frames = min(getattr(image, "n_frames", 1), limits.max_pdf_pages)
        for index in range(frames):
            if frames > 1:
                image.seek(index)
            try:
                image.load()
            except OSError as exc:
                raise InvalidDocument(f"Falha ao decodificar a página {index + 1} da imagem.") from exc
            rgb = _limit_side(_to_rgb(image.copy()), limits.max_page_side_px)
            yield PageImage(index=index, image=rgb)
    finally:
        image.close()


def _pdf_open(path: Path):
    import pypdfium2 as pdfium

    try:
        return pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as exc:
        message = str(exc).lower()
        if "password" in message:
            raise InvalidDocument("PDF protegido por senha não é suportado.") from exc
        raise InvalidDocument("O PDF está corrompido ou não pôde ser aberto.") from exc


def _iter_pdf_pages(path: Path, limits: LimitSettings) -> Iterator[PageImage]:
    pdf = _pdf_open(path)
    try:
        for index in range(len(pdf)):
            page = pdf[index]
            try:
                width_pt, height_pt = page.get_size()
                scale = limits.pdf_render_dpi / 72.0
                longest_px = max(width_pt, height_pt) * scale
                if longest_px > limits.max_page_side_px:
                    scale = limits.max_page_side_px / max(width_pt, height_pt)
                bitmap = page.render(scale=scale)
                image = bitmap.to_pil().convert("RGB")
                bitmap.close()
            finally:
                page.close()
            yield PageImage(index=index, image=image)
    finally:
        pdf.close()


def open_document(path: Path, limits: LimitSettings) -> LoadedDocument:
    """Validação profunda: formato, integridade e quantidade de páginas."""

    size = path.stat().st_size
    if size == 0:
        raise InvalidDocument("O arquivo está vazio.")
    if size > limits.max_upload_mb * 1024 * 1024:
        raise DocumentTooLarge(f"O arquivo excede o limite de {limits.max_upload_mb} MB.")
    with path.open("rb") as handle:
        head = handle.read(1024)
    fmt = sniff_format(head)
    warnings_list: list[str] = []
    if fmt.key == "pdf":
        pdf = _pdf_open(path)
        try:
            page_count = len(pdf)
        finally:
            pdf.close()
        if page_count == 0:
            raise InvalidDocument("O PDF não contém páginas.")
        if page_count > limits.max_pdf_pages:
            raise DocumentTooLarge(
                f"O PDF tem {page_count} páginas; o limite atual é {limits.max_pdf_pages}.",
                details={"page_count": page_count, "max_pages": limits.max_pdf_pages},
            )
    else:
        page_count = _count_image_frames(path, limits)
        if page_count > limits.max_pdf_pages:
            warnings_list.append(
                f"A imagem tem {page_count} quadros; somente os primeiros {limits.max_pdf_pages} serão processados."
            )
            page_count = limits.max_pdf_pages
    return LoadedDocument(
        path=path,
        format=fmt,
        size_bytes=size,
        sha256=_sha256(path),
        page_count=page_count,
        warnings=warnings_list,
        _limits=limits,
    )


def encode_preview(image: Image.Image, max_side: int) -> bytes:
    preview = _limit_side(image, max_side)
    buffer = io.BytesIO()
    preview.save(buffer, format="PNG", optimize=False)
    return buffer.getvalue()
