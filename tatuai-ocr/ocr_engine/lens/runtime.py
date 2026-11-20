"""Execução dos motores do LENS NEXT dentro do TATUAI OCR.

Uma página passa pelas mesmas etapas do pipeline do LENS NEXT (lens_next.orchestrator.pipeline), na mesma ordem:

1. qualidade visual objetiva (``quality-heuristic/1``);
2. preparo da página (``page-prep/1``): orientação 0/90/180/270 pelo classificador PP-LCNet_x1_0_doc_ori (só com
   confiança ≥ 0,85) e autocontraste só quando o contraste é baixo;
3. detecção de manuscrito (``handwriting-strokes/1``) — informativa: o LENS ainda não tem motor HTR;
4. reconhecimento: PP-OCRv5 mobile multiescrita (detector + orientação de linha + identificação de escrita por
   sondagem + reconhecedor por escrita); se faltar/falhar, RapidOCR · PP-OCRv6 small;
5. reconstrução: ordem de leitura e parágrafos (``layout-lines/1``), texto processado com proveniência
   (NFC + espaços), escritas por faixas Unicode e idioma por palavras-função.

O runtime é único por processo: a API web, o launcher e a câmera compartilham os mesmos pesos em memória.
"""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from ocr_engine.core.exceptions import RecognitionError
from ocr_engine.core.logging_setup import get_logger
from ocr_engine.lens import bridge

logger = get_logger("lens")

CAPABILITY = "printed_ocr"
DEVICE = "cpu"  # os dois motores do LENS NEXT rodam em ONNX Runtime CPU
UNCERTAINTY_THRESHOLD = 0.80  # mesmo limiar do pipeline do LENS NEXT
LANGUAGE_CANDIDATES = ("pt", "en", "es", "fr", "de", "it")


@dataclass
class LensPageOutput:
    text: str                      # texto processado: ordem de leitura + NFC + espaços
    raw_text: str                  # linhas na ordem de leitura, sem transformação
    confidence: float              # 0–100, média por linha ponderada pelo nº de caracteres (não calibrada)
    lines: List[Dict[str, Any]]
    blocks: List[Dict[str, Any]]
    upright_bgr: np.ndarray        # página no referencial do resultado (girada se a orientação foi corrigida)
    rotation: int
    engine_id: str
    latency_ms: float
    info: Dict[str, Any] = field(default_factory=dict)


def _to_pil(image: np.ndarray):
    import cv2
    from PIL import Image

    if image.ndim == 2:
        rgb = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
    elif image.shape[2] == 4:
        rgb = cv2.cvtColor(image, cv2.COLOR_BGRA2RGB)
    else:
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    return Image.fromarray(rgb)


def _to_bgr(pil_image) -> np.ndarray:
    return np.ascontiguousarray(np.asarray(pil_image.convert("RGB"))[:, :, ::-1])


