"""Motor de OCR impresso multiescrita: PP-OCRv5 mobile (ONNX oficial do PaddlePaddle, ONNX Runtime CPU).

Composição (ver docs/architecture/pipeline.md):

1. detector compartilhado PP-OCRv5_mobile_det (independente de escrita);
2. recorte de cada linha por perspectiva + classificador de orientação de linha (0°/180°);
3. identificação de escrita por sondagem (`ppocrv5.script_router`), ou escolha manual;
4. reconhecimento de cada linha pelo reconhecedor PP-OCRv5 mobile da escrita escolhida — em páginas com mais de
   uma escrita, cada linha fica com o reconhecedor de maior escore entre os selecionados;
5. linhas RTL convertidas para a ordem lógica Unicode (`ppocrv5.bidi`).

Pesos: carregados uma vez e mantidos em memória; os reconhecedores são carregados sob demanda (apenas os que a
página exige). Nada é descartado por baixa confiança: a incerteza é marcada pelo orquestrador.

Estado: PROVISÓRIO até benchmark em corpus impresso real e auditoria independente (docs/ai/language-coverage.md).
"""

from __future__ import annotations

import threading
from importlib import metadata

import numpy as np
from PIL import Image

from ..base import (
    EngineInfo,
    PageScriptAnalysis,
    RawLine,
    RecognitionEngine,
    RecognitionOutput,
    ScriptCandidateScore,
)
from ..ppocrv5.bidi import visual_to_logical
from ..ppocrv5.manifest import AUTO_RECOGNIZERS, DET_MODEL, RECOGNIZERS, TEXTLINE_ORI_MODEL
from ..ppocrv5.onnx_ops import RecognizedText, TextDetector, TextlineOrientation, TextRecognizer, crop_line
from ..ppocrv5.script_router import (
    ROUTER_METHOD,
    LineEvidence,
    ScriptDecision,
    best_reading,
    decide,
    line_score,
    manual_decision,
)
from ..ppocrv5.store import ModelStore

ENGINE_ID = "ppocrv5-mobile"
COARSE_PROBE_LINES = 4     # 1ª sondagem: todas as escritas candidatas
EXTENDED_PROBE_LINES = 12  # 2ª sondagem (só se a 1ª não for conclusiva): 3 melhores candidatas
CONCLUSIVE_MARGIN = 0.30
EXTENDED_CANDIDATES = 3
BASE_RECOGNIZER = "latin"
PROBE_WINDOW_RATIO = 8.0   # a sondagem lê só uma janela central de ~8 × a altura da linha (≈ 10–15 caracteres)
EARLY_ACCEPT_PAGE = 0.90   # aceite antecipado da escrita latina (dispensa sondar as demais)
EARLY_ACCEPT_LINE = 0.75
ESCALATE_BELOW = 0.50      # linha lida com escore abaixo disto é reexaminada pelos demais reconhecedores
ESCALATE_ACCEPT = 0.80     # ... e só troca de reconhecedor com escore alto
ESCALATE_GAIN = 0.25       # ... e ganho claro sobre o principal
ESCALATE_MAX_LINES = 6
UPRIGHT_ACCEPT = 0.80      # linha marcada como 180° com alguma leitura em pé de escore ≥ isto é tratada como em pé
SUSPICIOUS_ASPECT = 4.0    # linha com largura ≥ 4 × altura cuja leitura não tem NENHUMA letra é suspeita: é o modo de
                           # falha do CTC diante de escrita desconhecida (emite quase só "blank": ' —  , 2024 ')
DEFAULT_THREADS = 2  # medido no i7-1355U (P+E): 2 threads ≈ 3–4× mais rápido que o padrão do ONNX Runtime


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "não instalado"


def _aspect(crop: np.ndarray) -> float:
    return crop.shape[1] / max(crop.shape[0], 1)


