"""Detector de escrita manuscrita por geometria de traço — handwriting-strokes/1.

## Por que não um modelo

O ambiente fixado do LENS NEXT (requirements.lock.txt) traz numpy, Pillow, pypdfium2, rapidocr e
onnxruntime. Não há OpenCV, scipy nem scikit-image, e não existe no projeto um modelo de detecção
de manuscrito cuja licença, origem e integridade tenham sido verificadas. Baixar pesos sem essa
verificação é proibido pelas regras do projeto. Portanto este detector é **heurístico e
provisório**: localiza candidatos a escrita manual para o roteador, e não decide nada sobre o
conteúdo.

## O que o método mede

Impressão e escrita manual diferem em regularidade geométrica, não em "quantidade de tinta".
Limiarização e densidade de pixels, sozinhas, não separam manuscrito de ruído, tabelas ou figuras.
São combinadas três medidas independentes, calculadas por faixa horizontal de texto:

1. `stroke_cv` — coeficiente de variação do comprimento das corridas horizontais de tinta. É um
   substituto da espessura do traço: tipos impressos têm espessura quase constante; a caneta varia
   com pressão e velocidade. Corridas longas demais (réguas, bordas de tabela) são descartadas.
2. `baseline_residual` — resíduo de um ajuste de reta por mínimos quadrados sobre a base da faixa,
   normalizado pela altura. Texto impresso assenta numa linha de base reta (inclusive quando a
   página está rotacionada, porque a reta ajustada acompanha a inclinação); a escrita manual
   oscila em torno dela.
3. `height_cv` — variação da altura dos grupos ao longo da faixa. A altura-x impressa é regular;
   a manual não.

O escore é a soma ponderada das três medidas normalizadas. Pesos, pontos de normalização e limiar
foram escolhidos por **inspeção** das medidas em amostras reais, não por otimização sobre um
conjunto rotulado: `confidence` é o escore, não uma probabilidade.

Separação observada (página A4 a 200 dpi; ver relatório da etapa 2):

* 10 páginas de texto impresso (duas famílias tipográficas, três corpos, rotação de 2° e ruído
  gaussiano até σ=35): maior escore **0,215**.
* 80 linhas manuscritas reais (corpus CC BY-NC-ND 4.0, usado apenas para medição local):
  **66 mensuráveis, todas acima de 0,40 e 65 acima de 0,50**; 14 sem faixa mensurável.

Daí o limiar **0,50**: margem de ~0,29 sobre o pior negativo observado, mantendo 98% das faixas
manuscritas mensuráveis. Não há taxa de erro conhecida fora dessas amostras.

## Limitações conhecidas (declaradas ao orquestrador)

- Não distingue manuscrito de fórmulas manuscritas, assinaturas, rabiscos ou desenhos a traço.
- Segmentação por projeção horizontal: supõe uma coluna, como `layout-lines/1`. Em duas colunas,
  uma faixa pode unir texto impresso e manuscrito e o escore fica intermediário.
- Sem calibração: o limiar não tem taxa de erro conhecida.
- Páginas muito densas (fotos, figuras de página inteira) são recusadas em vez de analisadas.
- **Fora do domínio: capturas de tela de interface.** Medido: a captura em
  `docs/referencias/interface-referencia-tatuai-ocr-v5.3.png` produz escore 0,78 — falso positivo.
  Barras de ferramentas e listas de widgets têm alturas e linhas de base irregulares como escrita
  manual. O método pressupõe páginas de documento.
- Texto cujas faixas fiquem abaixo de `MIN_BAND_HEIGHT` na imagem de trabalho não é medido (corpo
  de ~22 px numa página A4 a 200 dpi). O detector devolve `not_detected`, nunca um palpite.
- Cerca de **17%** das linhas manuscritas reais da amostra não produzem faixa mensurável (traço
  muito fino ou muito esparso). O resultado é `not_detected`: falha segura, não palpite.
- Custo medido numa página A4 a 200 dpi: ~155 ms e ~117 MB de pico, em CPU, sem modelo a carregar.
- Rotação acima de poucos graus desfaz a segmentação por projeção: resultado `not_detected`.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image

from .types import Detection, DetectedRegion

METHOD = "handwriting-strokes/1"

# --- parâmetros do método (declarados; ver docstring sobre a ausência de calibração) ---
WORK_MAX_SIDE = 1600          # lado máximo da imagem de trabalho: mantém linhas de corpo acima de MIN_BAND_HEIGHT
MIN_INK_FRACTION = 0.00005    # página sem tinta. Com binarização local, papel liso ou granulado
                              # devolve exatamente 0,000000; uma única linha curta já dá 0,00058,
                              # então o piso separa 'nada' de 'pouco', não 'pouco' de 'muito'.
MAX_INK_FRACTION = 0.35       # acima disto a imagem é densa demais para análise de traço
MIN_BAND_HEIGHT = 18          # abaixo disto o resíduo normalizado pela altura é dominado por ruído de 1 px
MAX_BAND_FILL = 0.50          # acima disto a faixa é elemento preenchido (barra, bloco), não escrita
SAUVOLA_K = 0.20              # sensibilidade da binarização local
SAUVOLA_R = 128.0             # dinâmica esperada do desvio padrão (8 bits)
MIN_BAND_WIDTH = 40           # largura mínima de uma faixa na imagem de trabalho
MIN_ROW_INK = 3               # pixels de tinta numa fileira para contá-la como parte de uma faixa
LINE_GAP_TOLERANCE = 8        # fileiras vazias toleradas dentro de uma faixa. Abaixo do espaço
                              # entre linhas impressas (~19 px na escala de trabalho) e acima dos
                              # vãos internos da escrita manual, medido por varredura de 3 a 20.
MAX_RUN_FRACTION = 0.25       # corrida maior que isto é régua/borda, não traço
MIN_RUNS = 25                 # corridas mínimas para que `stroke_cv` seja significativo
MIN_WINDOWS = 5               # janelas mínimas para ajustar a linha de base
STROKE_CV_RANGE = (0.45, 0.95)
BASELINE_RANGE = (0.040, 0.160)
HEIGHT_CV_RANGE = (0.18, 0.55)
WEIGHTS = {"stroke_cv": 0.40, "baseline_residual": 0.35, "height_cv": 0.25}
SCORE_THRESHOLD = 0.50

LIMITATIONS = (
    "Heurística provisória sem calibração: a confiança é um escore, não uma probabilidade.",
    "Não separa manuscrito de fórmulas manuscritas, assinaturas ou desenhos a traço.",
    "Segmentação por projeção horizontal: supõe uma coluna, como a reconstrução layout-lines/1.",
)


@dataclass(frozen=True)
class BandFeatures:
    """Medidas de uma faixa, em coordenadas da imagem de trabalho."""

    bbox: tuple[int, int, int, int]
    stroke_cv: float
    baseline_residual: float
    height_cv: float
    fill: float
    runs: int
    windows: int

    @property
    def score(self) -> float:
        return round(
            WEIGHTS["stroke_cv"] * _ramp(self.stroke_cv, *STROKE_CV_RANGE)
            + WEIGHTS["baseline_residual"] * _ramp(self.baseline_residual, *BASELINE_RANGE)
            + WEIGHTS["height_cv"] * _ramp(self.height_cv, *HEIGHT_CV_RANGE),
            4,
        )


def _ramp(value: float, low: float, high: float) -> float:
    """Normaliza linearmente para [0, 1] entre `low` e `high`."""

    if high <= low:
        return 0.0
    return float(min(1.0, max(0.0, (value - low) / (high - low))))


def _box_stats(img: np.ndarray, window: int) -> tuple[np.ndarray, np.ndarray]:
    """Média e desvio padrão numa janela deslizante, por imagens integrais."""

    height, width = img.shape
    pad = window // 2
    padded = np.pad(img.astype(np.float64), pad, mode="edge")
    integral = np.zeros((padded.shape[0] + 1, padded.shape[1] + 1), dtype=np.float64)
    integral[1:, 1:] = padded.cumsum(0).cumsum(1)
    integral2 = np.zeros_like(integral)
    integral2[1:, 1:] = (padded * padded).cumsum(0).cumsum(1)
    rows = np.arange(height)[:, None]
    cols = np.arange(width)[None, :]
    bottom, right = rows + window, cols + window
    area = float(window * window)
    total = integral[bottom, right] - integral[rows, right] - integral[bottom, cols] + integral[rows, cols]
    total2 = integral2[bottom, right] - integral2[rows, right] - integral2[bottom, cols] + integral2[rows, cols]
    mean = total / area
    variance = np.maximum(total2 / area - mean * mean, 0.0)
    return mean, np.sqrt(variance)


def _sauvola(arr: np.ndarray) -> np.ndarray:
    """Binarização local de Sauvola.

    Um limiar global (Otsu) falha quando a página mistura fundos ou contrastes diferentes — por
    exemplo um formulário impresso em preto preenchido a caneta mais clara: o limiar global cai
    entre o preto e o papel, e a caneta some junto com o fundo. Sauvola decide pixel a pixel a
    partir da média e do desvio padrão da vizinhança, que é o caso de uso do LENS NEXT.
    """

    # A janela precisa cobrir alguns traços: ~1/20 do lado maior, nunca menos de 25 px.
    # Usar o lado menor subdimensiona a janela em recortes de linha, onde a altura é pequena.
    window = max(25, (max(arr.shape) // 20) | 1)
    mean, std = _box_stats(arr, window)
    threshold = mean * (1.0 + SAUVOLA_K * (std / SAUVOLA_R - 1.0))
    return arr < threshold


def _otsu(arr: np.ndarray) -> int:
    """Limiar de Otsu: usado apenas quando a imagem é pequena demais para a janela local."""

    hist = np.bincount(arr.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    if total == 0:
        return 128
    omega = np.cumsum(hist) / total
    mu = np.cumsum(hist * np.arange(256)) / total
    mu_t = mu[-1]
    denom = omega * (1.0 - omega)
    with np.errstate(divide="ignore", invalid="ignore"):
        sigma_b = np.where(denom > 1e-12, (mu_t * omega - mu) ** 2 / denom, 0.0)
    return int(np.argmax(sigma_b))


def ink_mask(image: Image.Image) -> tuple[np.ndarray, float]:
    """Máscara booleana de tinta na imagem de trabalho, e a escala aplicada à original."""

    gray = image.convert("L")
    longest = max(gray.width, gray.height)
    scale = 1.0 if longest <= WORK_MAX_SIDE else WORK_MAX_SIDE / longest
    if scale < 1.0:
        gray = gray.resize((max(1, round(gray.width * scale)), max(1, round(gray.height * scale))),
                           Image.LANCZOS)
    arr = np.asarray(gray, dtype=np.uint8)
    if min(arr.shape) < 32:
        mask = arr <= _otsu(arr)
    else:
        mask = _sauvola(arr)
    if mask.mean() > 0.5:  # tinta clara sobre fundo escuro
        mask = ~mask
    return _despeckle(mask), scale


def _despeckle(mask: np.ndarray) -> np.ndarray:
    """Remove pixels de tinta isolados.

    A binarização local realça ruído de digitalização em pixels soltos, que inflam a variação das
    corridas e produziriam falso positivo em página impressa ruidosa. Um pixel de tinta só
    permanece se tiver ao menos dois vizinhos de tinta entre os oito adjacentes.
    """

    padded = np.pad(mask, 1, mode="constant", constant_values=False).astype(np.uint8)
    neighbours = (
        padded[:-2, :-2] + padded[:-2, 1:-1] + padded[:-2, 2:]
        + padded[1:-1, :-2] + padded[1:-1, 2:]
        + padded[2:, :-2] + padded[2:, 1:-1] + padded[2:, 2:]
    )
    return mask & (neighbours >= 2)


def _horizontal_runs(mask: np.ndarray) -> np.ndarray:
    """Comprimento de cada corrida horizontal de tinta, sem unir corridas de linhas vizinhas."""

    padded = np.zeros((mask.shape[0], mask.shape[1] + 1), dtype=bool)
    padded[:, : mask.shape[1]] = mask
    flat = np.concatenate(([False], padded.ravel(), [False]))
    diff = np.diff(flat.astype(np.int8))
    starts = np.flatnonzero(diff == 1)
    ends = np.flatnonzero(diff == -1)
    return ends - starts


def _bands(mask: np.ndarray) -> list[tuple[int, int]]:
    """Faixas horizontais com tinta, separadas por intervalos verticais."""

    counts = mask.sum(axis=1)
    # Limiar absoluto, não proporcional à largura: numa página larga, uma linha fina tem poucas
    # dezenas de pixels de tinta por fileira, e um limiar proporcional a apagaria por completo.
    # O despeckle já removeu pixels soltos, então MIN_ROW_INK pixels numa fileira são sinal.
    active = counts >= MIN_ROW_INK
    tolerance = LINE_GAP_TOLERANCE
    bands: list[tuple[int, int]] = []
    start: int | None = None
    gap = 0
    for y, on in enumerate(active):
        if on:
            if start is None:
                start = y
            gap = 0
        elif start is not None:
            gap += 1
            if gap > tolerance:
                bands.append((start, y - gap + 1))
                start = None
                gap = 0
    if start is not None:
        bands.append((start, len(active)))
    return [(a, b) for a, b in bands if b - a >= MIN_BAND_HEIGHT]


def band_features(mask: np.ndarray, y0: int, y1: int) -> BandFeatures | None:
    """Mede uma faixa. Devolve None quando não há evidência suficiente para medir."""

    band = mask[y0:y1]
    columns = np.flatnonzero(band.any(axis=0))
    if columns.size == 0:
        return None
    x0, x1 = int(columns[0]), int(columns[-1]) + 1
    sub = band[:, x0:x1]
    height, width = sub.shape
    if width < MIN_BAND_WIDTH:
        return None
    fill = float(sub.mean())
    if fill > MAX_BAND_FILL:
        # Caixa majoritariamente preenchida: barra, bloco de cor ou figura. Não é escrita.
        return None

    runs = _horizontal_runs(sub)
    runs = runs[runs <= max(2.0, MAX_RUN_FRACTION * width)]
    if runs.size < MIN_RUNS:
        return None
    mean_run = float(runs.mean())
    if mean_run <= 0:
        return None
    stroke_cv = float(runs.std() / mean_run)

    window = max(8, height)
    bottoms: list[float] = []
    heights: list[float] = []
    centers: list[float] = []
    for start in range(0, width - window + 1, window):
        chunk = sub[:, start:start + window]
        rows = np.flatnonzero(chunk.any(axis=1))
        if rows.size == 0:
            continue
        bottoms.append(float(rows[-1]))
        heights.append(float(rows[-1] - rows[0] + 1))
        centers.append(start + window / 2)
    if len(bottoms) < MIN_WINDOWS:
        return None

    slope, intercept = np.polyfit(np.asarray(centers), np.asarray(bottoms), 1)
    residual = np.asarray(bottoms) - (slope * np.asarray(centers) + intercept)
    baseline_residual = float(residual.std() / height)
    mean_height = float(np.mean(heights))
    height_cv = float(np.std(heights) / mean_height) if mean_height > 0 else 0.0

    return BandFeatures(bbox=(x0, y0, x1, y1), stroke_cv=round(stroke_cv, 4),
                        baseline_residual=round(baseline_residual, 4), height_cv=round(height_cv, 4),
                        fill=round(fill, 4), runs=int(runs.size), windows=len(bottoms))


def analyse(image: Image.Image) -> tuple[list[BandFeatures], float, float]:
    """Mede todas as faixas da página. Devolve (faixas, escala, fração de tinta)."""

    mask, scale = ink_mask(image)
    fraction = float(mask.mean())
    if not (MIN_INK_FRACTION <= fraction <= MAX_INK_FRACTION):
        return [], scale, fraction
    features = [f for band in _bands(mask) if (f := band_features(mask, *band)) is not None]
    return features, scale, fraction


def detect(page_index: int, image: Image.Image) -> Detection:
    """Contrato `DetectFn`: examina uma página e devolve regiões candidatas a manuscrito."""

    features, scale, fraction = analyse(image)
    if not features:
        if fraction < MIN_INK_FRACTION:
            detail = f"Página praticamente sem tinta ({fraction:.4f} da área); nada a analisar."
        elif fraction > MAX_INK_FRACTION:
            detail = (f"Densidade de tinta de {fraction:.2f} da área: compatível com imagem ou figura, "
                      f"não com escrita. A análise de traço não se aplica.")
        else:
            detail = "Nenhuma faixa de texto com evidência suficiente para medir a geometria do traço."
        return Detection(status="not_detected", detail=detail, limitations=LIMITATIONS, method=METHOD)

    regions: list[DetectedRegion] = []
    best = 0.0
    for feature in features:
        score = feature.score
        best = max(best, score)
        if score < SCORE_THRESHOLD:
            continue
        x0, y0, x1, y1 = feature.bbox
        regions.append(DetectedRegion(
            page_index=page_index,
            bbox=(x0 / scale, y0 / scale, x1 / scale, y1 / scale),
            confidence=score,
            evidence=(f"{METHOD}: variação do traço {feature.stroke_cv:.2f}, "
                      f"resíduo da linha de base {feature.baseline_residual:.3f}, "
                      f"variação de altura {feature.height_cv:.2f} "
                      f"({feature.runs} corridas, {feature.windows} janelas); "
                      f"escore {score:.2f} ≥ limiar {SCORE_THRESHOLD}."),
        ))

    if not regions:
        return Detection(
            status="not_detected", method=METHOD, limitations=LIMITATIONS,
            detail=(f"{len(features)} faixa(s) medida(s); maior escore {best:.2f}, abaixo do limiar "
                    f"{SCORE_THRESHOLD}. Geometria compatível com texto impresso."))
    return Detection(
        status="detected", method=METHOD, limitations=LIMITATIONS,
        regions=tuple(regions), confidence=max(r.confidence or 0.0 for r in regions),
        detail=(f"{len(regions)} de {len(features)} faixa(s) com geometria de traço irregular "
                f"(escore ≥ {SCORE_THRESHOLD})."))


__all__ = ["BandFeatures", "LIMITATIONS", "METHOD", "SCORE_THRESHOLD", "analyse", "band_features",
           "detect", "ink_mask"]