def _dump(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    try:
        return asdict(value)
    except TypeError:
        return value


class LensRuntime:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._registry = None
        self._preparer = None
        self._models_dir = None
        self._init_error: Optional[str] = None

    # montagem -------------------------------------------------------------------------------
    def _ensure_built(self) -> bool:
        if self._registry is not None:
            return True
        if self._init_error is not None:
            return False
        ok, detail = bridge.ensure_importable()
        if not ok:
            self._init_error = detail
            return False
        try:
            from lens_next.preprocessing import PagePreparer
            from lens_next.recognition import build_default_registry
            from lens_next.recognition.ppocrv5.store import ModelStore

            self._models_dir = bridge.models_dir()
            self._registry = build_default_registry(self._models_dir)
            self._preparer = PagePreparer(ModelStore(self._models_dir))
            logger.info("LENS NEXT pronto: %s · modelos em %s", detail, self._models_dir)
            return True
        except Exception as exc:  # dependência ausente (onnxruntime, pydantic...) não derruba o programa
            self._init_error = f"LENS NEXT não pôde ser montado: {type(exc).__name__}: {exc}"
            logger.warning(self._init_error)
            return False

    def engines(self) -> list:
        with self._lock:
            if not self._ensure_built():
                return []
            return self._registry.installed_for(CAPABILITY)

    def available(self) -> Tuple[bool, str]:
        """Barato: confere import e presença dos pesos (sem carregar modelos)."""

        with self._lock:
            if not self._ensure_built():
                return False, self._init_error or "LENS NEXT indisponível"
            engines = self._registry.installed_for(CAPABILITY)
            if not engines:
                reasons = "; ".join(e.installed()[1] for e in self._registry.all())
                return False, f"nenhum motor do LENS NEXT instalado ({reasons})"
            primary = engines[0]
            return True, f"{primary.info.name} — {primary.installed()[1]}"

    def describe(self) -> Dict[str, Any]:
        with self._lock:
            ok, detail = self.available()
            out: Dict[str, Any] = {"available": ok, "detail": detail, "models_dir": str(self._models_dir or "")}
            if self._registry is not None:
                out["engines"] = [
                    {
                        "id": e.info.id,
                        "name": e.info.name,
                        "version": e.info.version,
                        "installed": e.installed()[0],
                        "priority": e.info.priority,
                        "maturity": e.info.maturity,
                        "scripts": list(e.info.script_options),
                        "loaded": e.loaded,
                    }
                    for e in self._registry.all()
                ]
                out["orientation_classifier"] = bool(self._preparer and self._preparer.orientation_available)
            return out

    def warmup(self) -> str:
        with self._lock:
            engines = self.engines()
            if not engines:
                raise RecognitionError(self.available()[1])
            return self._registry.acquire(engines[0], DEVICE)

    def unload(self) -> None:
        with self._lock:
            if self._registry is not None:
                self._registry.unload_all()
            if self._preparer is not None:
                self._preparer.unload()

    # pipeline de página ---------------------------------------------------------------------
    def process_page(
        self,
        image_bgr: np.ndarray,
        *,
        script_hint: str = "auto",
        language_candidates: Sequence[str] = LANGUAGE_CANDIDATES,
        preprocess: bool = True,
        detect_handwriting: bool = True,
    ) -> LensPageOutput:
        started = time.perf_counter()
        with self._lock:
            if not self._ensure_built():
                raise RecognitionError(self._init_error or "LENS NEXT indisponível")
            from lens_next.layout import LAYOUT_VERSION, order_page
            from lens_next.postprocess import compose_processed_text
            from lens_next.preprocessing import PREPROCESS_METHOD, recognition_input, upright
            from lens_next.quality import QUALITY_METHOD, analyze_quality

            timings: Dict[str, float] = {}
            warnings: List[Dict[str, str]] = []
            pil = _to_pil(image_bgr)

            t0 = time.perf_counter()
            quality = analyze_quality(pil)
            plan = self._preparer.plan(pil, quality) if (preprocess and self._preparer is not None) else None
            page = upright(pil, plan)
            rec_input = recognition_input(pil, plan)
            timings["lens_preprocess_ms"] = round((time.perf_counter() - t0) * 1000, 1)

            handwriting = None
            if detect_handwriting:
                t0 = time.perf_counter()
                handwriting = self._handwriting(page)
                timings["lens_handwriting_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                if handwriting and handwriting.get("status") == "detected":
                    warnings.append({
                        "code": "HANDWRITING_DETECTED",
                        "message": "Possível escrita manual detectada; o reconhecimento é de texto impresso e "
                                   "pode errar nessas regiões.",
                    })

            t0 = time.perf_counter()
            engine, output, model_state, errors = self._recognize(rec_input, script_hint)
            timings["lens_recognition_ms"] = round((time.perf_counter() - t0) * 1000, 1)
            for err in errors:
                warnings.append({"code": "LENS_ENGINE_FALLBACK", "message": err})

            t0 = time.perf_counter()
            ordered = order_page(output.lines, 0, UNCERTAINTY_THRESHOLD)
            raw_text = "\n".join(line.text for line in ordered.lines)
            processed, transformations = compose_processed_text(raw_text, [ordered.blocks])
            scripts, language = self._identify(raw_text, language_candidates, output.script)
            timings["lens_reconstruction_ms"] = round((time.perf_counter() - t0) * 1000, 1)

            weighted = [(line.confidence, len(line.text)) for line in ordered.lines
                        if line.confidence is not None and line.text]
            total = sum(w for _, w in weighted)
            confidence = (sum(c * w for c, w in weighted) / total * 100.0) if total else 0.0

            lines = [line.model_dump(mode="json") for line in ordered.lines]
            info = {
                "engine": {
                    "id": engine.info.id,
                    "name": engine.info.name,
                    "version": engine.info.version,
                    "maturity": engine.info.maturity,
                    "model_ids": list(output.model_ids or engine.info.model_ids),
                    "model_state": model_state,
                    "device": DEVICE,
                },
                "methods": {
                    "quality": QUALITY_METHOD,
                    "preprocessing": PREPROCESS_METHOD,
                    "layout": LAYOUT_VERSION,
                },
                "quality": _dump(quality),
                "preprocessing": _dump(plan.report) if plan is not None else None,
                "handwriting": handwriting,
                "script_detection": self._script_detection(output.script),
                "scripts": _dump(scripts),
                "language": _dump(language),
                "transformations": [_dump(t) for t in transformations],
                "text_raw": raw_text,
                "line_count": len(lines),
                "uncertain_lines": sum(1 for line in ordered.lines if line.uncertain),
                "uncertainty_threshold": UNCERTAINTY_THRESHOLD,
                "confidence_kind": "Média das probabilidades por linha ponderada pelo nº de caracteres; não calibrada.",
                "timings": timings,
                "warnings": warnings,
            }
            return LensPageOutput(
                text=processed,
                raw_text=raw_text,
                confidence=round(confidence, 2),
                lines=lines,
                blocks=[b.model_dump(mode="json") for b in ordered.blocks],
                upright_bgr=_to_bgr(page) if (plan is not None and plan.rotation) else image_bgr,
                rotation=plan.rotation if plan is not None else 0,
                engine_id=engine.info.id,
                latency_ms=round((time.perf_counter() - started) * 1000, 1),
                info=info,
            )

    def _recognize(self, image, script_hint: str):
        engines = self._registry.installed_for(CAPABILITY)
        if not engines:
            raise RecognitionError(self.available()[1])
        errors: List[str] = []
        for engine in engines:  # prioridade: PP-OCRv5 (10) → RapidOCR (100)
            hint = None
            if script_hint and script_hint != "auto":
                scripts = engine.available_scripts() if hasattr(engine, "available_scripts") else []
                if script_hint in scripts:
                    hint = script_hint
                elif engine.info.script_options:
                    errors.append(f"Escrita '{script_hint}' indisponível em {engine.info.name}; usada a "
                                  f"identificação automática.")
            try:
                state = self._registry.acquire(engine, DEVICE)
                output = engine.recognize_page(image, script_hint=hint)
                return engine, output, state, errors
            except Exception as exc:
                logger.exception("Motor LENS %s falhou", engine.info.id)
                errors.append(f"{engine.info.name} falhou: {type(exc).__name__}: {exc}")
        raise RecognitionError("Todos os motores do LENS NEXT falharam: " + " | ".join(errors))

    @staticmethod
    def _script_detection(analysis) -> Optional[Dict[str, Any]]:
        """Identificação visual de escrita do PP-OCRv5, com rótulos em português (como o LENS NEXT exibe)."""

        data = _dump(analysis)
        if not data:
            return None
        from lens_next.recognition.ppocrv5.manifest import RECOGNIZERS

        def label(key):
            return RECOGNIZERS[key].label if key in RECOGNIZERS else key

        data["script_label"] = label(data.get("script")) if data.get("status") != "no_text" else None
        data["secondary_labels"] = [label(k) for k in data.get("secondary") or []]
        for candidate in data.get("candidates") or []:
            candidate["label"] = label(candidate.get("script"))
        return data

    @staticmethod
    def _handwriting(page) -> Dict[str, Any]:
        try:
            from lens_next.detection.handwriting import detect

            return asdict(detect(0, page))
        except Exception as exc:
            return {"status": "failed", "detail": f"{type(exc).__name__}: {exc}"}

    @staticmethod
    def _identify(text: str, candidates: Sequence[str], visual=None):
        from lens_next.config import SUPPORTED_LANGUAGE_CANDIDATES
        from lens_next.language import identify_language, identify_scripts

        scripts = identify_scripts(text)
        if visual is not None:
            scripts.visual_method = visual.method
            scripts.visual_identification = visual.status if visual.status in (
                "identified", "ambiguous", "undetermined", "no_text", "manual") else "unavailable"
            scripts.visual_scripts = [visual.script] if visual.script else []
            scripts.visual_detail = visual.detail
        active = [c for c in candidates if c in SUPPORTED_LANGUAGE_CANDIDATES] or list(SUPPORTED_LANGUAGE_CANDIDATES)
        return scripts, identify_language(text, active, scripts)

    def identify_text(self, text: str, candidates: Sequence[str] = LANGUAGE_CANDIDATES) -> Optional[Dict[str, Any]]:
        """Escritas + idioma de um texto já reconhecido (usado no documento de várias páginas)."""

        with self._lock:
            if not self._ensure_built():
                return None
            scripts, language = self._identify(text, candidates)
            return {"scripts": _dump(scripts), "language": _dump(language)}

    # detector de texto para a câmera -----------------------------------------------------------
    def detect_text_boxes(self, image_bgr: np.ndarray) -> Optional[List[np.ndarray]]:
        """Polígonos de linhas de texto pelo detector PP-OCRv5 (sem reconhecer). None = indisponível."""

        with self._lock:
            if not self._ensure_built():
                return None
            from lens_next.recognition.engines.ppocrv5_engine import ENGINE_ID

            engine = self._registry.get(ENGINE_ID)
            if engine is None or not engine.installed()[0]:
                return None
            self._registry.acquire(engine, DEVICE)
            detector = getattr(engine, "_detector", None)
            if detector is None:
                return None
            bgr = image_bgr if image_bgr.ndim == 3 else np.dstack([image_bgr] * 3)
            return [np.asarray(box.points, dtype=np.float32) for box in detector(np.ascontiguousarray(bgr))]


def language_to_tatuai(language: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Converte o LanguageReport do LENS para o formato de idioma do TATUAI (code/name/confidence/status)."""

    if not language:
        return None
    try:
        from lens_next.language.language_id import LANGUAGE_NAMES_PT
    except ImportError:
        LANGUAGE_NAMES_PT = {}
    candidates = [
        {"code": c["language"], "name": LANGUAGE_NAMES_PT.get(c["language"], c["language"]), "score": c["score"]}
        for c in language.get("candidates") or []
    ]
    method = f"lens_next:{language.get('method')}"
    if language.get("status") != "identified" or not language.get("language"):
        return {
            "code": "unknown",
            "name": "Desconhecido",
            "confidence": 0.0,
            "method": method,
            "status": "unknown" if language.get("status") == "not_applicable" else "low_confidence",
            "reason": language.get("detail", ""),
            "candidates": candidates,
        }
    code = language["language"]
    confidence = float(language.get("confidence") or 0.0)
    return {
        "code": code,
        "name": LANGUAGE_NAMES_PT.get(code, code),
        "confidence": round(confidence, 3),
        "method": method,
        "status": "ok" if confidence >= 0.6 else "probable",
        "reason": language.get("detail", ""),
        "candidates": candidates,
    }


_RUNTIME: Optional[LensRuntime] = None
_RUNTIME_LOCK = threading.Lock()


def get_runtime() -> LensRuntime:
    global _RUNTIME
    with _RUNTIME_LOCK:
        if _RUNTIME is None:
            _RUNTIME = LensRuntime()
        return _RUNTIME
