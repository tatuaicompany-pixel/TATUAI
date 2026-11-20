import io

import pytest
from PIL import Image

from lens_next.acquisition import open_document, sniff_format
from lens_next.config import LimitSettings
from lens_next.errors import DocumentTooLarge, InvalidDocument, UnsupportedFormat

from .conftest import encode, pdf_bytes, text_image


@pytest.mark.parametrize("fmt,key", [("PNG", "png"), ("JPEG", "jpeg"), ("BMP", "bmp"), ("TIFF", "tiff"), ("WEBP", "webp")])
def test_sniff_images(fmt, key):
    assert sniff_format(encode(text_image(["x"]), fmt)[:1024]).key == key


def test_sniff_pdf():
    assert sniff_format(pdf_bytes(1)[:1024]).key == "pdf"


@pytest.mark.parametrize("payload", [b"hello world", b"GIF89a....", b"PK\x03\x04docx", b""])
def test_sniff_rejects_unknown(payload):
    with pytest.raises(UnsupportedFormat):
        sniff_format(payload)


def write(tmp_path, data, name="doc.bin"):
    path = tmp_path / name
    path.write_bytes(data)
    return path


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "BMP", "WEBP"])
def test_open_single_images(tmp_path, fmt):
    doc = open_document(write(tmp_path, encode(text_image(["Olá"]), fmt)), LimitSettings())
    assert doc.page_count == 1
    pages = list(doc.pages())
    assert len(pages) == 1 and pages[0].image.mode == "RGB"
    assert len(doc.sha256) == 64


def test_multipage_tiff(tmp_path):
    frames = [text_image([f"p{i}"]) for i in range(3)]
    buffer = io.BytesIO()
    frames[0].save(buffer, format="TIFF", save_all=True, append_images=frames[1:])
    doc = open_document(write(tmp_path, buffer.getvalue()), LimitSettings())
    assert doc.page_count == 3
    assert len(list(doc.pages())) == 3


def test_pdf_pages_and_limit(tmp_path):
    doc = open_document(write(tmp_path, pdf_bytes(3)), LimitSettings())
    assert doc.page_count == 3
    assert [p.index for p in doc.pages()] == [0, 1, 2]
    with pytest.raises(DocumentTooLarge):
        open_document(write(tmp_path, pdf_bytes(3), "b.pdf"), LimitSettings(max_pdf_pages=2))


def test_rgba_composited_on_white(tmp_path):
    image = Image.new("RGBA", (50, 50), (0, 0, 0, 0))
    doc = open_document(write(tmp_path, encode(image, "PNG")), LimitSettings())
    page = next(doc.pages())
    assert page.image.getpixel((10, 10)) == (255, 255, 255)


def test_empty_and_corrupt(tmp_path):
    with pytest.raises(InvalidDocument):
        open_document(write(tmp_path, b""), LimitSettings())
    truncated = encode(text_image(["abc"]), "PNG")[:200]
    with pytest.raises(InvalidDocument):
        open_document(write(tmp_path, truncated, "t.png"), LimitSettings())
    with pytest.raises(InvalidDocument):
        open_document(write(tmp_path, b"%PDF-1.4 lixo sem estrutura", "x.pdf"), LimitSettings())


def test_pixel_limit(tmp_path):
    big = Image.new("RGB", (2500, 2500), "white")
    with pytest.raises(DocumentTooLarge):
        open_document(write(tmp_path, encode(big, "PNG")), LimitSettings(max_image_megapixels=1))


def test_page_side_limit(tmp_path):
    big = Image.new("RGB", (3000, 1000), "white")
    doc = open_document(write(tmp_path, encode(big, "PNG")), LimitSettings(max_page_side_px=1500))
    assert max(next(doc.pages()).image.size) == 1500
