"""Gera a logo TATU'AI azul com transparência real a partir da imagem oficial (ADR-0009).

Método (sem redesenho): cada pixel é projetado no eixo cor-de-fundo → cor-do-símbolo da imagem
original; a projeção vira o canal alfa (preserva contornos e antialiasing) e a cor passa a ser
#1597E5 em todos os pixels. Fundo ciano e preenchimento branco deixam de existir; detalhes internos
(olho, focinho) que mostravam o fundo tornam-se transparentes, como no desenho original.

Uso: python tools/process_logo.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "branding" / "source" / "tatuai-logo-original.png"
OUT_BRAND = ROOT / "frontend" / "assets" / "brand"
OUT_ICON = ROOT / "launcher" / "lens-next.ico"
BLUE = (0x15, 0x97, 0xE5)
LOW, HIGH = 0.06, 0.94  # zona morta contra ruído de compressão nos extremos


def extract_alpha(rgb: np.ndarray) -> tuple[np.ndarray, dict]:
    pixels = rgb.reshape(-1, 3).astype(np.float64)
    corners = np.array([rgb[0, 0], rgb[0, -1], rgb[-1, 0], rgb[-1, -1]], dtype=np.float64)
    background = np.median(corners, axis=0)
    luminance = pixels.mean(axis=1)
    foreground = np.median(pixels[luminance > np.percentile(luminance, 97)], axis=0)
    axis = foreground - background
    t = ((pixels - background) @ axis) / (axis @ axis)
    t = np.clip((t - LOW) / (HIGH - LOW), 0.0, 1.0)
    alpha = (t * 255.0).round().astype(np.uint8).reshape(rgb.shape[:2])
    return alpha, {"background_rgb": background.tolist(), "symbol_rgb": foreground.tolist()}


def build() -> dict:
    rgb = np.asarray(Image.open(SOURCE).convert("RGB"))
    alpha, colors = extract_alpha(rgb)
    ys, xs = np.nonzero(alpha)
    top, bottom, left, right = ys.min(), ys.max(), xs.min(), xs.max()
    side = max(bottom - top, right - left) + 1
    pad = round(side * 0.04)
    canvas = side + 2 * pad
    master = np.zeros((canvas, canvas, 4), dtype=np.uint8)
    master[..., :3] = BLUE
    oy = pad + (side - (bottom - top + 1)) // 2
    ox = pad + (side - (right - left + 1)) // 2
    master[oy:oy + bottom - top + 1, ox:ox + right - left + 1, 3] = alpha[top:bottom + 1, left:right + 1]
    image = Image.fromarray(master, "RGBA")

    OUT_BRAND.mkdir(parents=True, exist_ok=True)
    image.save(OUT_BRAND / "tatuai-symbol.png", optimize=True)
    outputs = ["tatuai-symbol.png"]
    for size in (32, 64, 128, 256):
        image.resize((size, size), Image.Resampling.LANCZOS).save(OUT_BRAND / f"tatuai-symbol-{size}.png", optimize=True)
        outputs.append(f"tatuai-symbol-{size}.png")
    image.save(OUT_ICON, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

    report = {"source": SOURCE.relative_to(ROOT).as_posix(), "master_size": int(canvas), "symbol_color": "#1597E5",
              "outputs": outputs + [OUT_ICON.relative_to(ROOT).as_posix()], **colors}
    (OUT_BRAND / "logo-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
