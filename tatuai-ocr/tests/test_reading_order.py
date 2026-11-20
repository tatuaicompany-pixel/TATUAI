from __future__ import annotations

from ocr_engine.core.models import OCRDetection
from ocr_engine.postprocessing.reconstruction import TextReconstructor


def box(x: float, y: float, width: float = 120.0, height: float = 30.0):
    return [[x, y], [x + width, y], [x + width, y + height], [x, y + height]]


def det(text: str, x: float, y: float, **kwargs) -> OCRDetection:
    return OCRDetection(text=text, confidence=0.9, bbox=box(x, y, **kwargs))


def test_three_lines_are_ordered_by_y_even_when_detections_arrive_shuffled():
    detections = [
        det("linha 3", 40, 200),
        det("linha 1", 40, 40),
        det("linha 2", 40, 120),
    ]
    assert TextReconstructor.reconstruct_from_detections(detections) == "linha 1\nlinha 2\nlinha 3"


def test_same_line_is_ordered_left_to_right():
    detections = [
        det("MUNDO", 300, 40),
        det("OLA", 40, 40),
    ]
    assert TextReconstructor.reconstruct_from_detections(detections) == "OLA MUNDO"


def test_two_columns_group_per_line_not_per_column():
    detections = [
        det("Produto", 40, 40),
        det("Valor", 400, 44),
        det("Cafe", 40, 130),
        det("12,00", 400, 132),
        det("Total", 40, 220),
        det("12,00", 400, 224),
    ]
    reconstructed = TextReconstructor.reconstruct_from_detections(detections)
    assert reconstructed.splitlines() == ["Produto Valor", "Cafe 12,00", "Total 12,00"]


def test_receipt_like_layout_keeps_currency_column_after_label():
    detections = [
        det("MERCADO TATUAI", 60, 30, width=260),
        det("SUBTOTAL", 40, 140),
        det("$ 42,90", 380, 142, width=100),
        det("TOTAL", 40, 230),
        det("$ 45,00", 380, 232, width=100),
    ]
    lines = TextReconstructor.reconstruct_from_detections(detections).splitlines()
    assert lines[0] == "MERCADO TATUAI"
    assert lines[1] == "SUBTOTAL $ 42,90"
    assert lines[2] == "TOTAL $ 45,00"


def test_single_detection_and_empty_input():
    assert TextReconstructor.reconstruct_from_detections([]) == ""
    assert TextReconstructor.reconstruct_from_detections([det(" apenas ", 10, 10)]) == "apenas"
