from __future__ import annotations

"""Avaliação de legibilidade da câmera: antes do OCR (frame), depois (resultado)
e entre leituras (o texto mudou ou é o mesmo?).

A checagem do frame roda em todo frame do preview, então trabalha numa cópia
reduzida em cinza. Os limiares valem para essa escala (LIVE_WIDTH).
"""

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import cv2
import numpy as np

from ocr_engine.metrics.string_metrics import StringMetrics

LIVE_WIDTH = 960

# Contraste do traço contra o fundo ao redor (black-hat/top-hat), não da imagem
# inteira: papel sobre mesa clara ou pouca tinta no quadro não enganam a medida.
STROKE_KERNEL = 15
STROKE_PERCENTILE = 99.7
MIN_CONTRAST = 45.0
# Sem contraste, a luz diz o porquê: quadro todo escuro ou lavado.
DARK_P99 = 80.0
WASHED_MEAN = 200.0
# Reflexo só quando parte (não o quadro inteiro) está estourada; não bloqueia.
GLARE_RANGE = (0.05, 0.6)
# Movimento = fração de pixels que mudaram mais que PIXEL_CHANGE entre frames.
PIXEL_CHANGE = 30
MAX_MOTION = 0.01
# Mudança brusca da cena (mão/objeto na frente, documento trocado).
OBSTRUCTION_MOTION = 0.35

# Avisos do motor que indicam que a leitura não terminou normalmente.
INTERRUPTION_CODES = {
    "CANCELLED": "Processamento cancelado.",
    "GLOBAL_TIMEOUT": "Timeout global atingido.",
    "LATENCY_BUDGET_EXCEEDED": "Variantes cortadas por tempo.",
    "TESSERACT_ERROR": "Tesseract falhou.",
    "SECONDARY_ERROR": "Motor secundário falhou.",
}
BLOCKING_WARNINGS = {"HIGH_BLUR", "LOW_CONFIDENCE", "NO_TEXT", "VARIANT_DIVERGENCE", "SUSPICIOUS_CHARACTERS"}
# Falta de motor opcional não diz nada sobre a legibilidade da captura.
IGNORED_WARNINGS = {
    "TESSERACT_UNAVAILABLE",
    "SECONDARY_UNAVAILABLE",
    # LENS NEXT ausente/falhou e o EasyOCR assumiu: a leitura terminou normalmente pela reserva.
    "LENS_UNAVAILABLE",
    "LENS_ERROR",
    "LENS_NO_TEXT",
    "LENS_FALLBACK_EASYOCR",
    "LENS_ENGINE_FALLBACK",
}

SAME_TEXT = 0.98
SIMILAR_TEXT = 0.85


@dataclass
class FrameCheck:
    sharpness: float = 0.0
    brightness: float = 0.0
    contrast: float = 0.0
    glare_ratio: float = 0.0
    motion: float = 0.0
    stable_for: float = 0.0
    reasons: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.reasons

    def to_dict(self) -> Dict[str, Any]:
        return {
            "legible": self.ok,
            "sharpness": round(self.sharpness, 1),
            "brightness": round(self.brightness, 1),
            "contrast": round(self.contrast, 1),
            "glare_ratio": round(self.glare_ratio, 4),
            "motion": round(self.motion, 4),
            "stable_for_s": round(self.stable_for, 2),
            "reasons": list(self.reasons),
            "notes": list(self.notes),
        }

    def short(self) -> str:
        if self.ok:
            extra = f" ({', '.join(self.notes)})" if self.notes else ""
            return f"LEGIVEL nitidez {self.sharpness:.0f} contraste {self.contrast:.0f} mov {self.motion * 100:.1f}%{extra}"
        return "AGUARDANDO: " + ", ".join(self.reasons)


