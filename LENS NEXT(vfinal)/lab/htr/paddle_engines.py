"""Adaptadores dos candidatos PaddleOCR (Fase 7-B).

Regras honradas:

* **Runtime é registrado**, nunca presumido. Reconhecimento por ``paddleocr`` (PaddlePaddle) e por
  ``rapidocr`` (ONNX Runtime) são caminhos diferentes e ficam rotulados como tais.
* Um modelo que não puder ser executado devolve ``UNAVAILABLE`` com o motivo. Nada é simulado.
* Nenhum adaptador toca o motor de produção nem substitui pesos.
* **Ordem de leitura é reconstruída pelos polígonos**, não pela ordem em que o PaddleOCR devolve os
  textos. Mediu-se que ``rec_texts`` pode vir de baixo para cima (IMG_010); usar a ordem bruta
  mediria erro de ordenação como se fosse erro de reconhecimento.
* Cada candidato declara a **cobertura linguística documentada** e a **evidência de manuscrito
  documentada** — duas dimensões independentes (Fase F). Esses campos são rótulos de procedência,
  não medições.

Configuração de execução (medida neste ambiente, ver ``runtime_support.py``): CPU, oneDNN
desativado (o Paddle 3.3.1 falha no detector com oneDNN), lote de reconhecimento = 1 (lote 8 tornou
a inferência patologicamente lenta) e cache de pesos em caminho curto ASCII.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from PIL import Image

from engines import Recognition

PADDLE_ENGINES_VERSION = "htr-paddle/2"
DEFAULT_CPU_THREADS = 8


@dataclass(frozen=True)
class ModelCard:
    """Procedência declarada pelo fornecedor. Não é medição."""

    documented_languages: str
    documented_handwriting: str
    source: str


# --------------------------------------------------------------------------- cartões de procedência

V5_UNIFIED_LANGUAGES = (
    "Chinês simplificado, chinês tradicional, inglês, japonês e pinyin (5 tipos de texto num único "
    "modelo). Não documenta português, espanhol ou francês."
)
V5_SERVER_HANDWRITING = (
    "SIM, medido apenas em chinês e inglês: 0,5807 em manuscrito chinês e 0,5806 em manuscrito "
    "inglês, contra 0,8679 em inglês impresso. Não há benchmark de manuscrito em português."
)
V5_MOBILE_HANDWRITING = (
    "Mesma família do server; a documentação oficial não publica benchmark manuscrito por idioma "
    "para a variante mobile. Acurácia média geral 81,29 contra 86,38 do server."
)
V5_LATIN_LANGUAGES = (
    "47 idiomas de escrita latina, incluindo português, espanhol e francês; acurácia média "
    "declarada de 84,7% no conjunto multilíngue correspondente."
)
V5_LATIN_HANDWRITING = (
    "NÃO DOCUMENTADO. A página oficial dos modelos multilíngues do PP-OCRv5 não menciona "
    "manuscrito em nenhum deles. Suporte de idioma não é evidência de HTR."
)
V6_LANGUAGES = (
    "PP-OCRv6 declara 50 idiomas; o cartão do modelo no Hugging Face lista en/zh. Verificar a "
    "cobertura efetiva da versão instalada antes de usar como multilíngue."
)
V6_HANDWRITING = (
    "NÃO DOCUMENTADO como manuscrito. O cartão declara 83,2% de acurácia de reconhecimento e 86,2% "
    "de Hmean de detecção, +5,1 e +4,6 pontos sobre o PP-OCRv5_server em benchmark geral — não em "
    "manuscrito. Não presumir HTR por ser versão mais recente."
)
CURRENT_LANGUAGES = "17 idiomas declarados no adaptador da aplicação, incluindo português (ONNX)."
CURRENT_HANDWRITING = (
    "NÃO VERIFICADO para este modelo específico (PP-OCRv6 small ONNX). A aplicação não declara "
    "capacidade HTR."
)

CARDS = {
    "v5_server": ModelCard(
        documented_languages=V5_UNIFIED_LANGUAGES,
        documented_handwriting=V5_SERVER_HANDWRITING,
        source="model card oficial PP-OCRv5_server_rec (PaddleOCR/Hugging Face), acessado em 2026-11-01",
    ),
    "v5_mobile": ModelCard(
        documented_languages=V5_UNIFIED_LANGUAGES,
        documented_handwriting=V5_MOBILE_HANDWRITING,
        source="documentação oficial PP-OCRv5 (comparativo server × mobile), acessada em 2026-11-01",
    ),
    "v5_latin": ModelCard(
        documented_languages=V5_LATIN_LANGUAGES,
        documented_handwriting=V5_LATIN_HANDWRITING,
        source="página oficial PP-OCRv5 multi-languages, acessada em 2026-11-01",
    ),
    "v6_medium": ModelCard(
        documented_languages=V6_LANGUAGES,
        documented_handwriting=V6_HANDWRITING,
        source="cartão PP-OCRv6_medium_rec (Hugging Face) e technical report PP-OCRv6, acessados em 2026-11-01",
    ),
    "v6_small": ModelCard(
        documented_languages="PP-OCRv6 small: mesma família, 50 idiomas declarados para a família.",
        documented_handwriting=V6_HANDWRITING,
        source="cartão PP-OCRv6_small_rec (Hugging Face), acessado em 2026-11-01",
    ),
    "current": ModelCard(
        documented_languages=CURRENT_LANGUAGES,
        documented_handwriting=CURRENT_HANDWRITING,
        source="adaptador RapidOcrEngine do projeto + pacote rapidocr 3.10.0",
    ),
}


# --------------------------------------------------------------------------- utilitários de resultado

def _as_dict(resultado: Any) -> dict:
    """Extrai o dicionário ``res`` de um resultado PaddleOCR 3.x, sem depender da classe."""

    if isinstance(resultado, dict):
        dados = resultado
    else:
        dados = getattr(resultado, "json", None)
        if callable(dados):
            dados = dados()
        if dados is None:
            dados = {}
    if isinstance(dados, dict) and isinstance(dados.get("res"), dict):
        return dados["res"]
    return dados if isinstance(dados, dict) else {}


def _first_sequence(dados: dict, *chaves: str) -> Any:
    """Primeira sequência não vazia, sem usar ``or`` em array NumPy (ambíguo)."""

    for chave in chaves:
        valor = dados.get(chave)
        if valor is None:
            continue
        try:
            if len(valor) > 0:
                return valor
        except TypeError:
            return valor
    return []


def _polygon(pontos: Any) -> tuple[tuple[float, float], ...]:
    import numpy as np

    matriz = np.asarray(pontos, dtype=float).reshape(-1, 2)
    return tuple((float(x), float(y)) for x, y in matriz)


def _bbox(poligono: tuple[tuple[float, float], ...]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in poligono]
    ys = [p[1] for p in poligono]
    return (min(xs), min(ys), max(xs), max(ys))


def _ordered_lines(textos: list[str], escores: list[float | None],
                   poligonos: list[tuple[tuple[float, float], ...] | None]) -> tuple[str, list]:
    """Reconstrói a página com a mesma ordem de leitura da aplicação (``order_page``)."""

    if not textos:
        return "", []
    from lens_next.layout import order_page
    from lens_next.recognition import RawLine

    linhas_cruas = []
    for indice, texto in enumerate(textos):
        poligono = poligonos[indice] if indice < len(poligonos) else None
        if not poligono:
            # Sem geometria não há como ordenar; preservar a ordem de emissão e declarar no relatório.
            altura = 10.0 * (indice + 1)
            poligono = ((0.0, altura), (1000.0, altura), (1000.0, altura + 9), (0.0, altura + 9))
        linhas_cruas.append(RawLine(text=str(texto), confidence=escores[indice]
                                    if indice < len(escores) else None, polygon=poligono))
    ordenada = order_page(linhas_cruas, 0, 0.80)
    texto_pagina = "\n".join(bloco.text for bloco in ordenada.blocks)
    linhas = [(linha.text, linha.confidence, linha.bbox) for linha in ordenada.lines]
    return texto_pagina, linhas


def _mean_confidence(escores: list[float | None]) -> float | None:
    validos = [e for e in escores if e is not None]
    return round(sum(validos) / len(validos), 4) if validos else None


# --------------------------------------------------------------------------- adaptadores

class PaddleRecognizer:
    """Candidato executado pelo pacote ``paddleocr`` (runtime PaddlePaddle), pipeline det+rec."""

    runtime = "paddlepaddle"
    strategy = "page"
    input_kind = "page"

    def __init__(self, engine_id: str, name: str, *, det_model: str | None, rec_model: str,
                 card: ModelCard, cpu_threads: int = DEFAULT_CPU_THREADS,
                 device: str = "cpu", notes: str = ""):
        self.id = engine_id
        self.name = name
        self.card = card
        self.det_model = det_model
        self.rec_model = rec_model
        self.device = device
        self.cpu_threads = cpu_threads
        self.notes = notes
        self._pipeline: Any = None
        self._load_error: str | None = None

    def model_names(self) -> dict[str, str | None]:
        return {"det": self.det_model, "rec": self.rec_model}

    def version(self) -> str:
        from importlib import metadata

        def ver(nome: str) -> str:
            try:
                return metadata.version(nome)
            except Exception:
                return "ausente"

        return (f"paddleocr {ver('paddleocr')} · paddlepaddle {ver('paddlepaddle')} · "
                f"paddlex {ver('paddlex')} · det={self.det_model or '—'} · rec={self.rec_model} · "
                f"runtime {self.runtime} · device {self.device}")

    def available(self) -> tuple[bool, str]:
        try:
            import paddleocr  # noqa: F401
        except ImportError:
            return False, "pacote `paddleocr` não instalado neste ambiente"
        try:
            import paddle  # noqa: F401
        except ImportError:
            return False, "`paddleocr` presente, mas `paddlepaddle` (runtime) não instalado"
        return True, f"paddleocr disponível; modelos {self.det_model or '—'} / {self.rec_model}"

    def load(self) -> None:
        import runtime_support

        runtime_support.prepare_paddle_runtime()
        from paddleocr import PaddleOCR

        parametros: dict[str, Any] = {
            "text_recognition_model_name": self.rec_model,
            "use_doc_orientation_classify": False,
            "use_doc_unwarping": False,
            "use_textline_orientation": False,
            "enable_mkldnn": False,
            "device": self.device,
            "cpu_threads": self.cpu_threads,
            # Medido: lote 8 tornou a inferência de uma imagem 125× mais lenta neste CPU.
            "text_recognition_batch_size": 1,
        }
        if self.det_model:
            parametros["text_detection_model_name"] = self.det_model
        try:
            self._pipeline = PaddleOCR(**parametros)
        except TypeError as exc:
            # Compatibilidade com versões 3.x anteriores, que usavam outro nome de argumento.
            if "text_recognition_batch_size" not in str(exc):
                raise
            parametros.pop("text_recognition_batch_size", None)
            self._pipeline = PaddleOCR(**parametros)
        self._load_error = None

    def unload(self) -> None:
        pipeline, self._pipeline = self._pipeline, None
        if pipeline is not None and hasattr(pipeline, "close"):
            try:
                pipeline.close()
            except Exception:
                pass

    def recognize(self, image: Image.Image) -> Recognition:
        if self._pipeline is None:
            return Recognition("", 0.0, 0, error=self._load_error or "motor não carregado")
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
        escores: list[float | None] = []
        poligonos: list[tuple[tuple[float, float], ...] | None] = []
        for pagina in saida or []:
            dados = _as_dict(pagina)
            rec_texts = _first_sequence(dados, "rec_texts")
            rec_scores = _first_sequence(dados, "rec_scores")
            rec_polys = _first_sequence(dados, "rec_polys", "dt_polys")
            for indice, texto in enumerate(rec_texts):
                textos.append(str(texto))
                escores.append(float(rec_scores[indice]) if indice < len(rec_scores) else None)
                poligonos.append(_polygon(rec_polys[indice]) if indice < len(rec_polys) else None)

        texto_pagina, linhas = _ordered_lines(textos, escores, poligonos)
        return Recognition(
            text=texto_pagina, latency_ms=round(latencia, 1), line_count=len(textos),
            confidence=_mean_confidence(escores), lines=linhas,
        )


class PaddleTextRecognitionOnly(PaddleRecognizer):
    """Só o módulo de reconhecimento (Estratégia 4): recebe um recorte, não executa detecção."""

    input_kind = "line"

    def __init__(self, engine_id: str, name: str, *, rec_model: str, card: ModelCard,
                 cpu_threads: int = DEFAULT_CPU_THREADS, device: str = "cpu"):
        super().__init__(engine_id, name, det_model=None, rec_model=rec_model, card=card,
                         cpu_threads=cpu_threads, device=device)
        self._rec: Any = None

    def model_names(self) -> dict[str, str | None]:
        return {"det": None, "rec": self.rec_model}

    def load(self) -> None:
        import runtime_support

        runtime_support.prepare_paddle_runtime()
        from paddleocr import TextRecognition

        self._rec = TextRecognition(model_name=self.rec_model, device=self.device,
                                    enable_mkldnn=False, cpu_threads=self.cpu_threads)
        self._pipeline = self._rec

    def recognize(self, image: Image.Image) -> Recognition:
        if self._rec is None:
            return Recognition("", 0.0, 0, error="reconhecedor não carregado")
        import numpy as np

        inicio = time.perf_counter()
        try:
            saida = self._rec.predict(np.asarray(image.convert("RGB")))
        except Exception as exc:
            return Recognition("", (time.perf_counter() - inicio) * 1000, 0,
                               error=f"{type(exc).__name__}: {exc}")
        latencia = (time.perf_counter() - inicio) * 1000
        textos: list[str] = []
        escores: list[float | None] = []
        for pagina in saida or []:
            dados = _as_dict(pagina)
            if "rec_texts" in dados:
                for indice, texto in enumerate(dados.get("rec_texts") or []):
                    textos.append(str(texto))
                    notas = dados.get("rec_scores") or []
                    escores.append(float(notas[indice]) if indice < len(notas) else None)
            else:
                texto = dados.get("rec_text", "")
                if isinstance(texto, (list, tuple)):
                    textos.extend(str(t) for t in texto)
                elif texto:
                    textos.append(str(texto))
                nota = dados.get("rec_score")
                if isinstance(nota, (list, tuple)):
                    escores.extend(float(n) if n is not None else None for n in nota)
                else:
                    escores.append(float(nota) if nota is not None else None)
        bbox = (0.0, 0.0, float(image.width), float(image.height))
        return Recognition(
            text="\n".join(textos), latency_ms=round(latencia, 1), line_count=len(textos),
            confidence=_mean_confidence(escores),
            lines=[(t, e, bbox) for t, e in zip(textos, escores)],
        )


class PaddleDetThenRec:
    """Estratégia 3: detector Paddle + reconhecedor Paddle, com recortes explícitos.

    Permite a combinação multimotor (ex.: detector do PP-OCRv5_server com reconhecedor latino) e
    separa, no relatório, quantas regiões o detector encontrou do que o reconhecedor leu.
    """

    runtime = "paddlepaddle"
    strategy = "detregions"
    input_kind = "page"

    def __init__(self, engine_id: str, name: str, *, det_model: str, rec_model: str,
                 card: ModelCard, cpu_threads: int = DEFAULT_CPU_THREADS,
                 device: str = "cpu", margin: int = 4):
        self.id = engine_id
        self.name = name
        self.card = card
        self.det_model = det_model
        self.rec_model = rec_model
        self.device = device
        self.cpu_threads = cpu_threads
        self.margin = margin
        self._det: Any = None
        self._rec: Any = None
        self._load_error: str | None = None

    def model_names(self) -> dict[str, str | None]:
        return {"det": self.det_model, "rec": self.rec_model}

    def version(self) -> str:
        from importlib import metadata

        def ver(nome: str) -> str:
            try:
                return metadata.version(nome)
            except Exception:
                return "ausente"

        return (f"paddleocr {ver('paddleocr')} · paddlepaddle {ver('paddlepaddle')} · "
                f"det={self.det_model} · rec={self.rec_model} · runtime {self.runtime}")

    def available(self) -> tuple[bool, str]:
        try:
            import paddleocr  # noqa: F401
            import paddle  # noqa: F401
        except ImportError as exc:
            return False, f"runtime Paddle ausente: {type(exc).__name__}"
        return True, f"paddleocr disponível; det={self.det_model} / rec={self.rec_model}"

    def load(self) -> None:
        import runtime_support

        runtime_support.prepare_paddle_runtime()
        from paddleocr import TextDetection, TextRecognition

        self._det = TextDetection(model_name=self.det_model, device=self.device,
                                  enable_mkldnn=False, cpu_threads=self.cpu_threads)
        self._rec = TextRecognition(model_name=self.rec_model, device=self.device,
                                    enable_mkldnn=False, cpu_threads=self.cpu_threads)
        self._load_error = None

    def unload(self) -> None:
        for objeto in (self._det, self._rec):
            if objeto is not None and hasattr(objeto, "close"):
                try:
                    objeto.close()
                except Exception:
                    pass
        self._det = self._rec = None

    def _detect(self, image: Image.Image) -> tuple[list[tuple[tuple[float, float], ...]], list[float | None]]:
        import numpy as np

        saida = self._det.predict(np.asarray(image.convert("RGB")))
        poligonos: list[tuple[tuple[float, float], ...]] = []
        notas: list[float | None] = []
        for pagina in saida or []:
            dados = _as_dict(pagina)
            brutos = _first_sequence(dados, "dt_polys", "boxes")
            escores = _first_sequence(dados, "dt_scores")
            for indice, bruto in enumerate(brutos):
                poligonos.append(_polygon(bruto))
                notas.append(float(escores[indice]) if indice < len(escores) else None)
        return poligonos, notas

    def recognize(self, image: Image.Image) -> Recognition:
        if self._det is None or self._rec is None:
            return Recognition("", 0.0, 0, error=self._load_error or "motor não carregado")
        inicio = time.perf_counter()
        try:
            poligonos, notas_det = self._detect(image)
        except Exception as exc:
            return Recognition("", (time.perf_counter() - inicio) * 1000, 0,
                               error=f"detecção: {type(exc).__name__}: {exc}")
        if not poligonos:
            return Recognition("", (time.perf_counter() - inicio) * 1000, 0,
                               error="detector não encontrou regiões de texto")

        # Ordena as regiões antes de recortar: o texto final tem de respeitar a leitura.
        from lens_next.layout import order_page
        from lens_next.recognition import RawLine

        cruas = [RawLine(text=str(i), confidence=notas_det[i] if i < len(notas_det) else None,
                         polygon=poligono) for i, poligono in enumerate(poligonos)]
        ordenadas = order_page(cruas, 0, 0.80).origins

        textos: list[str] = []
        escores: list[float | None] = []
        caixas: list[tuple[str, float | None, tuple[float, float, float, float]]] = []
        for crua in ordenadas:
            x0, y0, x1, y1 = _bbox(crua.polygon)
            recorte = image.crop((max(0, int(x0) - self.margin), max(0, int(y0) - self.margin),
                                  min(image.width, int(x1) + self.margin),
                                  min(image.height, int(y1) + self.margin)))
            if recorte.width < 2 or recorte.height < 2:
                continue
            import numpy as np

            try:
                saida = self._rec.predict(np.asarray(recorte.convert("RGB")))
            except Exception:
                continue
            texto = ""
            nota = None
            for pagina in saida or []:
                dados = _as_dict(pagina)
                bruto = dados.get("rec_text", "")
                texto = str(bruto[0]) if isinstance(bruto, (list, tuple)) and bruto else str(bruto or "")
                valores = dados.get("rec_score")
                if isinstance(valores, (list, tuple)) and valores:
                    nota = float(valores[0])
                elif valores is not None:
                    nota = float(valores)
            if texto.strip():
                textos.append(texto)
                escores.append(nota)
                caixas.append((texto, nota, (x0, y0, x1, y1)))
        return Recognition(
            text="\n".join(textos), latency_ms=round((time.perf_counter() - inicio) * 1000, 1),
            line_count=len(poligonos), confidence=_mean_confidence(escores),
            lines=caixas,
            error=None if textos else "detector encontrou regiões, mas o reconhecedor não leu texto",
        )


# --------------------------------------------------------------------------- catálogo de candidatos

def _rec(engine_id: str, nome: str, modelo: str, cartao: ModelCard) -> PaddleTextRecognitionOnly:
    return PaddleTextRecognitionOnly(engine_id, nome, rec_model=modelo, card=cartao)


def catalog() -> dict[str, dict[str, Any]]:
    return {
        "ppocr-v5-server": {
            "factory": lambda: PaddleRecognizer(
                "ppocr-v5-server", "PP-OCRv5 Server (det+rec)",
                det_model="PP-OCRv5_server_det", rec_model="PP-OCRv5_server_rec",
                card=CARDS["v5_server"]),
            "card": CARDS["v5_server"]},
        "ppocr-v5-mobile": {
            "factory": lambda: PaddleRecognizer(
                "ppocr-v5-mobile", "PP-OCRv5 Mobile (det+rec)",
                det_model="PP-OCRv5_mobile_det", rec_model="PP-OCRv5_mobile_rec",
                card=CARDS["v5_mobile"]),
            "card": CARDS["v5_mobile"]},
        "ppocr-v5-latin-mobile": {
            "factory": lambda: PaddleRecognizer(
                "ppocr-v5-latin-mobile", "PP-OCRv5 Latin mobile (47 idiomas latinos)",
                det_model="PP-OCRv5_mobile_det", rec_model="latin_PP-OCRv5_mobile_rec",
                card=CARDS["v5_latin"]),
            "card": CARDS["v5_latin"]},
        "ppocr-v6-medium": {
            "factory": lambda: PaddleRecognizer(
                "ppocr-v6-medium", "PP-OCRv6 medium (det+rec)",
                det_model="PP-OCRv6_medium_det", rec_model="PP-OCRv6_medium_rec",
                card=CARDS["v6_medium"]),
            "card": CARDS["v6_medium"]},
        "ppocr-v6-small": {
            "factory": lambda: PaddleRecognizer(
                "ppocr-v6-small", "PP-OCRv6 small (det+rec, runtime Paddle)",
                det_model="PP-OCRv6_small_det", rec_model="PP-OCRv6_small_rec",
                card=CARDS["v6_small"]),
            "card": CARDS["v6_small"]},
        "ppocr-v5-server-rec-only": {
            "factory": lambda: _rec("ppocr-v5-server-rec-only",
                                    "PP-OCRv5 Server — só reconhecimento (recorte)",
                                    "PP-OCRv5_server_rec", CARDS["v5_server"]),
            "card": CARDS["v5_server"]},
        "ppocr-v5-mobile-rec-only": {
            "factory": lambda: _rec("ppocr-v5-mobile-rec-only",
                                    "PP-OCRv5 Mobile — só reconhecimento (recorte)",
                                    "PP-OCRv5_mobile_rec", CARDS["v5_mobile"]),
            "card": CARDS["v5_mobile"]},
        "ppocr-v5-latin-rec-only": {
            "factory": lambda: _rec("ppocr-v5-latin-rec-only",
                                    "PP-OCRv5 Latin — só reconhecimento (recorte)",
                                    "latin_PP-OCRv5_mobile_rec", CARDS["v5_latin"]),
            "card": CARDS["v5_latin"]},
        "ppocr-v6-medium-rec-only": {
            "factory": lambda: _rec("ppocr-v6-medium-rec-only",
                                    "PP-OCRv6 medium — só reconhecimento (recorte)",
                                    "PP-OCRv6_medium_rec", CARDS["v6_medium"]),
            "card": CARDS["v6_medium"]},
        "ppocr-v6-small-rec-only": {
            "factory": lambda: _rec("ppocr-v6-small-rec-only",
                                    "PP-OCRv6 small — só reconhecimento (recorte)",
                                    "PP-OCRv6_small_rec", CARDS["v6_small"]),
            "card": CARDS["v6_small"]},
        "ppocr-v5-server-det+latin-rec": {
            "factory": lambda: PaddleDetThenRec(
                "ppocr-v5-server-det+latin-rec",
                "PP-OCRv5 Server det + Latin mobile rec (multimotor)",
                det_model="PP-OCRv5_server_det", rec_model="latin_PP-OCRv5_mobile_rec",
                card=CARDS["v5_latin"]),
            "card": CARDS["v5_latin"]},
        "ppocr-v6-medium-det+latin-rec": {
            "factory": lambda: PaddleDetThenRec(
                "ppocr-v6-medium-det+latin-rec",
                "PP-OCRv6 medium det + Latin mobile rec (multimotor)",
                det_model="PP-OCRv6_medium_det", rec_model="latin_PP-OCRv5_mobile_rec",
                card=CARDS["v5_latin"]),
            "card": CARDS["v5_latin"]},
    }


def build(engine_id: str):
    entrada = catalog().get(engine_id)
    if entrada is None:
        raise ValueError(f"candidato PaddleOCR desconhecido: {engine_id}")
    return entrada["factory"]()


__all__ = ["CARDS", "DEFAULT_CPU_THREADS", "ModelCard", "PADDLE_ENGINES_VERSION", "PaddleDetThenRec",
           "PaddleRecognizer", "PaddleTextRecognitionOnly", "build", "catalog"]
