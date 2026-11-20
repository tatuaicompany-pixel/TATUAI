"""Cartão de métricas no canto da tela (latência e precisão estimada)."""

from PIL import Image

from tatuai_launcher import draw_metrics_chip, fmt_percent, fmt_seconds


def test_fmt_seconds_uses_decimal_comma():
    assert fmt_seconds(2430.0) == "2,4 s"
    assert fmt_seconds(85) == "85 ms"
    assert fmt_seconds(None) == "—"


def test_fmt_percent_accepts_fraction_or_percent():
    assert fmt_percent(0.97) == "97%"
    assert fmt_percent(99.87) == "100%"
    assert fmt_percent(None) == "—"


def test_chip_is_drawn_in_the_top_right_corner_without_resizing():
    img = Image.new("RGB", (640, 360), (0, 0, 0))
    out = draw_metrics_chip(img, "Métricas da leitura", [("Latência (última)", "2,4 s"), ("Leituras", "3")])
    assert out.size == img.size and out.mode == "RGB"
    # Canto superior direito ficou claro (cartão branco translúcido); o canto esquerdo continua preto.
    assert sum(out.getpixel((600, 30))) > 600
    assert out.getpixel((20, 30)) == (0, 0, 0)