class LegibilityGate:
    def __init__(self, min_sharpness: float = 20.0):
        self.min_sharpness = min_sharpness
        self._prev: Optional[np.ndarray] = None
        # Início do trecho atual de frames legíveis e parados (None = cena não está estável).
        self.ok_since: Optional[float] = None
        self.last = FrameCheck()

    def check(self, frame) -> FrameCheck:
        h, w = frame.shape[:2]
        scale = LIVE_WIDTH / w if w > LIVE_WIDTH else 1.0
        small = cv2.resize(frame, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA) if scale < 1.0 else frame
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (STROKE_KERNEL, STROKE_KERNEL))
        dark_strokes = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, kernel)
        light_strokes = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)
        contrast = float(max(np.percentile(dark_strokes, STROKE_PERCENTILE), np.percentile(light_strokes, STROKE_PERCENTILE)))
        # Nitidez = borda mais forte relativa ao contraste do traço. Não depende de
        # quanto texto há no quadro nem do contraste, e a suavização tira a
        # granulação da webcam (que inflaria a medida e deixaria frame borrado passar).
        laplacian = np.abs(cv2.Laplacian(cv2.GaussianBlur(gray, (3, 3), 0), cv2.CV_64F))
        result = FrameCheck(
            sharpness=float(np.percentile(laplacian, STROKE_PERCENTILE)) / max(contrast, 1.0) * 100.0,
            brightness=float(np.mean(gray)),
            contrast=contrast,
            glare_ratio=float(np.count_nonzero(gray >= 254)) / gray.size,
        )
        if self._prev is not None and self._prev.shape == gray.shape:
            changed = cv2.absdiff(gray, self._prev) > PIXEL_CHANGE
            result.motion = float(np.count_nonzero(changed)) / changed.size
        self._prev = gray

        if result.motion >= OBSTRUCTION_MOTION:
            result.reasons.append("cena mudou/obstruida")
        elif result.motion > MAX_MOTION:
            result.reasons.append("em movimento")
        if result.sharpness < self.min_sharpness:
            result.reasons.append("desfocado")
        if float(np.percentile(gray, 99)) < DARK_P99:
            result.reasons.append("escuro")
        elif result.contrast < MIN_CONTRAST:
            result.reasons.append("claro demais" if result.brightness > WASHED_MEAN else "pouco contraste")
        if GLARE_RANGE[0] < result.glare_ratio < GLARE_RANGE[1]:
            result.notes.append("possivel reflexo")

        now = time.time()
        if result.ok:
            self.ok_since = self.ok_since or now
            result.stable_for = now - self.ok_since
        else:
            self.ok_since = None
        self.last = result
        return result


def evaluate_report(report, precheck: Optional[FrameCheck], forced: bool) -> Dict[str, Any]:
    """Veredito de legibilidade do resultado OCR, usando o que o motor já mediu."""
    codes = {w.get("code") for w in report.warnings or []}
    interruptions = [
        {"code": code, "message": msg} for code, msg in INTERRUPTION_CODES.items() if code in codes
    ]
    interruptions += [{"code": "VARIANT_ERROR", "message": e} for e in report.errors or []]

    reasons = [
        w.get("message", w.get("code", ""))
        for w in report.warnings or []
        if w.get("code") not in INTERRUPTION_CODES and w.get("code") not in IGNORED_WARNINGS
    ]
    score = float(report.final_quality_score or report.quality_score or 0.0)

    if interruptions:
        verdict = "INTERROMPIDO"
    elif not (report.text or "").strip():
        verdict = "SEM_TEXTO"
    elif score >= 70 and not codes & BLOCKING_WARNINGS:
        verdict = "LEGIVEL"
    elif score >= 45:
        verdict = "DUVIDOSO"
    else:
        verdict = "ILEGIVEL"

    iq = report.image_quality or {}
    qc = report.quality_components or {}
    return {
        "verdict": verdict,
        "score": round(score, 2),
        "reasons": reasons,
        "interruptions": interruptions,
        "forced_capture": forced,
        "frame_precheck": precheck.to_dict() if precheck else None,
        "image": {
            "image_quality_score": iq.get("image_quality_score"),
            "blur": iq.get("laplacian_variance"),
            "contrast": iq.get("contrast"),
            "brightness": iq.get("mean_brightness"),
            "noise": iq.get("noise_std"),
            "skew_angle": iq.get("skew_angle"),
        },
        "text": {
            "engine_confidence": round(float(report.engine_confidence or 0.0), 2),
            "variant_consensus": qc.get("consensus"),
            "variant_stability": qc.get("stability"),
            "variants_run": len(report.variants_used or []),
        },
    }


def compare_texts(previous: Optional[str], current: str) -> Dict[str, Any]:
    if previous is None:
        return {"status": "PRIMEIRA", "similarity": None}
    a, b = " ".join(previous.split()), " ".join((current or "").split())
    if not a and not b:
        return {"status": "IGUAL", "similarity": 1.0}
    similarity = StringMetrics.similarity(a, b)
    if similarity >= SAME_TEXT:
        status = "IGUAL"
    elif similarity >= SIMILAR_TEXT:
        status = "PARECIDO"
    else:
        status = "DIFERENTE"
    return {"status": status, "similarity": round(similarity, 4)}