def _evidence(key: str, reading: RecognizedText) -> float:
    """Evidência de uma leitura para comparar orientações: escore da escrita, ou 0 quando não há letras."""

    score = line_score(key, reading)
    return score if score is not None else 0.0


def _probe_window(crop: np.ndarray) -> np.ndarray:
    """Janela central de ~8 × altura, com as bordas deslocadas para colunas sem tinta (vãos entre glifos).

    Cortar um glifo ao meio gera um caractere espúrio de baixa confiança que rebaixa o escore da escrita correta
    (medido na calibração: coreano/devanágari/árabe corretos com escore 0,65–0,70)."""

    import cv2

    height, width = crop.shape[:2]
    limit = int(PROBE_WINDOW_RATIO * height)
    if width <= limit:
        return crop
    start = (width - limit) // 2
    end = start + limit
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if binary.mean() > 0.5:  # o texto é a classe minoritária
        binary = 1 - binary
    ink = binary.sum(axis=0)
    radius = max(1, int(0.6 * height))

    def quietest(column: int) -> int:
        low, high = max(0, column - radius), min(width, column + radius + 1)
        return low + int(np.argmin(ink[low:high]))

    left, right = quietest(start), quietest(end)
    if right - left < 4 * height:
        left, right = start, end
    return np.ascontiguousarray(crop[:, left:right])


