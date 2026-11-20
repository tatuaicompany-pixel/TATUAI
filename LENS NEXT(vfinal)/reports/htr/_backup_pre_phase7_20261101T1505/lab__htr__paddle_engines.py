"""Adaptadores dos candidatos PaddleOCR (Fase 7-B).

Regras honradas:

* **Runtime é registrado**, nunca presumido. Reconhecimento por `paddleocr` (PaddlePaddle) e
  reconhecimento por `rapidocr` (ONNX Runtime) são caminhos diferentes e ficam rotulados como tais.
* Um modelo que não puder ser executado devolve `UNAVAILABLE` com o motivo. Nada é simulado.
* Nenhum destes adaptadores toca o motor de produção nem substitui pesos.

Cada candidato declara, além do identificador, a **cobertura linguística documentada** e a
**evidência de manuscrito documentada** — duas dimensões independentes (Fase F). Esses campos vêm
da documentação oficial e são rótulos de procedência, não medições.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from PIL import Image

from engines import Recognition

PADDLE_ENGINES_VERSION = "htr-paddle/1"


@dataclass(frozen=True)
class ModelCard:
    """Procedência declarada pelo fornecedor. Não é medição."""

    documented_languages: str
    documented_handwriting: str
    source: str


class PaddleRecognizer:
    """Candidato executado pelo pacote `paddleocr` (runtime PaddlePaddle).

    `det_model` e `rec_model` são nomes oficiais de modelo (ex.: `PP-OCRv5_server_det`,
    `PP-OCRv5_server_rec`, `latin_PP-OCRv5_mobile_rec`). O pacote baixa os pesos na primeira
    execução; sem rede, o adaptador fica `UNAVAILABLE` em vez de falhar no meio do benchmark.
    """

    runtime = "paddlepaddle"

    def __init__(self, engine_id: str, name: str, *, det_model: str | None, rec_model: str,
                 card: ModelCard, lang: str | None = None):
        self.id = engine_id
        self.name = name
        self.card = card
        self._det = det_model
        self._rec = rec_model
        self._lang = lang
        self._pipeline: Any = None
        self._version = "não carregado"

    def version(self) -> str:
        try:
            from importlib import metadata

            paddleocr = metadata.version("paddleocr")
        except Exception:
            paddleocr = "ausente"
        try:
            from importlib import metadata

            paddle = metadata.version("paddlepaddle")
        except Exception:
            paddle = "ausente"
        modelos = f"det={self._det or '—'} rec={self._rec}"
        return f"paddleocr {paddleocr} · paddlepaddle {paddle} · {modelos} · runtime {self.runtime}"

    def available(self) -> tuple[bool, str]:
        try:
            import paddleocr  # noqa: F401
        except ImportError:
            return False, "pacote `paddleocr` não instalado neste ambiente"
        try:
            import paddle  # noqa: F401
        except ImportError:
            return False, "`paddleocr` presente, mas `paddlepaddle` (runtime) não instalado"
        return True, f"paddleocr disponível; modelos {self._det or '—'} / {self._rec}"

    def load(self) -> None:
        from paddleocr import PaddleOCR

        parametros: dict[str, Any] = {
            "text_recognition_model_name": self._rec,
            "use_doc_orientation_classify": False,
            "use_doc_unwarping": False,
            "use_textline_orientation": False,
        }
        if self._det:
            parametros["text_detection_model_name"] = self._det
        if self._lang:
            parametros["lang"] = self._lang
        self._pipeline = PaddleOCR(**parametros)

    def unload(self) -> None:
        self._pipeline = None

    def recognize(self, image: Image.Image) -> Recognition:
        if self._pipeline is None:
            return Recognition("", 0.0, 0, error="motor não carregado")
        import numpy as np

        matriz = np.asarray(image.convert("RGB"))
        inicio = time.perf_counter()
        try:
            saida = self._pipeline.predict(matriz)
        except Exception as exc:
            return Recognition("", (time.perf_counter() - inicio) * 1000, 0,
                               error=f"{type(exc).__name__}: {exc}")
        latencia = (time.perf_counter() - inicio) * 1000

        textos: list[str] = []
        escores: list[float] = []
        caixas: list[tuple[str, float | None, tuple[float, float, float, float]]] = []
        for pagina in saida or []:
            dados = pagina if isinstance(pagina, dict) else getattr(pagina, "json", {}).get("res", {})
            rec = dados.get("rec_texts") or []
            conf = dados.get("rec_scores") or []
            polis = dados.get("rec_polys") or dados.get("dt_polys") or []
            for indice, texto in enumerate(rec):
                escore = float(conf[indice]) if indice < len(conf) else None
                textos.append(str(texto))
                if escore is not None:
                    escores.append(escore)
                if indice < len(polis):
                    pontos = np.asarray(polis[indice], dtype=float).reshape(-1, 2)
                    caixas.append((str(texto), escore,
                                   (float(pontos[:, 0].min()), float(pontos[:, 1].min()),
                                    float(pontos[:, 0].max()), float(pontos[:, 1].max()))))
        return Recognition(
            text="\n".join(textos), latency_ms=round(latencia, 1), line_count=len(textos),
            confidence=round(sum(escores) / len(escores), 4) if escores else None, lines=caixas,
        )


class PaddleTextRecognitionOnly(PaddleRecognizer):
    """Só o módulo de reconhecimento (Estratégia 4): recebe recorte, não executa detecção."""

    def __init__(self, engine_id: str, name: str, *, rec_model: str, card: ModelCard):
        super().__init__(engine_id, name, det_model=None, rec_model=rec_model, card=card)

    def load(self) -> None:
        from paddleocr import TextRecognition

        self._pipeline = TextRecognition(model_name=self._rec)


# --------------------------------------------------------------------------- catálogo de candidatos

CARDS = {
    "v5_unified": ModelCard(
        documented_languages="Chinês simplificado, chinês tradicional, inglês, japonês e pinyin "
                             "(5 tipos de texto num único modelo)",
        documented_handwriting="SIM, porém medido apenas em manuscrito **chinês e inglês**: "
                               "PP-OCRv5_server_rec reporta 0,5807 (chinês manuscrito) e 0,5806 "
                               "(inglês manuscrito), contra 0,8679 em inglês impresso",
        source="docs oficiais PP-OCRv5 + cartão PaddlePaddle/PP-OCRv5_server_rec"),
    "v5_latin": ModelCard(
        documented_languages="47 idiomas de escrita latina (inclui português); acurácia declarada "
                             "84,7% no conjunto correspondente",
        documented_handwriting="NÃO DOCUMENTADO — a página oficial dos modelos multilíngues do "
                               "PP-OCRv5 não menciona manuscrito em nenhum deles",
        source="paddleocr.ai — PP-OCRv5 multi-languages"),
    "v6_current": ModelCard(
        documented_languages="17 idiomas declarados no adaptador da aplicação, incluindo português",
        documented_handwriting="NÃO VERIFICADO para este modelo específico (PP-OCRv6 small ONNX)",
        source="adaptador do projeto + pacote rapidocr"),
}


def catalog() -> dict[str, dict[str, Any]]:
    return {
        "ppocr-v5-server": {
            "factory": lambda: PaddleRecognizer(
                "ppocr-v5-server", "PP-OCRv5 Server (det+rec)",
                det_model="PP-OCRv5_server_det", rec_model="PP-OCRv5_server_rec",
                card=CARDS["v5_unified"]),
            "card": CARDS["v5_unified"]},
        "ppocr-v5-mobile": {
            "factory": lambda: PaddleRecognizer(
                "ppocr-v5-mobile", "PP-OCRv5 Mobile (det+rec)",
                det_model="PP-OCRv5_mobile_det", rec_model="PP-OCRv5_mobile_rec",
                card=CARDS["v5_unified"]),
            "card": CARDS["v5_unified"]},
        "ppocr-v5-latin-mobile": {
            "factory": lambda: PaddleRecognizer(
                "ppocr-v5-latin-mobile", "PP-OCRv5 Latin mobile (47 idiomas latinos)",
                det_model="PP-OCRv5_mobile_det", rec_model="latin_PP-OCRv5_mobile_rec",
                card=CARDS["v5_latin"]),
            "card": CARDS["v5_latin"]},
        "ppocr-v5-server-rec-only": {
            "factory": lambda: PaddleTextRecognitionOnly(
                "ppocr-v5-server-rec-only", "PP-OCRv5 Server — só reconhecimento (recorte)",
                rec_model="PP-OCRv5_server_rec", card=CARDS["v5_unified"]),
            "card": CARDS["v5_unified"]},
        "ppocr-v6-medium": {
            "factory": lambda: PaddleRecognizer(
                "ppocr-v6-medium", "PP-OCRv6 medium (det+rec)",
                det_model="PP-OCRv6_medium_det", rec_model="PP-OCRv6_medium_rec",
                card=ModelCard("A VERIFICAR na versão instalada do paddleocr",
                               "A VERIFICAR — não presumir manuscrito por ser versão mais nova",
                               "docs PaddleOCR text_recognition")),
            "card": ModelCard("A VERIFICAR", "A VERIFICAR", "docs PaddleOCR")},
    }


def build(engine_id: str):
    entrada = catalog().get(engine_id)
    if entrada is None:
        raise ValueError(f"candidato PaddleOCR desconhecido: {engine_id}")
    return entrada["factory"]()


__all__ = ["CARDS", "ModelCard", "PADDLE_ENGINES_VERSION", "PaddleRecognizer",
           "PaddleTextRecognitionOnly", "build", "catalog"]
