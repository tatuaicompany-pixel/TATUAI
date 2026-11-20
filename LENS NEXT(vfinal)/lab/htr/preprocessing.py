"""Variantes de pré-processamento para experimentação com manuscrito (Fase 5).

Regras do protocolo honradas aqui:

* A **imagem original é sempre a primeira referência**: `original` é uma variante como as outras e
  nenhum filtro é obrigatório antes dela.
* Cada variante é pura: recebe e devolve uma imagem nova, nunca altera a recebida.
* Cada variante declara o seu **efeito geométrico** (escala e deslocamento), para que uma coordenada
  obtida na variante possa voltar ao sistema da imagem original.
* Nenhuma variante é escolhida por aparência. A escolha depende de CER/WER medidos — e, antes
  disso, do indicador de preservação de detalhe abaixo, que mede o que o filtro **destrói**.

`diacritic_survival` conta as componentes de tinta pequenas (pingos de i, acentos, cedilhas,
vírgulas) que sobrevivem ao filtro, comparadas com a binarização da imagem original. É um indicador
de dano, não de qualidade: um filtro que elimina acentos está destruindo informação do manuscrito.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
from PIL import Image, ImageOps

PREPROCESSING_VERSION = "htr-prep/1"


@dataclass(frozen=True)
class Geometry:
    """Efeito geométrico da variante sobre a imagem original."""

    scale_x: float = 1.0
    scale_y: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0
    rotation_deg: float = 0.0

    def to_original(self, x: float, y: float) -> tuple[float, float]:
        return ((x - self.offset_x) / self.scale_x, (y - self.offset_y) / self.scale_y)


@dataclass
class Variant:
    name: str
    image: Image.Image
    geometry: Geometry
    notes: str = ""


def _to_rgb(image: Image.Image) -> Image.Image:
    """RGBA sobre fundo branco; tons de cinza e paleta viram RGB. Sem perder contraste."""

    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        base = Image.new("RGB", image.size, (255, 255, 255))
        rgba = image.convert("RGBA")
        base.paste(rgba, mask=rgba.split()[-1])
        return base
    return image.convert("RGB")


def original(image: Image.Image) -> Variant:
    return Variant("original", _to_rgb(image), Geometry(),
                   "RGBA composta sobre branco; nenhum filtro aplicado")


def grayscale(image: Image.Image) -> Variant:
    return Variant("grayscale", _to_rgb(image).convert("L").convert("RGB"), Geometry(),
                   "luminância; descarta cor, preserva traço")


def autocontrast(image: Image.Image) -> Variant:
    base = _to_rgb(image).convert("L")
    return Variant("autocontrast", ImageOps.autocontrast(base, cutoff=1).convert("RGB"), Geometry(),
                   "estica o histograma cortando 1% nas pontas")


def clahe(image: Image.Image, tiles: int = 8, clip: float = 2.0) -> Variant:
    """Equalização adaptativa por blocos, com interpolação bilinear entre eles."""

    base = np.asarray(_to_rgb(image).convert("L"), dtype=np.uint8)
    altura, largura = base.shape
    passo_y, passo_x = max(1, altura // tiles), max(1, largura // tiles)
    mapas = np.zeros((tiles, tiles, 256), dtype=np.float32)
    for i in range(tiles):
        for j in range(tiles):
            bloco = base[i * passo_y:(i + 1) * passo_y or None, j * passo_x:(j + 1) * passo_x or None]
            histograma = np.bincount(bloco.ravel(), minlength=256).astype(np.float32)
            limite = clip * histograma.sum() / 256.0
            excesso = np.maximum(histograma - limite, 0).sum()
            histograma = np.minimum(histograma, limite) + excesso / 256.0
            acumulado = histograma.cumsum()
            mapas[i, j] = 255.0 * acumulado / max(acumulado[-1], 1e-6)
    ys = np.clip((np.arange(altura) / passo_y - 0.5), 0, tiles - 1)
    xs = np.clip((np.arange(largura) / passo_x - 0.5), 0, tiles - 1)
    i0, j0 = np.floor(ys).astype(int), np.floor(xs).astype(int)
    i1, j1 = np.minimum(i0 + 1, tiles - 1), np.minimum(j0 + 1, tiles - 1)
    wy, wx = (ys - i0)[:, None], (xs - j0)[None, :]
    valores = base
    saida = (
        mapas[i0[:, None], j0[None, :], valores] * (1 - wy) * (1 - wx)
        + mapas[i1[:, None], j0[None, :], valores] * wy * (1 - wx)
        + mapas[i0[:, None], j1[None, :], valores] * (1 - wy) * wx
        + mapas[i1[:, None], j1[None, :], valores] * wy * wx
    )
    imagem = Image.fromarray(np.clip(saida, 0, 255).astype(np.uint8)).convert("RGB")
    return Variant("clahe", imagem, Geometry(), f"CLAHE {tiles}×{tiles}, clip {clip}")


def sauvola(image: Image.Image) -> Variant:
    """Binarização local — a mesma família usada pelo detector `handwriting-strokes/1`."""

    import sys
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[2] / "src"
    if str(raiz) not in sys.path:
        sys.path.insert(0, str(raiz))
    from lens_next.detection import handwriting as hw

    base = _to_rgb(image)
    mascara, escala = hw.ink_mask(base)
    tinta = Image.fromarray(np.where(mascara, 0, 255).astype(np.uint8)).convert("RGB")
    if escala < 1.0:
        tinta = tinta.resize(base.size, Image.NEAREST)
    return Variant("sauvola", tinta, Geometry(),
                   "binarização local reaproveitada do detector; pode engrossar traço fino")


def otsu(image: Image.Image) -> Variant:
    """Binarização global de Otsu — contraponto direto à local (Sauvola)."""

    base = np.asarray(_to_rgb(image).convert("L"), dtype=np.uint8)
    histograma = np.bincount(base.ravel(), minlength=256).astype(np.float64)
    total = histograma.sum()
    omega = np.cumsum(histograma) / total
    mu = np.cumsum(histograma * np.arange(256)) / total
    denominador = omega * (1.0 - omega)
    with np.errstate(divide="ignore", invalid="ignore"):
        variancia = np.where(denominador > 1e-12, (mu[-1] * omega - mu) ** 2 / denominador, 0.0)
    limiar = int(np.argmax(variancia))
    binaria = np.where(base <= limiar, 0, 255).astype(np.uint8)
    return Variant("otsu", Image.fromarray(binaria).convert("RGB"), Geometry(),
                   f"limiar global de Otsu = {limiar}; falha quando o fundo não é uniforme")


def upscale(image: Image.Image, factor: int = 2) -> Variant:
    base = _to_rgb(image)
    ampliada = base.resize((base.width * factor, base.height * factor), Image.LANCZOS)
    return Variant(f"upscale{factor}x", ampliada, Geometry(scale_x=factor, scale_y=factor),
                   "Lanczos — cria pixels, não recupera informação perdida")


VARIANTS: dict[str, Callable[[Image.Image], Variant]] = {
    "original": original,
    "grayscale": grayscale,
    "autocontrast": autocontrast,
    "clahe": clahe,
    "sauvola": sauvola,
    "otsu": otsu,
    "upscale2x": lambda image: upscale(image, 2),
}


# ------------------------------------------------------ indicador de preservação de detalhe

def _ink_components(image: Image.Image, max_side: int = 1600) -> tuple[np.ndarray, int]:
    import sys
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[2] / "src"
    if str(raiz) not in sys.path:
        sys.path.insert(0, str(raiz))
    from lens_next.detection import handwriting as hw

    mascara, _ = hw.ink_mask(image)
    return mascara, int(mascara.sum())


def small_component_count(image: Image.Image, max_area: int = 60) -> int:
    """Componentes de tinta pequenas (acentos, pingos, vírgulas) por rotulagem 4-conexa."""

    mascara, _ = _ink_components(image)
    altura, largura = mascara.shape
    rotulos = np.zeros((altura, largura), dtype=np.int32)
    proximo = 0
    areas: list[int] = []
    pilha: list[tuple[int, int]] = []
    for y in range(altura):
        linha = mascara[y]
        for x in np.flatnonzero(linha):
            if rotulos[y, x]:
                continue
            proximo += 1
            area = 0
            pilha.append((y, int(x)))
            rotulos[y, x] = proximo
            while pilha:
                cy, cx = pilha.pop()
                area += 1
                if area > max_area:
                    continue  # grande demais para ser diacrítico; continua só para marcar
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < altura and 0 <= nx < largura and mascara[ny, nx] and not rotulos[ny, nx]:
                        rotulos[ny, nx] = proximo
                        pilha.append((ny, nx))
            areas.append(area)
    return sum(1 for area in areas if 2 <= area <= max_area)


def diacritic_survival(original_image: Image.Image, processed: Image.Image) -> float | None:
    """Fração das componentes pequenas da original que ainda existem na variante.

    Abaixo de 1,0 o filtro apagou detalhe; acima de 1,0 criou fragmento (ruído ou traço partido).
    Não é medida de qualidade de reconhecimento — é medida de dano.
    """

    antes = small_component_count(original_image)
    if antes == 0:
        return None
    return small_component_count(processed) / antes


__all__ = ["Geometry", "PREPROCESSING_VERSION", "VARIANTS", "Variant", "autocontrast", "clahe",
           "diacritic_survival", "grayscale", "original", "otsu", "sauvola", "small_component_count",
           "upscale"]