class PpOcrV5Engine(RecognitionEngine):
    def __init__(self, store: ModelStore, *, threads: int | None = DEFAULT_THREADS,
                 use_textline_orientation: bool = True):
        self.store = store
        self.threads = threads
        self.use_textline_orientation = use_textline_orientation
        self.info = EngineInfo(
            id=ENGINE_ID,
            name="PP-OCRv5 mobile · multiescrita",
            version=f"PP-OCRv5 mobile (ONNX oficial PaddlePaddle) · onnxruntime {_version('onnxruntime')}",
            capability="printed_ocr",
            maturity="provisional",
            license="Apache-2.0 (pesos oficiais PaddlePaddle no Hugging Face; revisões fixadas)",
            model_ids=(DET_MODEL, TEXTLINE_ORI_MODEL, *(spec.model_id for spec in RECOGNIZERS.values())),
            languages=tuple(RECOGNIZERS),
            devices=("cpu",),
            memory_estimate_mb=900,
            priority=10,
            script_options=tuple(RECOGNIZERS),
        )
        self._lock = threading.RLock()
        self._detector: TextDetector | None = None
        self._textline: TextlineOrientation | None = None
        self._recognizers: dict[str, TextRecognizer] = {}

    # disponibilidade ------------------------------------------------------------------------
    def available_scripts(self) -> list[str]:
        return [key for key, spec in RECOGNIZERS.items() if self.store.quick_status(spec.model_id).present]

    def installed(self) -> tuple[bool, str]:
        essentials = [DET_MODEL, RECOGNIZERS[BASE_RECOGNIZER].model_id]
        if self.use_textline_orientation:
            essentials.append(TEXTLINE_ORI_MODEL)
        missing = self.store.missing(essentials)
        if missing:
            return False, f"Modelos PP-OCRv5 ausentes em {self.store.root}: {', '.join(missing)}."
        available = self.available_scripts()
        absent = [RECOGNIZERS[key].label for key in RECOGNIZERS if key not in available]
        detail = f"PP-OCRv5 mobile instalado: {len(available)} reconhecedor(es) por escrita."
        if absent:
            detail += " Ausentes: " + ", ".join(absent) + "."
        return True, detail

    # ciclo de vida --------------------------------------------------------------------------
    @property
    def loaded(self) -> bool:
        return self._detector is not None

    def load(self, device: str) -> None:
        if device != "cpu":
            raise ValueError(f"Dispositivo não suportado por este motor: {device}")
        with self._lock:
            if self._detector is None:
                self._detector = TextDetector(self.store.root / DET_MODEL, threads=self.threads)
            if self.use_textline_orientation and self._textline is None:
                self._textline = TextlineOrientation(self.store.root / TEXTLINE_ORI_MODEL, threads=self.threads)

    def unload(self) -> None:
        with self._lock:
            self._detector = None
            self._textline = None
            self._recognizers.clear()

    def loaded_recognizers(self) -> list[str]:
        return list(self._recognizers)

    def _recognizer(self, key: str) -> TextRecognizer:
        recognizer = self._recognizers.get(key)
        if recognizer is None:
            recognizer = TextRecognizer(self.store.root / RECOGNIZERS[key].model_id, threads=self.threads)
            self._recognizers[key] = recognizer
        return recognizer

    # reconhecimento -------------------------------------------------------------------------
    def recognize(self, image: Image.Image) -> list[RawLine]:
        return self.recognize_page(image).lines

    def recognize_page(self, image: Image.Image, *, script_hint: str | None = None) -> RecognitionOutput:
        if self._detector is None:
            raise RuntimeError("Motor não carregado.")
        available = self.available_scripts()
        if script_hint and script_hint != "auto":
            if script_hint not in RECOGNIZERS:
                raise ValueError(f"Escrita desconhecida: {script_hint}")
            if script_hint not in available:
                raise RuntimeError(f"Reconhecedor da escrita '{script_hint}' não está instalado.")
        with self._lock:
            bgr = np.ascontiguousarray(np.asarray(image.convert("RGB"))[:, :, ::-1])
            boxes = self._detector(bgr)
            used = [DET_MODEL]
            if not boxes:
                decision = (manual_decision(script_hint, 0) if script_hint and script_hint != "auto"
                            else decide([], (BASE_RECOGNIZER,)))
                return RecognitionOutput(lines=[], script=self._analysis(decision, script_hint, 0), model_ids=tuple(used))
            crops = [crop_line(bgr, box.points) for box in boxes]
            # O classificador de orientação de linha é tratado como SINAL, não como decisão: medido no LENS NEXT,
            # ele marca ~10% das linhas em pé como 180° (docs/ai/model-registry.md). Linha marcada é lida nas duas
            # orientações e fica a leitura de maior evidência.
            flagged = [False] * len(crops)
            if self._textline is not None:
                used.append(TEXTLINE_ORI_MODEL)
                flagged = self._textline.is_upside_down(crops)
            rotated: dict[int, np.ndarray] = {}

            def image_of(index: int, turned: bool) -> np.ndarray:
                if not turned:
                    return crops[index]
                if index not in rotated:
                    rotated[index] = np.ascontiguousarray(np.rot90(crops[index], 2))
                return rotated[index]

            cache: dict[tuple[int, bool, bool], dict[str, RecognizedText]] = {}

            def read(index: int, key: str, turned: bool = False, window: bool = False) -> RecognizedText:
                entry = cache.setdefault((index, turned, window), {})
                if key not in entry:
                    crop = image_of(index, turned)
                    entry[key] = self._recognizer(key)(_probe_window(crop) if window else crop)
                return entry[key]

            # Linha marcada como 180° confirmada EM PÉ por alguma leitura em pé com evidência alta: não precisa ser
            # relida girada (uma linha só tem uma orientação). Evita dobrar o custo em escritas que o classificador
            # de linha marca em massa (devanágari, tailandês).
            settled: dict[int, bool] = {}

            def oriented(index: int, key: str, window: bool = False) -> tuple[bool, RecognizedText]:
                """Leitura de `key` na orientação de maior evidência. Linha marcada como 180° é lida nas duas
                orientações: o classificador de linha erra com confiança alta em escritas não latinas (medido no
                LENS NEXT: devanágari em pé com p(180°) 0,99–1,00, tailandês 0,88), e sondar só a versão girada
                zerava o escore do reconhecedor correto."""

                upright = read(index, key, False, window)
                if not flagged[index] or settled.get(index):
                    return False, upright
                if _evidence(key, upright) >= UPRIGHT_ACCEPT:
                    settled[index] = True
                    return False, upright
                turned = read(index, key, True, window)
                if _evidence(key, turned) > _evidence(key, upright) + 1e-9:
                    return True, turned
                return False, upright

            def probe_line(index: int, keys: tuple[str, ...] | list[str]) -> dict[str, RecognizedText]:
                """Sondagem de uma linha: primeiro todas as escritas em pé; só relê girada se nenhuma leitura em pé
                tiver evidência alta."""

                readings = {key: read(index, key, False, True) for key in keys}
                if not flagged[index] or settled.get(index):
                    return readings
                if max((_evidence(key, reading) for key, reading in readings.items()), default=0.0) >= UPRIGHT_ACCEPT:
                    settled[index] = True
                    return readings
                for key in keys:
                    turned = read(index, key, True, True)
                    if _evidence(key, turned) > _evidence(key, readings[key]) + 1e-9:
                        readings[key] = turned
                return readings

            if script_hint and script_hint != "auto":
                decision = manual_decision(script_hint, len(crops))
            else:
                decision = self._probe(crops, flagged, [k for k in AUTO_RECOGNIZERS if k in available], probe_line)

            route = decision.route
            chosen: list[tuple[bool, str, float | None]] = []
            for index in range(len(boxes)):
                options = [False, True] if flagged[index] and not settled.get(index) else [False]
                best: tuple[float, bool, str, float | None] | None = None
                for turned in options:
                    readings = {key: read(index, key, turned) for key in route}
                    key, score = best_reading(route, readings) if len(route) > 1 else (route[0], None)
                    if score is None:
                        score = line_score(key, readings[key])
                    evidence = score if score is not None else readings[key].confidence
                    if best is None or evidence > best[0] + 1e-9:
                        best = (evidence, turned, key, score)
                assert best is not None
                chosen.append((best[1], best[2], best[3]))

            escalated: list[str] = []
            if decision.status != "manual":
                others = [k for k in AUTO_RECOGNIZERS if k in available and k not in route]
                weak = sorted((i for i, (_, _, score) in enumerate(chosen)
                               if (score is not None and score < ESCALATE_BELOW)
                               or (score is None and _aspect(crops[i]) >= SUSPICIOUS_ASPECT)),
                              key=lambda i: chosen[i][2] or 0.0)[:ESCALATE_MAX_LINES]
                for index in weak:
                    turned, key, score = chosen[index]
                    alternatives = {k: oriented(index, k) for k in others}
                    alt_key, alt_score = (best_reading(others, {k: r for k, (_, r) in alternatives.items()})
                                          if others else (key, None))
                    if (alt_score is not None and alt_score >= ESCALATE_ACCEPT
                            and alt_score >= (score or 0.0) + ESCALATE_GAIN):
                        chosen[index] = (alternatives[alt_key][0], alt_key, alt_score)
                        if alt_key not in escalated:
                            escalated.append(alt_key)
            if escalated:
                decision = ScriptDecision(
                    decision.status, decision.primary, tuple(dict.fromkeys((*decision.secondary, *escalated))),
                    decision.candidates, decision.margin, decision.probe_lines, decision.informative_lines,
                    decision.detail + " Linhas reexaminadas e lidas por: "
                    + ", ".join(RECOGNIZERS[k].label for k in escalated) + ".",
                )

            lines: list[RawLine] = []
            flipped = 0
            for index, box in enumerate(boxes):
                turned, key, _ = chosen[index]
                flipped += int(turned)
                reading = cache[(index, turned, False)][key]
                spec = RECOGNIZERS[key]
                text = visual_to_logical(reading.text) if spec.direction == "rtl" else reading.text
                lines.append(RawLine(
                    text=text, confidence=reading.confidence,
                    polygon=tuple((float(x), float(y)) for x, y in box.points.tolist()),
                    script=key, recognizer_id=spec.model_id, direction=spec.direction,
                ))
            consulted = {key for entry in cache.values() for key in entry}
            used.extend(RECOGNIZERS[key].model_id for key in RECOGNIZERS if key in consulted)
            return RecognitionOutput(lines=lines, script=self._analysis(decision, script_hint, flipped),
                                     model_ids=tuple(used))

    def _probe(self, crops: list[np.ndarray], flagged: list[bool], keys: list[str], probe_line) -> ScriptDecision:
        # linhas não marcadas como invertidas primeiro; entre elas, as maiores
        order = sorted(range(len(crops)), key=lambda i: (flagged[i], -(crops[i].shape[0] * crops[i].shape[1])))
        weight = {i: float(min(crops[i].shape[1], PROBE_WINDOW_RATIO * crops[i].shape[0])) for i in order}
        coarse = order[:COARSE_PROBE_LINES]

        def evidence_for(indices: list[int], candidate_keys) -> list[LineEvidence]:
            return [LineEvidence(weight[i], probe_line(i, tuple(candidate_keys))) for i in indices]

        if BASE_RECOGNIZER in keys:
            prior = decide(evidence_for(coarse, (BASE_RECOGNIZER,)), (BASE_RECOGNIZER,))
            line_scores = [line_score(BASE_RECOGNIZER, probe_line(i, (BASE_RECOGNIZER,))[BASE_RECOGNIZER])
                           for i in coarse]
            informative = [score for score in line_scores if score is not None]
            suspicious = any(score is None and _aspect(crops[i]) >= SUSPICIOUS_ASPECT
                             for i, score in zip(coarse, line_scores))
            if (informative and not suspicious and prior.candidates
                    and prior.candidates[0].score >= EARLY_ACCEPT_PAGE and min(informative) >= EARLY_ACCEPT_LINE):
                return ScriptDecision(
                    "identified", BASE_RECOGNIZER, (), prior.candidates, None, len(coarse), len(informative),
                    f"Escrita identificada: {RECOGNIZERS[BASE_RECOGNIZER].label} (escore "
                    f"{prior.candidates[0].score:.2f} em todas as linhas da amostra; demais escritas não sondadas).",
                )
        decision = decide(evidence_for(coarse, keys), tuple(keys))
        conclusive = decision.status == "identified" and (decision.margin or 0.0) >= CONCLUSIVE_MARGIN
        extra = order[COARSE_PROBE_LINES:EXTENDED_PROBE_LINES]
        if conclusive or not extra or decision.status == "no_text":
            return decision
        finalists = tuple(c.key for c in decision.candidates[:EXTENDED_CANDIDATES])
        refined = decide(evidence_for(coarse + extra, finalists), finalists)
        # mantém a lista completa de candidatos da 1ª sondagem para transparência, com os escores refinados
        refined_scores = {c.key: c for c in refined.candidates}
        merged = tuple(refined_scores.get(c.key, c) for c in decision.candidates)
        merged = tuple(sorted(merged, key=lambda c: (c.key not in refined_scores, -c.score)))
        return ScriptDecision(refined.status, refined.primary, refined.secondary, merged, refined.margin,
                              refined.probe_lines, refined.informative_lines, refined.detail)

    @staticmethod
    def _analysis(decision: ScriptDecision, hint: str | None, flipped: int) -> PageScriptAnalysis:
        return PageScriptAnalysis(
            method=ROUTER_METHOD,
            mode="manual" if hint and hint != "auto" else "auto",
            status=decision.status,
            script=decision.primary,
            secondary=decision.secondary,
            candidates=tuple(ScriptCandidateScore(c.key, c.score, c.lines_won) for c in decision.candidates),
            margin=decision.margin,
            probe_lines=decision.probe_lines,
            informative_lines=decision.informative_lines,
            detail=decision.detail,
            lines_flipped=flipped,
        )
