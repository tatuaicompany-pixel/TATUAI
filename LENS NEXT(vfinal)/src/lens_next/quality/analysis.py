"""Análise visual objetiva da página.

Medidas (calculadas em escala de cinza, após reduzir o lado maior a no máximo 1600 px):
- brightness_mean: média da luminância (0–255).
- contrast_std: desvio-padrão da luminância (0–255).
- sharpness_laplacian_var: variância da resposta ao Laplaciano 3×3 (maior = mais nítido).

`level` é uma classificação heurística com limiares NÃO calibrados (quality-heuristic/1). Ela orienta o
usuário, mas não prevê CER/WER. A calibração depende de benchmark do LAB (ver docs/ARQUITETURA.md).
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from ..contracts import QualityReport

QUALITY_METHOD = "quality-heuristic/1 (limiares não calibrados)"
_ANALYSIS_MAX_SIDE = 1600


def _grayscale(image: Image.Image) -> np.ndarray:
    gray = image.convert("L")
    longest = max(gray.size)
    if longest > _ANALYSIS_MAX_SIDE:
        scale = _ANALYSIS_MAX_SIDE / longest
        gray = gray.resize((max(1, round(gray.width * scale)), max(1, round(gray.height * scale))), Image.Resampling.BILINEAR)
    return np.asarray(gray, dtype=np.float32)


def _laplacian_variance(gray: np.ndarray) -> float:
    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return 0.0
    center = gray[1:-1, 1:-1]
    lap = gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:] - 4.0 * center
    return float(lap.var())


def analyze_quality(image: Image.Image) -> QualityReport:
    gray = _grayscale(image)
    brightness = float(gray.mean())
    contrast = float(gray.std())
    sharpness = _laplacian_variance(gray)
    megapixels = image.width * image.height / 1_000_000
    notes: list[str] = []
    poor = False
    fair = False
    if sharpness < 40:
        poor = True
        notes.append("Imagem possivelmente desfocada (baixa resposta de bordas).")
    elif sharpness < 120:
        fair = True
        notes.append("Nitidez moderada.")
    if contrast < 20:
        poor = True
        notes.append("Contraste muito baixo.")
    elif contrast < 35:
        fair = True
        notes.append("Contraste reduzido.")
    if brightness < 60:
        fair = True
        notes.append("Imagem escura.")
    if megapixels < 0.3:
        poor = True
        notes.append("Resolução baixa para leitura confiável.")
    level = "poor" if poor else "fair" if fair else "good"
    return QualityReport(
        width_px=image.width,
        height_px=image.height,
        megapixels=round(megapixels, 3),
        brightness_mean=round(brightness, 2),
        contrast_std=round(contrast, 2),
        sharpness_laplacian_var=round(sharpness, 2),
        level=level,
        level_method=QUALITY_METHOD,
        notes=notes,
    )
