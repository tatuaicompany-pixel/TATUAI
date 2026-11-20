"""Adaptadores de motor para o benchmark HTR (Fases 3, 6 e 7).

Um adaptador recebe uma imagem já pré-processada e devolve texto bruto, latência e, quando o motor
oferecer uma medida real, confiança. Nenhum adaptador corrige, completa ou reescreve o que o motor
devolveu: o texto bruto é o que vai para a métrica.

`PpOcrCurrent` é a **baseline oficial** `BASELINE_PP_OCR_CURRENT`: chama exatamente o motor que a
aplicação usa hoje (`RapidOcrEngine`, PP-OCRv6 small em ONNX Runtime), sem alterar configuração.
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from PIL import Image

ENGINES_VERSION = "htr-engines/1"

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


@dataclass
class Recognition:
    text: str
    latency_ms: float
    line_count: int
    confidence: float | None = None
    error: str | None = None
    lines: list[tuple[str, float | None, tuple[float, float, float, float]]] = field(default_factory=list)


class EngineAdapter(Protocol):
    id: str
    name: str

    def version(self) -> str: ...
    def available(self) -> tuple[bool, str]: ...
    def load(self) -> None: ...
    def unload(self) -> None: ...
    def recognize(self, image: Image.Image) -> Recognition: ...


class PpOcrCurrent:
    """BASELINE_PP_OCR_CURRENT — o motor da aplicação, sem modificação."""

    id = "ppocr-current"
    name = "PP-OCRv6 small · RapidOCR (motor atual da aplicação)"
    runtime = "onnxruntime"
    strategy = "page"
    input_kind = "page"

    def __init__(self) -> None:
        self._engine = None

    def _instance(self):
        if self._engine is None:
            from lens_next.recognition.engines.rapidocr_engine import RapidOcrEngine

            self._engine = RapidOcrEngine()
        return self._engine

    def version(self) -> str:
        try:
            return self._instance().info.version
        except Exception as exc:
            return f"indisponível: {type(exc).__name__}"

    def available(self) -> tuple[bool, str]:
        try:
            return self._instance().installed()
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"

    def load(self) -> None:
        self._instance().load("cpu")

    def unload(self) -> None:
        if self._engine is not None:
            self._engine.unload()

    def recognize(self, image: Image.Image) -> Recognition:
        motor = self._instance()
        inicio = time.perf_counter()
        try:
            brutas = motor.recognize(image)
        except Exception as exc:
            return Recognition("", (time.perf_counter() - inicio) * 1000, 0,
                               error=f"{type(exc).__name__}: {exc}")
        latencia = (time.perf_counter() - inicio) * 1000

        # Ordem de leitura: a mesma reconstrução da aplicação, para não medir um pipeline diferente.
        from lens_next.layout import order_page

        ordenada = order_page(brutas, 0, 0.80)
        linhas = [(linha.text, linha.confidence, linha.bbox) for linha in ordenada.lines]
        confiancas = [c for _, c, _ in linhas if c is not None]
        texto = "\n".join(bloco.text for bloco in ordenada.blocks)
        return Recognition(
            text=texto, latency_ms=round(latencia, 1), line_count=len(linhas),
            confidence=round(sum(confiancas) / len(confiancas), 4) if confiancas else None,
            lines=linhas,
        )


class LineCrops:
    """Envelope: segmenta linhas e reconhece recorte a recorte (comparação da Fase 6).

    Serve para separar erro de segmentação de erro de reconhecimento: se o mesmo motor melhora ao
    receber linhas isoladas, o problema estava na detecção sobre a página inteira.
    """

    def __init__(self, inner: EngineAdapter, *, margin: int = 6):
        self._inner = inner
        self._margin = margin
        self.id = f"{inner.id}+linecrops"
        self.name = f"{inner.name} — por linhas segmentadas"
        self.strategy = "linecrops"
        self.runtime = getattr(inner, "runtime", "desconhecido")
        self.input_kind = getattr(inner, "input_kind", "page")

    def version(self) -> str:
        return f"{self._inner.version()} · segmentação handwriting-strokes/1"

    def available(self) -> tuple[bool, str]:
        return self._inner.available()

    def load(self) -> None:
        self._inner.load()

    def unload(self) -> None:
        self._inner.unload()

    def _bands(self, image: Image.Image) -> list[tuple[int, int, int, int]]:
        from lens_next.detection import handwriting as hw

        mascara, escala = hw.ink_mask(image)
        import numpy as np

        caixas = []
        for y0, y1 in hw._bands(mascara):
            colunas = np.flatnonzero(mascara[y0:y1].any(axis=0))
            if colunas.size == 0:
                continue
            x0, x1 = int(colunas[0]), int(colunas[-1]) + 1
            caixas.append((int(x0 / escala), int(y0 / escala), int(x1 / escala), int(y1 / escala)))
        return caixas

    def recognize(self, image: Image.Image) -> Recognition:
        inicio = time.perf_counter()
        caixas = self._bands(image)
        if not caixas:
            return Recognition("", (time.perf_counter() - inicio) * 1000, 0,
                               error="nenhuma faixa de texto segmentada")
        partes: list[str] = []
        linhas: list[tuple[str, float | None, tuple[float, float, float, float]]] = []
        confiancas: list[float] = []
        falhas = 0
        for x0, y0, x1, y1 in caixas:
            recorte = image.crop((max(0, x0 - self._margin), max(0, y0 - self._margin),
                                  min(image.width, x1 + self._margin),
                                  min(image.height, y1 + self._margin)))
            resultado = self._inner.recognize(recorte)
            if resultado.error:
                falhas += 1
                continue
            if resultado.text.strip():
                partes.append(resultado.text.replace("\n", " ").strip())
            if resultado.confidence is not None:
                confiancas.append(resultado.confidence)
            linhas.append((resultado.text, resultado.confidence, (float(x0), float(y0), float(x1), float(y1))))
        return Recognition(
            text="\n".join(partes), latency_ms=round((time.perf_counter() - inicio) * 1000, 1),
            line_count=len(caixas),
            confidence=round(sum(confiancas) / len(confiancas), 4) if confiancas else None,
            error=f"{falhas} de {len(caixas)} recortes falharam" if falhas else None,
            lines=linhas,
        )


class NullEngine:
    """Não é reconhecedor. Devolve texto vazio para exercitar o arnês ponta a ponta.

    Existe para provar que o benchmark mede o que diz medir: com hipótese vazia o CER tem de ser
    exatamente 1,0 em toda amostra com referência. Jamais deve aparecer como candidato.
    """

    id = "null"
    name = "motor nulo (teste de encanamento — não reconhece nada)"
    runtime = "nenhum"
    strategy = "page"
    input_kind = "page"

    def version(self) -> str:
        return ENGINES_VERSION

    def available(self) -> tuple[bool, str]:
        return True, "dublê de encanamento"

    def load(self) -> None:
        return None

    def unload(self) -> None:
        return None

    def recognize(self, image: Image.Image) -> Recognition:
        return Recognition("", 0.0, 0)


def build(engine_id: str) -> EngineAdapter:
    if engine_id == "ppocr-current":
        return PpOcrCurrent()
    if engine_id == "null":
        return NullEngine()
    if engine_id.endswith("+linecrops"):
        return LineCrops(build(engine_id[: -len("+linecrops")]))
    import paddle_engines

    if engine_id in paddle_engines.catalog():
        return paddle_engines.build(engine_id)
    raise ValueError(f"motor desconhecido: {engine_id}")


def available_engines() -> tuple[str, ...]:
    import paddle_engines

    base = ("ppocr-current", "null", *paddle_engines.catalog())
    return base + tuple(f"{e}+linecrops" for e in base if e != "null")


# Lista estática para não importar o catálogo Paddle durante a inicialização do módulo (evita ciclo
# de importação). `available_engines()` continua sendo a fonte dinâmica.
AVAILABLE_ENGINES = (
    "ppocr-current", "ppocr-current+linecrops", "null",
    "ppocr-v5-server", "ppocr-v5-server+linecrops",
    "ppocr-v5-mobile", "ppocr-v5-mobile+linecrops",
    "ppocr-v5-latin-mobile", "ppocr-v5-latin-mobile+linecrops",
    "ppocr-v6-medium", "ppocr-v6-medium+linecrops",
    "ppocr-v6-small", "ppocr-v6-small+linecrops",
    "ppocr-v5-server-rec-only", "ppocr-v5-server-rec-only+linecrops",
    "ppocr-v5-mobile-rec-only", "ppocr-v5-mobile-rec-only+linecrops",
    "ppocr-v5-latin-rec-only", "ppocr-v5-latin-rec-only+linecrops",
    "ppocr-v6-medium-rec-only", "ppocr-v6-medium-rec-only+linecrops",
    "ppocr-v6-small-rec-only", "ppocr-v6-small-rec-only+linecrops",
    "ppocr-v5-server-det+latin-rec", "ppocr-v6-medium-det+latin-rec",
)

__all__ = ["AVAILABLE_ENGINES", "ENGINES_VERSION", "EngineAdapter", "LineCrops", "NullEngine",
           "PpOcrCurrent", "Recognition", "available_engines", "build"]
