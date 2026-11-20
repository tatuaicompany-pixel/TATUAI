#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OCR TATU'AI ENGINE — EVIDENCE-AWARE OPTICAL INTELLIGENCE
Reengineered Build — Python 3.14 compatible
Single-file architecture
"""

import sys
import json
import time
import argparse
import hashlib
import logging
import threading
import queue
import unicodedata
import math
import os
import re
import platform
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Tuple, Dict, Any, Union
from collections import Counter, defaultdict

# ----------------------------------------------------------------------
# Logging
# ----------------------------------------------------------------------
logger = logging.getLogger("ocr_tatu_ai")

def configure_logging(level: str = "INFO") -> None:
    level = level.upper()
    numeric = getattr(logging, level, logging.INFO)
    logging.basicConfig(level=numeric, format="%(asctime)s [%(levelname)s] %(message)s", force=True)

configure_logging("INFO")

# ----------------------------------------------------------------------
# Dependencies (graceful missing)
# ----------------------------------------------------------------------
MISSING_DEPS = []
try:
    import numpy as np
except ImportError:
    MISSING_DEPS.append("numpy")
try:
    import cv2
except ImportError:
    MISSING_DEPS.append("opencv-python")
try:
    import easyocr
except ImportError:
    MISSING_DEPS.append("easyocr")
try:
    from PIL import Image, ImageTk, ImageDraw, ImageOps
except ImportError:
    MISSING_DEPS.append("pillow")

ENGINE_VERSION = "4.1.0"
SCHEMA_VERSION = "2.1"
PYTHON_VERSION = sys.version.split()[0]
OPENCV_VERSION = getattr(cv2, "__version__", "N/A") if "cv2" in globals() else "N/A"
EASYOCR_VERSION = getattr(easyocr, "__version__", "N/A") if "easyocr" in globals() else "N/A"
NUMPY_VERSION = getattr(np, "__version__", "N/A") if "numpy" in globals() else "N/A"
PLATFORM = platform.system()
ARCHITECTURE = platform.machine()
PROCESSOR = platform.processor() or "unknown"

# ----------------------------------------------------------------------
# Configuração Central
# ----------------------------------------------------------------------
@dataclass
class EngineConfig:
    # Motor OCR
    ocr_engine: str = "easyocr"
    preprocessing_variant: str = "auto"          # auto or explicit
    enable_all_variants: bool = False
    strategy_mode: str = "balanced"              # fast, balanced, accuracy, full_analysis
    latency_budget_ms: float = 1700.0
    processing_timeout: float = 30.0             # global timeout in seconds

    # EasyOCR
    easyocr_languages: List[str] = field(default_factory=lambda: ["pt", "en"])
    easyocr_gpu: bool = False
    easyocr_verbose: bool = False
    easyocr_paragraph: bool = False

    # Consenso
    consensus_method: str = "weighted"
    min_text_length: int = 1
    similarity_threshold: float = 0.72
    early_stop_threshold: float = 0.85
    enable_early_stopping: bool = True

    # Qualidade
    quality_weights: Dict[str, float] = field(default_factory=lambda: {
        "engine_confidence": 0.18,
        "consensus": 0.15,
        "stability": 0.10,
        "structural": 0.12,
        "completeness": 0.12,
        "plausibility": 0.08,
        "diacritic_preservation": 0.08,
        "punctuation_preservation": 0.07,
        "spatial_consistency": 0.05,
        "line_structure": 0.05,
    })

    # Diagnóstico
    enable_diagnostics: bool = True
    save_diagnostics: bool = True

    # Limites
    max_image_dimension: int = 4096
    min_image_dimension: int = 50

    # Cache
    enable_cache: bool = True
    cache_max_entries: int = 100

    # Normalização
    normalization_case_fold: bool = False
    normalization_remove_accents: bool = False
    normalization_remove_punctuation: bool = False
    normalization_unicode: str = "NFC"   # NFC, NFKC, NONE

    # Small/Large text
    small_text_threshold: int = 32
    large_text_threshold: int = 100
    upscale_factor: float = 2.0
    downscale_factor: float = 0.75

    # Calibração
    calibration_enabled: bool = True
    calibration_status: str = "heuristic"

    # Device
    gpu_requested: bool = False

    # Cancelamento
    cancel_event: Optional[threading.Event] = None

# ----------------------------------------------------------------------
# Normalização Textual
# ----------------------------------------------------------------------
class TextNormalizer:
    """Normalização configurável, preservando original por padrão."""

    def __init__(self, config: Optional[EngineConfig] = None):
        self.config = config or EngineConfig()

    def normalize(self, text: str,
                  case_fold: Optional[bool] = None,
                  remove_accents: Optional[bool] = None,
                  remove_punctuation: Optional[bool] = None,
                  unicode_mode: Optional[str] = None,
                  collapse_spaces: bool = True,
                  remove_linebreaks: bool = False) -> str:
        if text is None:
            return ""
        if case_fold is None:
            case_fold = self.config.normalization_case_fold
        if remove_accents is None:
            remove_accents = self.config.normalization_remove_accents
        if remove_punctuation is None:
            remove_punctuation = self.config.normalization_remove_punctuation
        if unicode_mode is None:
            unicode_mode = self.config.normalization_unicode

        if unicode_mode.upper() in ("NFC", "NFKC"):
            text = unicodedata.normalize(unicode_mode.upper(), text)
        if case_fold:
            text = text.casefold()
        if remove_accents:
            text = "".join(
                c for c in unicodedata.normalize("NFD", text)
                if unicodedata.category(c) != "Mn"
            )
        if remove_punctuation:
            import string
            punct = set(string.punctuation) | set('¡¿—–“”‘’')
            text = "".join(c for c in text if c not in punct)
        if remove_linebreaks:
            text = text.replace("\n", " ").replace("\r", " ")
        if collapse_spaces:
            text = " ".join(text.split())
        return text

    def normalize_for_metrics(self, text: str) -> str:
        return self.normalize(text, case_fold=True, remove_accents=True,
                              remove_punctuation=True, unicode_mode="NFC",
                              collapse_spaces=True, remove_linebreaks=True)

# ----------------------------------------------------------------------
# Alinhamento e Distância de Edição
# ----------------------------------------------------------------------
class EditAlign:
    """Algoritmos de alinhamento com memória otimizada."""

    @staticmethod
    def levenshtein_row(a: str, b: str) -> int:
        """Distância de Levenshtein usando apenas duas linhas (O(min(m,n)) memória)."""
        if a == b:
            return 0
        if len(a) < len(b):
            a, b = b, a
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            curr = [i]
            for j, cb in enumerate(b, 1):
                insert = curr[-1] + 1
                delete = prev[j] + 1
                substitute = prev[j-1] + (ca != cb)
                curr.append(min(insert, delete, substitute))
            prev = curr
        return prev[-1]

    @staticmethod
    def backtrack_operations(a: str, b: str) -> Tuple[List[str], int, int, int]:
        """Retorna lista de operações (M, S, I, D), contagens de inserções, deleções, substituições."""
        m, n = len(a), len(b)
        dp = [[0]*(n+1) for _ in range(m+1)]
        for i in range(m+1):
            dp[i][0] = i
        for j in range(n+1):
            dp[0][j] = j
        for i in range(1, m+1):
            for j in range(1, n+1):
                cost = 0 if a[i-1] == b[j-1] else 1
                dp[i][j] = min(dp[i-1][j]+1, dp[i][j-1]+1, dp[i-1][j-1]+cost)
        ops = []
        i, j = m, n
        ins = dele = subs = 0
        while i > 0 or j > 0:
            if i > 0 and j > 0 and a[i-1] == b[j-1]:
                ops.append(('M', a[i-1], b[j-1]))
                i -= 1; j -= 1
            elif i > 0 and j > 0 and dp[i][j] == dp[i-1][j-1] + 1:
                ops.append(('S', a[i-1], b[j-1]))
                subs += 1; i -= 1; j -= 1
            elif i > 0 and dp[i][j] == dp[i-1][j] + 1:
                ops.append(('D', a[i-1], ''))
                dele += 1; i -= 1
            else:
                ops.append(('I', '', b[j-1]))
                ins += 1; j -= 1
        ops.reverse()
        return ops, ins, dele, subs

    @staticmethod
    def character_alignment(a: str, b: str) -> List[Tuple[str, str]]:
        ops, _, _, _ = EditAlign.backtrack_operations(a, b)
        pairs = []
        for op, ref, hyp in ops:
            pairs.append((ref if ref else None, hyp if hyp else None))
        return pairs

    @staticmethod
    def token_alignment(ref_tokens: List[str], hyp_tokens: List[str]) -> List[Tuple[str, str, str]]:
        m, n = len(ref_tokens), len(hyp_tokens)
        dp = [[0]*(n+1) for _ in range(m+1)]
        for i in range(m+1): dp[i][0] = i
        for j in range(n+1): dp[0][j] = j
        for i in range(1, m+1):
            for j in range(1, n+1):
                cost = 0 if ref_tokens[i-1] == hyp_tokens[j-1] else 1
                dp[i][j] = min(dp[i-1][j]+1, dp[i][j-1]+1, dp[i-1][j-1]+cost)
        ops = []
        i, j = m, n
        while i > 0 or j > 0:
            if i > 0 and j > 0 and ref_tokens[i-1] == hyp_tokens[j-1]:
                ops.append(('M', ref_tokens[i-1], hyp_tokens[j-1]))
                i -= 1; j -= 1
            elif i > 0 and j > 0 and dp[i][j] == dp[i-1][j-1] + 1:
                ops.append(('S', ref_tokens[i-1], hyp_tokens[j-1]))
                i -= 1; j -= 1
            elif i > 0 and dp[i][j] == dp[i-1][j] + 1:
                ops.append(('D', ref_tokens[i-1], None))
                i -= 1
            else:
                ops.append(('I', None, hyp_tokens[j-1]))
                j -= 1
        ops.reverse()
        return ops

# ----------------------------------------------------------------------
# Métricas de String
# ----------------------------------------------------------------------
class StringMetrics:
    @staticmethod
    def similarity(a: str, b: str, method: str = "levenshtein") -> float:
        if not a or not b:
            return 0.0
        if a == b:
            return 1.0
        if method == "levenshtein":
            dist = EditAlign.levenshtein_row(a, b)
            max_len = max(len(a), len(b))
            return max(0.0, 1.0 - dist / max_len)
        elif method == "difflib":
            import difflib
            return difflib.SequenceMatcher(None, a, b).ratio()
        else:
            return StringMetrics.similarity(a, b, "levenshtein")

    @staticmethod
    def calculate_cer(reference: str, hypothesis: str, normalized: bool = True) -> Dict[str, Any]:
        if not reference:
            dist = len(hypothesis) if hypothesis else 0
            return {
                "cer": 1.0 if hypothesis else 0.0,
                "edit_distance": dist,
                "insertions": dist,
                "deletions": 0,
                "substitutions": 0,
                "reference_length": 0,
                "hypothesis_length": len(hypothesis),
                "normalized": normalized,
            }
        dist = EditAlign.levenshtein_row(reference, hypothesis)
        ops, ins, dele, subs = EditAlign.backtrack_operations(reference, hypothesis)
        cer = dist / len(reference) if normalized else dist
        return {
            "cer": cer,
            "edit_distance": dist,
            "insertions": ins,
            "deletions": dele,
            "substitutions": subs,
            "reference_length": len(reference),
            "hypothesis_length": len(hypothesis),
            "normalized": normalized,
        }

    @staticmethod
    def calculate_wer(reference: str, hypothesis: str, normalized: bool = True) -> Dict[str, Any]:
        ref_words = reference.split()
        hyp_words = hypothesis.split()
        if not ref_words:
            dist = len(hyp_words) if hyp_words else 0
            return {
                "wer": 1.0 if hyp_words else 0.0,
                "edit_distance": dist,
                "insertions": dist,
                "deletions": 0,
                "substitutions": 0,
                "reference_words": 0,
                "hypothesis_words": len(hyp_words),
                "normalized": normalized,
            }
        dist = EditAlign.levenshtein_row(ref_words, hyp_words)
        ops, ins, dele, subs = EditAlign.token_alignment(ref_words, hyp_words)
        wer = dist / len(ref_words) if normalized else dist
        return {
            "wer": wer,
            "edit_distance": dist,
            "insertions": ins,
            "deletions": dele,
            "substitutions": subs,
            "reference_words": len(ref_words),
            "hypothesis_words": len(hyp_words),
            "normalized": normalized,
        }

    @staticmethod
    def character_prf(reference: str, hypothesis: str) -> Dict[str, float]:
        pairs = EditAlign.character_alignment(reference, hypothesis)
        tp = sum(1 for r, h in pairs if r == h and r is not None)
        fp = sum(1 for r, h in pairs if r != h and h is not None)
        fn = sum(1 for r, h in pairs if r != h and r is not None)
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        return {"precision": precision, "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn}

    @staticmethod
    def token_prf(reference: str, hypothesis: str) -> Dict[str, float]:
        ref_tokens = reference.split()
        hyp_tokens = hypothesis.split()
        ops = EditAlign.token_alignment(ref_tokens, hyp_tokens)
        tp = sum(1 for op, r, h in ops if op == 'M')
        fp = sum(1 for op, r, h in ops if op in ('S', 'I'))
        fn = sum(1 for op, r, h in ops if op in ('S', 'D'))
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        return {"precision": precision, "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn}

    @staticmethod
    def _extract_diacritic_marks(s: str) -> List[Tuple[str, Optional[str]]]:
        decomposed = unicodedata.normalize("NFD", s)
        items = []
        i = 0
        while i < len(decomposed):
            ch = decomposed[i]
            if unicodedata.combining(ch):
                if items:
                    base, marks = items[-1]
                    marks = (marks or '') + ch
                    items[-1] = (base, marks)
            else:
                items.append((ch, ''))
            i += 1
        return items

    @staticmethod
    def diacritic_metrics(reference: str, hypothesis: str) -> Dict[str, float]:
        ref_items = StringMetrics._extract_diacritic_marks(reference)
        hyp_items = StringMetrics._extract_diacritic_marks(hypothesis)
        ref_bases = ''.join(base for base, _ in ref_items)
        hyp_bases = ''.join(base for base, _ in hyp_items)
        pairs = EditAlign.character_alignment(ref_bases, hyp_bases)
        tp = fp = fn = 0
        idx_ref = 0
        idx_hyp = 0
        for r_char, h_char in pairs:
            if r_char is not None and h_char is not None:
                ref_marks = ref_items[idx_ref][1] if idx_ref < len(ref_items) else ''
                hyp_marks = hyp_items[idx_hyp][1] if idx_hyp < len(hyp_items) else ''
                ref_set = Counter(ref_marks)
                hyp_set = Counter(hyp_marks)
                common = ref_set & hyp_set
                tp += sum(common.values())
                fp += sum((hyp_set - ref_set).values())
                fn += sum((ref_set - hyp_set).values())
            idx_ref += 1 if r_char is not None else 0
            idx_hyp += 1 if h_char is not None else 0
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        exact = tp == sum(len(counter) for counter in [Counter(''.join(item[1] for item in ref_items))]) and fp == 0 and fn == 0
        return {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "exact_match": exact,
            "preservation_rate": recall,
        }

    @staticmethod
    def punctuation_metrics(reference: str, hypothesis: str) -> Dict[str, float]:
        import string
        punct_set = set(string.punctuation) | set('¡¿—–“”‘’')
        ref_punct = [(i, c) for i, c in enumerate(reference) if c in punct_set]
        hyp_punct = [(i, c) for i, c in enumerate(hypothesis) if c in punct_set]
        ref_seq = ''.join(c for _, c in ref_punct)
        hyp_seq = ''.join(c for _, c in hyp_punct)
        pairs = EditAlign.character_alignment(ref_seq, hyp_seq)
        tp = sum(1 for r, h in pairs if r == h and r is not None)
        fp = sum(1 for r, h in pairs if r != h and h is not None)
        fn = sum(1 for r, h in pairs if r != h and r is not None)
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        exact = tp == len(ref_seq) and fp == 0 and fn == 0
        return {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "exact_match": exact,
            "preservation_rate": recall,
        }

    @staticmethod
    def case_metrics(reference: str, hypothesis: str) -> Dict[str, float]:
        pairs = EditAlign.character_alignment(reference, hypothesis)
        tp = sum(1 for r, h in pairs if r == h and r is not None and r.isalpha())
        fp = sum(1 for r, h in pairs if r != h and h is not None and h.isalpha())
        fn = sum(1 for r, h in pairs if r != h and r is not None and r.isalpha())
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        return {"precision": precision, "recall": recall, "f1": f1}

# ----------------------------------------------------------------------
# Data Classes Estruturais
# ----------------------------------------------------------------------
@dataclass
class OCRDetection:
    text: str
    confidence: float
    bbox: List[List[float]] = field(default_factory=list)
    variant: str = ""
    index: int = 0
    center: Tuple[float, float] = (0.0, 0.0)
    width: float = 0.0
    height: float = 0.0
    area: float = 0.0

    def __post_init__(self):
        if self.bbox:
            xs = [p[0] for p in self.bbox]
            ys = [p[1] for p in self.bbox]
            self.width = max(xs) - min(xs)
            self.height = max(ys) - min(ys)
            self.area = self.width * self.height
            self.center = (sum(xs)/len(xs), sum(ys)/len(ys))

    def to_dict(self):
        return asdict(self)

@dataclass
class TokenInfo:
    text: str
    length: int
    is_alpha: bool
    is_numeric: bool
    variant: str = ""
    confidence: float = 0.0
    bbox: Optional[List[List[float]]] = None
    line_group: Optional[int] = None

    def to_dict(self):
        return asdict(self)

@dataclass
class VariantResult:
    text: str
    confidence: float
    variant: str
    detections: List[OCRDetection] = field(default_factory=list)
    tokens: List[TokenInfo] = field(default_factory=list)
    timing: float = 0.0
    quality: Dict[str, float] = field(default_factory=dict)
    warnings: List[dict] = field(default_factory=list)
    error: Optional[str] = None

    def to_dict(self):
        return {
            "text": self.text,
            "confidence": self.confidence,
            "variant": self.variant,
            "detections": [d.to_dict() for d in self.detections],
            "tokens": [t.to_dict() for t in self.tokens],
            "timing": self.timing,
            "quality": self.quality,
            "warnings": self.warnings,
            "error": self.error,
        }

# ----------------------------------------------------------------------
# Análise de Qualidade da Imagem
# ----------------------------------------------------------------------
class ImageQualityAnalyzer:
    @staticmethod
    def analyze(image: np.ndarray) -> Dict[str, Any]:
        if image is None or image.size == 0:
            return {"error": "empty image"}
        h, w = image.shape[:2]
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        gray_f = gray.astype(np.float32)

        brightness = float(np.mean(gray_f))
        contrast = float(np.std(gray_f))
        laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

        blurred = cv2.GaussianBlur(gray, (5,5), 0)
        noise = float(np.std(gray_f - blurred.astype(np.float32)))

        edges = cv2.Canny(gray, 50, 150)
        edge_density = float(np.count_nonzero(edges) / edges.size)

        if image.ndim == 3:
            hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
            saturation = float(np.mean(hsv[:,:,1]))
        else:
            saturation = 0.0

        skew_angle = 0.0
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        coords = np.column_stack(np.where(binary > 0))
        if len(coords) >= 10:
            angle = cv2.minAreaRect(coords)[-1]
            if angle < -45:
                angle = 90 + angle
            elif angle > 45:
                angle = angle - 90
            skew_angle = float(angle)

        text_density = float(np.count_nonzero(binary) / binary.size)

        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        heights = []
        for cnt in contours:
            _, _, cw, ch = cv2.boundingRect(cnt)
            if ch > 5 and cw > 3:
                heights.append(ch)
        mean_char_height = float(np.mean(heights)) if heights else 0.0

        if contours:
            total_area = sum(cv2.contourArea(c) for c in contours)
            foreground_ratio = float(total_area / (w*h))
        else:
            foreground_ratio = 0.0

        return {
            "width": w,
            "height": h,
            "megapixels": round(w*h/1e6, 3),
            "channels": image.shape[2] if image.ndim == 3 else 1,
            "mean_brightness": round(brightness, 2),
            "contrast": round(contrast, 2),
            "laplacian_variance": round(laplacian_var, 2),
            "blur_score": round(laplacian_var, 2),
            "noise_std": round(noise, 2),
            "edge_density": round(edge_density, 4),
            "saturation": round(saturation, 2),
            "saturated_pixel_ratio": round(float(np.count_nonzero(gray >= 245) + np.count_nonzero(gray <= 10)) / gray.size, 4),
            "skew_angle": round(skew_angle, 2),
            "text_density": round(text_density, 4),
            "mean_char_height": round(mean_char_height, 2),
            "foreground_ratio": round(foreground_ratio, 4),
            "background_variance": round(float(np.var(gray_f[binary == 0])), 2) if np.any(binary == 0) else 0.0,
            "orientation": 0,
        }

# ----------------------------------------------------------------------
# Pré-processamento Adaptativo
# ----------------------------------------------------------------------
class Preprocessor:
    ALL_VARIANTS = [
        "grayscale_denoise_contrast",
        "grayscale_clahe_sharpen",
        "adaptive_threshold",
        "otsu",
        "binarize_morphology",
        "upscale_sharpen_threshold",
        "deskew_contrast_binarize",
        "small_text_enhance",
        "large_text_normalize",
    ]

    def __init__(self, config: EngineConfig):
        self.config = config
        self._gray_cache = {}

    def load_and_resize(self, image_path: Path) -> Tuple[np.ndarray, Dict[str, Any]]:
        if not image_path.exists():
            raise FileNotFoundError(f"Imagem não encontrada: {image_path}")
        image = cv2.imread(str(image_path))
        if image is None:
            raise ValueError(f"Não foi possível carregar: {image_path}")
        original_h, original_w = image.shape[:2]
        if original_h < self.config.min_image_dimension or original_w < self.config.min_image_dimension:
            raise ValueError(f"Imagem muito pequena: {original_w}x{original_h}")
        meta = {"original_dimensions": f"{original_w}x{original_h}",
                "processed_dimensions": f"{original_w}x{original_h}",
                "scale_factor": 1.0}
        max_dim = self.config.max_image_dimension
        if max(original_w, original_h) > max_dim:
            scale = max_dim / max(original_w, original_h)
            new_w = max(1, int(original_w * scale))
            new_h = max(1, int(original_h * scale))
            image = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)
            meta["processed_dimensions"] = f"{new_w}x{new_h}"
            meta["scale_factor"] = scale
        return image, meta

    def get_adaptive_variants(self, quality: Dict[str, Any]) -> List[str]:
        if self.config.enable_all_variants:
            return list(self.ALL_VARIANTS)
        if self.config.preprocessing_variant != "auto":
            return [self.config.preprocessing_variant]

        mode = self.config.strategy_mode.lower()
        chosen = ["grayscale_denoise_contrast"]
        contrast = quality.get("contrast", 50)
        brightness = quality.get("mean_brightness", 128)
        noise = quality.get("noise_std", 0)
        blur = quality.get("laplacian_variance", 0)
        skew = quality.get("skew_angle", 0)
        text_density = quality.get("text_density", 0)
        char_h = quality.get("mean_char_height", 0)

        if contrast < 60 or brightness < 80 or brightness > 180:
            chosen.append("grayscale_clahe_sharpen")
        if noise > 15:
            chosen.append("adaptive_threshold")
        if blur < 50:
            chosen.append("grayscale_clahe_sharpen")
            chosen.append("upscale_sharpen_threshold")
        if abs(skew) > 0.5:
            chosen.append("deskew_contrast_binarize")
        if text_density > 0.1 and contrast < 80:
            chosen.append("otsu")
        if text_density > 0.2:
            chosen.append("adaptive_threshold")
        if char_h:
            if char_h < self.config.small_text_threshold:
                chosen.append("small_text_enhance")
            elif char_h > self.config.large_text_threshold:
                chosen.append("large_text_normalize")

        if mode == "fast":
            chosen = chosen[:2]
        elif mode == "balanced":
            chosen = chosen[:4] if len(chosen) > 1 else chosen
        elif mode == "accuracy":
            chosen = list(dict.fromkeys(chosen + ["otsu", "adaptive_threshold", "small_text_enhance"]))
        elif mode == "full_analysis":
            chosen = list(self.ALL_VARIANTS)

        seen = set()
        unique = []
        for v in chosen:
            if v not in seen:
                seen.add(v)
                unique.append(v)
        return unique[:9] if unique else ["grayscale_denoise_contrast"]

    def _get_gray(self, img: np.ndarray) -> np.ndarray:
        key = id(img)
        if key not in self._gray_cache:
            self._gray_cache[key] = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        return self._gray_cache[key]

    def process(self, image: np.ndarray, variant: str) -> np.ndarray:
        v = variant.lower()
        gray = self._get_gray(image)
        if "denoise" in v or "contrast" in v:
            denoised = cv2.fastNlMeansDenoising(gray, None, 10, 7, 21)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
            return clahe.apply(denoised)
        elif "clahe" in v or "sharpen" in v:
            clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8,8))
            enhanced = clahe.apply(gray)
            kernel = np.array([[0,-1,0],[-1,5,-1],[0,-1,0]])
            return cv2.filter2D(enhanced, -1, kernel)
        elif "adaptive" in v:
            return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)
        elif "otsu" in v:
            blur = cv2.GaussianBlur(gray, (5,5), 0)
            _, binary = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            return binary
        elif "morphology" in v:
            _, binary = cv2.threshold(gray, 127, 255, cv2.THRESH_BINARY)
            kernel = np.ones((2,2), np.uint8)
            cleaned = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
            cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, kernel)
            return cleaned
        elif "upscale" in v:
            h, w = gray.shape
            up = cv2.resize(gray, (w*2, h*2), interpolation=cv2.INTER_CUBIC)
            kernel = np.array([[0,-1,0],[-1,5,-1],[0,-1,0]])
            sharp = cv2.filter2D(up, -1, kernel)
            _, binary = cv2.threshold(sharp, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            return binary
        elif "deskew" in v:
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            coords = np.column_stack(np.where(binary > 0))
            if len(coords) < 10:
                return gray
            angle = cv2.minAreaRect(coords)[-1]
            if angle < -45: angle = 90 + angle
            elif angle > 45: angle = angle - 90
            if abs(angle) > 0.5:
                h, w = gray.shape
                center = (w//2, h//2)
                M = cv2.getRotationMatrix2D(center, angle, 1.0)
                gray = cv2.warpAffine(gray, M, (w,h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
            enhanced = clahe.apply(gray)
            _, binary = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            return binary
        elif "small" in v:
            h, w = gray.shape
            scale = self.config.upscale_factor
            up = cv2.resize(gray, (int(w*scale), int(h*scale)), interpolation=cv2.INTER_LANCZOS4)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
            enhanced = clahe.apply(up)
            kernel = np.array([[0,-0.5,0],[-0.5,3,-0.5],[0,-0.5,0]])
            return cv2.filter2D(enhanced, -1, kernel)
        elif "large" in v:
            h, w = gray.shape
            scale = self.config.downscale_factor
            down = cv2.resize(gray, (int(w*scale), int(h*scale)), interpolation=cv2.INTER_AREA)
            denoised = cv2.fastNlMeansDenoising(down, None, 5, 7, 21)
            clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8,8))
            return clahe.apply(denoised)
        else:
            return gray

# ----------------------------------------------------------------------
# Calibração de Confiança
# ----------------------------------------------------------------------
class ConfidenceCalibration:
    @staticmethod
    def calibrate(raw_confidence: float) -> Dict[str, Any]:
        raw = max(0.0, min(100.0, raw_confidence))
        normalized = raw / 100.0
        calibrated = 100.0 * (1.0 - math.exp(-raw / 55.0))
        calibrated = min(100.0, max(0.0, calibrated))
        return {
            "raw_confidence": round(raw, 3),
            "normalized_confidence": round(normalized, 4),
            "calibrated_confidence": round(calibrated, 3),
            "calibration_status": "heuristic",
        }

# ----------------------------------------------------------------------
# Reconstrução Espacial de Texto
# ----------------------------------------------------------------------
class TextReconstructor:
    @staticmethod
    def reconstruct_from_detections(detections: List[OCRDetection]) -> str:
        if not detections:
            return ""
        if len(detections) == 1:
            return detections[0].text.strip()
        dets = sorted(detections, key=lambda d: (d.center[1], d.center[0]))
        lines = []
        current_line = [dets[0]]
        line_y_sum = dets[0].center[1]
        line_h_sum = dets[0].height if dets[0].height > 0 else 20
        for det in dets[1:]:
            y = det.center[1]
            h = det.height if det.height > 0 else 20
            tolerance = (line_h_sum / max(1, len(current_line))) * 0.5 + h * 0.5
            if abs(y - (line_y_sum / len(current_line))) <= max(20, tolerance):
                current_line.append(det)
                line_y_sum += y
                line_h_sum += h
            else:
                lines.append(current_line)
                current_line = [det]
                line_y_sum = y
                line_h_sum = h
        if current_line:
            lines.append(current_line)
        result_lines = []
        for line in lines:
            line_sorted = sorted(line, key=lambda d: d.center[0])
            line_text = ' '.join(d.text.strip() for d in line_sorted)
            result_lines.append(line_text)
        return '\n'.join(result_lines).strip()

# ----------------------------------------------------------------------
# Quality Scorer
# ----------------------------------------------------------------------
class QualityScorer:
    def __init__(self, config: EngineConfig):
        self.config = config
        total = sum(config.quality_weights.values())
        if total <= 0:
            n = len(config.quality_weights)
            self.weights = {k: 1.0/n for k in config.quality_weights}
        else:
            self.weights = {k: v/total for k, v in config.quality_weights.items()}

    def evaluate(self, best: VariantResult, all_results: List[VariantResult]) -> Dict[str, float]:
        if not best.text:
            return {k: 0.0 for k in self.weights} | {"final_score": 0.0}
        scores = {}
        scores["engine_confidence"] = best.confidence
        scores["consensus"] = self._consensus(best, all_results)
        scores["stability"] = self._stability(best, all_results)
        scores["structural"] = self._structural(best.text)
        scores["completeness"] = self._completeness(best, all_results)
        scores["plausibility"] = self._plausibility(best.text)
        scores["diacritic_preservation"] = self._diacritic_pres(best, all_results)
        scores["punctuation_preservation"] = self._punct_pres(best, all_results)
        scores["spatial_consistency"] = self._spatial(best)
        scores["line_structure"] = self._line_structure(best.text)
        final = sum(scores.get(k, 0.0) * self.weights.get(k, 0.0) for k in self.weights)
        penalty = self._anomaly_penalty(best.text)
        final = max(0.0, min(100.0, final - penalty))
        scores["final_score"] = round(final, 2)
        for k in scores:
            if k != "final_score":
                scores[k] = round(scores[k], 2)
        return scores

    def _consensus(self, best, results):
        others = [r for r in results if r is not best and r.text]
        if not others: return 50.0
        sims = [StringMetrics.similarity(best.text, r.text) for r in others]
        return float(np.mean(sims) * 100.0)

    def _stability(self, best, results):
        others = [r for r in results if r is not best and r.text]
        if not others: return 50.0
        th = self.config.similarity_threshold
        stable = sum(1 for r in others if StringMetrics.similarity(best.text, r.text) >= th)
        return (stable / len(others)) * 100.0

    def _structural(self, text):
        score = 0.0
        words = text.split()
        if words:
            normal = sum(1 for w in words if 2 <= len(w) <= 20)
            score += (normal / len(words)) * 50
        if text:
            space_ratio = text.count(' ') / len(text)
            if 0.05 <= space_ratio <= 0.3: score += 30
            elif space_ratio > 0: score += 15
        if len(set(text)) > 5: score += 20
        return min(100.0, score)

    def _completeness(self, best, results):
        if not best.text: return 0.0
        max_len = max((len(r.text) for r in results if r.text), default=1)
        length_score = (len(best.text) / max_len * 60) if max_len else 0
        det_count = len(best.detections)
        max_det = max((len(r.detections) for r in results if r.detections), default=1)
        det_score = (det_count / max_det * 40) if max_det else 0
        return min(100.0, length_score + det_score)

    def _plausibility(self, text):
        if not text: return 0.0
        alpha = sum(1 for c in text if c.isalpha())
        digit = sum(1 for c in text if c.isdigit())
        space = sum(1 for c in text if c.isspace())
        punct = len(text) - alpha - digit - space
        ratio_alpha = alpha / len(text)
        ratio_punct = punct / len(text)
        words = text.split()
        if not words: return 20.0
        avg_word_len = sum(len(w) for w in words) / len(words)
        score = 50.0
        if 0.6 <= ratio_alpha <= 0.95: score += 20
        if ratio_punct < 0.15: score += 15
        if 3.0 <= avg_word_len <= 12.0: score += 15
        return min(100.0, max(0.0, score))

    def _anomaly_penalty(self, text):
        penalty = 0.0
        words = text.split()
        if len(words) > 5:
            unique_ratio = len(set(words)) / len(words)
            if unique_ratio < 0.3: penalty += 20
        strange = sum(1 for c in text if ord(c) < 32 or (ord(c) > 126 and ord(c) < 160))
        if strange > 0: penalty += min(20, strange * 5)
        if len(text) > 0:
            digit_ratio = sum(1 for c in text if c.isdigit()) / len(text)
            if digit_ratio > 0.5: penalty += 15
        if words:
            fragments = sum(1 for w in words if len(w) == 1)
            if fragments / len(words) > 0.3: penalty += 15
        return min(50.0, penalty)

    def _diacritic_pres(self, best, results):
        if not results: return 1.0
        scores = []
        for r in results:
            if r.text:
                scores.append(StringMetrics.diacritic_metrics(best.text, r.text)["f1"])
        return float(np.mean(scores) * 100.0) if scores else 100.0

    def _punct_pres(self, best, results):
        if not results: return 1.0
        scores = []
        for r in results:
            if r.text:
                scores.append(StringMetrics.punctuation_metrics(best.text, r.text)["f1"])
        return float(np.mean(scores) * 100.0) if scores else 100.0

    def _spatial(self, best):
        if not best.detections: return 0.0
        centers = [d.center for d in best.detections]
        if len(centers) < 2: return 100.0
        sorted_centers = sorted(centers, key=lambda c: (c[1], c[0]))
        mismatches = sum(1 for i, c in enumerate(centers) if c != sorted_centers[i])
        return max(0.0, 100.0 - (mismatches / len(centers) * 100.0))

    def _line_structure(self, text):
        lines = text.split('\n')
        if not lines: return 0.0
        short = sum(1 for l in lines if len(l.strip()) < 2)
        return max(0.0, 100.0 - (short / len(lines) * 50))

# ----------------------------------------------------------------------
# Consenso Multivariante
# ----------------------------------------------------------------------
class ConsensusEngine:
    def __init__(self, config: EngineConfig):
        self.config = config
        self.normalizer = TextNormalizer(config)

    def select_best(self, results: List[VariantResult]) -> Tuple[VariantResult, Dict[str, Any]]:
        if not results:
            return VariantResult("", 0.0, "none"), {"selected_variant": "none", "reason": "no_results"}
        valid = [r for r in results if r.text and not r.error]
        if not valid:
            best = results[0]
            return best, {"selected_variant": best.variant, "reason": "fallback_first"}
        if len(valid) == 1:
            return valid[0], {"selected_variant": valid[0].variant, "reason": "only_one_result"}

        scored = []
        for r in valid:
            ev = self._evidence_score(r, valid)
            scored.append((ev["final_score"], r, ev))
        scored.sort(key=lambda x: x[0], reverse=True)
        best = scored[0][1]
        best_ev = scored[0][2]
        return best, {
            "selected_variant": best.variant,
            "reason": "highest_evidence_weighted_score",
            "evidence": best_ev,
            "token_consensus": self.token_consensus(best, valid),
            "all_evidence": [
                {"variant": r.variant, "final_score": ev["final_score"], "evidence": ev}
                for _, r, ev in scored
            ],
        }

    def _evidence_score(self, result, all_results):
        others = [r for r in all_results if r is not result]
        if others:
            sims = [StringMetrics.similarity(result.text, r.text) for r in others]
            consensus = float(np.mean(sims) * 100.0)
            stability = sum(1 for s in sims if s >= self.config.similarity_threshold) / len(sims) * 100.0
        else:
            consensus = 100.0; stability = 100.0

        structural = self._structural(result.text)
        max_len = max((len(r.text) for r in all_results), default=1)
        completeness = (len(result.text) / max_len * 100.0) if max_len else 0.0
        plausibility = self._plausibility(result.text)
        diacritic = self._diacritic_pres(result, all_results)
        punctuation = self._punct_pres(result, all_results)
        spatial = self._spatial(result)
        line_structure = self._line_structure(result.text)

        weights = self.config.quality_weights
        total = sum(weights.values()) if weights else 1.0
        w = {k: v/total for k, v in weights.items()} if total > 0 else {k: 1/len(weights) for k in weights}
        final = (
            result.confidence * w.get("engine_confidence", 0.18)
            + consensus * w.get("consensus", 0.15)
            + stability * w.get("stability", 0.10)
            + structural * w.get("structural", 0.12)
            + completeness * w.get("completeness", 0.12)
            + plausibility * w.get("plausibility", 0.08)
            + diacritic * w.get("diacritic_preservation", 0.08)
            + punctuation * w.get("punctuation_preservation", 0.07)
            + spatial * w.get("spatial_consistency", 0.05)
            + line_structure * w.get("line_structure", 0.05)
        )
        return {
            "engine_confidence": round(result.confidence, 2),
            "consensus": round(consensus, 2),
            "stability": round(stability, 2),
            "structural": round(structural, 2),
            "completeness": round(completeness, 2),
            "plausibility": round(plausibility, 2),
            "diacritic_preservation": round(diacritic, 2),
            "punctuation_preservation": round(punctuation, 2),
            "spatial_consistency": round(spatial, 2),
            "line_structure": round(line_structure, 2),
            "final_score": round(final, 2),
        }

    def token_consensus(self, best, all_results):
        best_tokens = best.text.split()
        result = []
        for idx, token in enumerate(best_tokens):
            variants = []
            for r in all_results:
                r_tokens = r.text.split()
                if r is best and idx < len(r_tokens):
                    variants.append({"variant": r.variant, "text": r_tokens[idx], "similarity": 1.0, "confidence": r.confidence})
                elif idx < len(r_tokens):
                    sim = StringMetrics.similarity(token, r_tokens[idx])
                    variants.append({"variant": r.variant, "text": r_tokens[idx], "similarity": sim, "confidence": r.confidence})
            support = sum(1 for v in variants if v.get("similarity", 0) >= self.config.similarity_threshold)
            stability = (support / len(all_results) * 100) if all_results else 0.0
            result.append({
                "token": token,
                "variants": variants,
                "support": support,
                "stability": round(stability, 2),
                "decision": token if support >= 2 else token,
            })
        return result

    def _structural(self, text):
        if not text: return 0.0
        words = text.split()
        score = 0.0
        if words:
            normal = sum(1 for w in words if 2 <= len(w) <= 20)
            score += (normal / len(words)) * 50
        if text:
            space_ratio = text.count(' ') / len(text)
            if 0.05 <= space_ratio <= 0.3: score += 30
            elif space_ratio > 0: score += 15
        if len(set(text)) > 5: score += 20
        return min(100.0, score)

    def _plausibility(self, text):
        if not text: return 0.0
        alpha = sum(1 for c in text if c.isalpha())
        if len(text) > 0 and alpha / len(text) < 0.3: return 30.0
        words = text.split()
        if len(words) > 3:
            if len(set(words)) / len(words) < 0.3: return 40.0
        return 80.0

    def _diacritic_pres(self, result, all_results):
        if not all_results: return 100.0
        scores = []
        for r in all_results:
            if r.text:
                scores.append(StringMetrics.diacritic_metrics(result.text, r.text)["f1"])
        return float(np.mean(scores) * 100.0) if scores else 100.0

    def _punct_pres(self, result, all_results):
        if not all_results: return 100.0
        scores = []
        for r in all_results:
            if r.text:
                scores.append(StringMetrics.punctuation_metrics(result.text, r.text)["f1"])
        return float(np.mean(scores) * 100.0) if scores else 100.0

    def _spatial(self, result):
        if not result.detections: return 0.0
        centers = [d.center for d in result.detections]
        if len(centers) < 2: return 100.0
        sorted_centers = sorted(centers, key=lambda c: (c[1], c[0]))
        mismatches = sum(1 for i, c in enumerate(centers) if c != sorted_centers[i])
        return max(0.0, 100.0 - (mismatches / len(centers) * 100.0))

    def _line_structure(self, text):
        lines = text.split('\n')
        if not lines: return 0.0
        short = sum(1 for l in lines if len(l.strip()) < 2)
        return max(0.0, 100.0 - (short / len(lines) * 50))

# ----------------------------------------------------------------------
# TextRecognizer (EasyOCR)
# ----------------------------------------------------------------------
class TextRecognizer:
    def __init__(self, config: EngineConfig):
        self.config = config
        self._reader = None
        self._lock = threading.Lock()

    def _get_reader(self):
        if self._reader is None:
            with self._lock:
                if self._reader is None:
                    self._reader = easyocr.Reader(
                        self.config.easyocr_languages,
                        gpu=self.config.easyocr_gpu,
                        verbose=self.config.easyocr_verbose,
                    )
        return self._reader

    def recognize(self, image: np.ndarray, variant: str = "") -> Tuple[str, float, List[OCRDetection], bool]:
        if self.config.ocr_engine != "easyocr":
            raise ValueError(f"Motor '{self.config.ocr_engine}' não suportado.")
        timed_out = False
        start = time.time()
        try:
            reader = self._get_reader()
            results = reader.readtext(image, detail=1, paragraph=self.config.easyocr_paragraph)
            detections = []
            texts = []
            confs = []
            for idx, item in enumerate(results):
                if len(item) >= 3 and item[1].strip():
                    bbox = item[0]
                    text = item[1]
                    conf = float(item[2])
                    det = OCRDetection(text=text, confidence=conf, bbox=bbox, variant=variant, index=idx)
                    detections.append(det)
                    texts.append(text)
                    confs.append(conf)
            text = TextReconstructor.reconstruct_from_detections(detections)
            avg_conf = (sum(confs)/len(confs)*100.0) if confs else 0.0
            elapsed = time.time() - start
            if elapsed > self.config.processing_timeout:
                timed_out = True
            return text.strip(), avg_conf, detections, timed_out
        except Exception as e:
            logger.error(f"Erro no EasyOCR: {e}")
            return "", 0.0, [], False

# ----------------------------------------------------------------------
# Cache
# ----------------------------------------------------------------------
class SimpleCache:
    def __init__(self, max_entries: int = 100):
        self.cache: Dict[str, Any] = {}
        self.order: List[str] = []
        self.max_entries = max_entries

    def get(self, key: str):
        if key in self.cache:
            self.order.remove(key)
            self.order.append(key)
            return self.cache[key]
        return None

    def put(self, key: str, value: Any):
        if key in self.cache:
            self.order.remove(key)
        elif len(self.order) >= self.max_entries:
            oldest = self.order.pop(0)
            del self.cache[oldest]
        self.cache[key] = value
        self.order.append(key)

    def make_key(self, image_path: Path, config: EngineConfig, image_bytes: Optional[bytes] = None) -> str:
        if image_bytes is None:
            image_bytes = image_path.read_bytes()
        image_hash = hashlib.sha256(image_bytes).hexdigest()
        config_dict = {
            "ocr_engine": config.ocr_engine,
            "preprocessing_variant": config.preprocessing_variant,
            "strategy_mode": config.strategy_mode,
            "easyocr_languages": list(config.easyocr_languages),
            "easyocr_gpu": config.easyocr_gpu,
            "easyocr_paragraph": config.easyocr_paragraph,
            "max_image_dimension": config.max_image_dimension,
            "min_image_dimension": config.min_image_dimension,
            "similarity_threshold": config.similarity_threshold,
            "early_stop_threshold": config.early_stop_threshold,
            "normalization_unicode": config.normalization_unicode,
            "calibration_status": config.calibration_status,
            "small_text_threshold": config.small_text_threshold,
            "large_text_threshold": config.large_text_threshold,
            "latency_budget_ms": config.latency_budget_ms,
        }
        config_hash = hashlib.sha256(json.dumps(config_dict, sort_keys=True).encode("utf-8")).hexdigest()
        return f"{image_hash}:{config_hash}:{ENGINE_VERSION}"

# ----------------------------------------------------------------------
# DiagnosticsReport
# ----------------------------------------------------------------------
@dataclass
class DiagnosticsReport:
    engine_version: str = ENGINE_VERSION
    schema_version: str = SCHEMA_VERSION
    timestamp: str = time.strftime("%Y-%m-%dT%H:%M:%S")
    image_name: str = ""
    image_path: str = ""
    original_dimensions: str = ""
    processed_dimensions: str = ""
    scale_factor: float = 1.0
    engine_used: str = "easyocr"
    preprocessing_variant: str = "unknown"
    strategy_mode: str = ""
    processing_time: float = 0.0
    timing_breakdown: Dict[str, float] = field(default_factory=dict)
    latency_status: str = ""
    latency_target_ms: float = 1700.0
    actual_latency_ms: float = 0.0
    latency_exceeded: bool = False
    budget_remaining_ms: float = 0.0
    text: str = ""
    engine_confidence: float = 0.0
    calibrated_confidence: float = 0.0
    confidence_calibration: Dict[str, Any] = field(default_factory=dict)
    quality_score: float = 0.0
    quality_components: Dict[str, float] = field(default_factory=dict)
    character_count: int = 0
    word_count: int = 0
    tokens: List[TokenInfo] = field(default_factory=list)
    detections: List[OCRDetection] = field(default_factory=list)
    all_variants_results: List[Dict[str, Any]] = field(default_factory=list)
    consensus_report: Dict[str, Any] = field(default_factory=dict)
    image_quality: Dict[str, Any] = field(default_factory=dict)
    warnings: List[Dict[str, str]] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    optimization_events: List[Dict[str, Any]] = field(default_factory=list)
    cache_hit: bool = False
    cache_miss: bool = False
    cache_entries: int = 0
    ground_truth_metrics: Optional[Dict[str, Any]] = None
    device_mode: str = "cpu"
    gpu_requested: bool = False
    gpu_available: bool = False

    def to_dict(self):
        data = asdict(self)
        data["tokens"] = [t.to_dict() for t in self.tokens]
        data["detections"] = [d.to_dict() for d in self.detections]
        return data

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    def summary(self):
        lines = [
            "=" * 60,
            "📊 DIAGNÓSTICO",
            "=" * 60,
            f"📷 Imagem: {self.image_name}",
            f"📏 Dimensões originais: {self.original_dimensions}",
            f"🔄 Dimensões processadas: {self.processed_dimensions}",
            f"⚙️ Engine: {self.engine_used}",
            f"🔧 Pré-processamento: {self.preprocessing_variant}",
            f"🧠 Estratégia: {self.strategy_mode}",
            f"⏱️ Tempo total: {self.processing_time:.3f}s",
            f"📝 Caracteres: {self.character_count}",
            f"📄 Palavras: {self.word_count}",
            f"🎯 Confiança bruta: {self.engine_confidence:.1f}%",
            f"📊 Quality Score: {self.quality_score:.1f}/100",
            f"⏱️ Latência status: {self.latency_status}",
            f"⏱️ Latência alvo: {self.latency_target_ms}ms",
            f"⏱️ Latência real: {self.actual_latency_ms:.1f}ms",
        ]
        if self.calibrated_confidence > 0:
            lines.append(f"📈 Confiança calibrada: {self.calibrated_confidence:.1f}%")
        if self.cache_hit:
            lines.append("⚡ Resultado obtido do cache")
        if self.warnings:
            lines.append("-" * 60)
            lines.append("⚠️ AVISOS:")
            for w in self.warnings:
                lines.append(f"  [{w.get('code','')}] {w.get('message','')}")
        if self.errors:
            lines.append("-" * 60)
            lines.append("❌ ERROS:")
            for e in self.errors:
                lines.append(f"  • {e}")
        lines.append("=" * 60)
        if not self.text:
            lines.append("⚠️ NENHUM TEXTO DETECTADO")
        return "\n".join(lines)

# ----------------------------------------------------------------------
# OCREngine (Orquestrador)
# ----------------------------------------------------------------------
class OCREngine:
    def __init__(self, config: Optional[EngineConfig] = None):
        self.config = config or EngineConfig()
        if self.config.cancel_event is None:
            self.config.cancel_event = threading.Event()
        configure_logging(self.config.log_level if hasattr(self.config, 'log_level') else "INFO")
        self.preprocessor = Preprocessor(self.config)
        self.recognizer = TextRecognizer(self.config)
        self.consensus = ConsensusEngine(self.config)
        self.scorer = QualityScorer(self.config)
        self.calibrator = ConfidenceCalibration()
        self.cache = SimpleCache(max_entries=self.config.cache_max_entries) if self.config.enable_cache else None

    def process(self, image_path: Path) -> DiagnosticsReport:
        image_path = Path(image_path)
        start_total = time.time()
        timing = {}
        cancel_event = self.config.cancel_event
        image_bytes = None
        cache_hit = False
        cache_miss = False

        # Cache
        if self.cache is not None and image_path.exists():
            image_bytes = image_path.read_bytes()
            cache_key = self.cache.make_key(image_path, self.config, image_bytes)
            cached = self.cache.get(cache_key)
            if cached is not None:
                cached.cache_hit = True
                cached.cache_miss = False
                return cached
            cache_miss = True

        # Load
        t0 = time.time()
        image, meta = self.preprocessor.load_and_resize(image_path)
        timing["load_ms"] = (time.time()-t0)*1000

        # Quality analysis
        t0 = time.time()
        image_quality = ImageQualityAnalyzer.analyze(image)
        timing["quality_analysis_ms"] = (time.time()-t0)*1000

        # Variants
        variants = self.preprocessor.get_adaptive_variants(image_quality)
        warnings = []
        errors = []
        optimization_events = []
        all_results = []
        deadline = start_total + (self.config.latency_budget_ms / 1000.0)
        global_deadline = start_total + self.config.processing_timeout
        best = None
        consensus_report = {}

        t0_ocr = time.time()
        for idx, variant in enumerate(variants):
            if cancel_event.is_set():
                warnings.append({"code": "CANCELLED", "message": "Processamento cancelado pelo usuário."})
                break
            now = time.time()
            if now > global_deadline:
                warnings.append({"code": "GLOBAL_TIMEOUT", "message": "Timeout global atingido."})
                break
            if idx > 0 and now > deadline and all_results:
                warnings.append({"code": "LATENCY_BUDGET_EXCEEDED", "message": "Orçamento de latência excedido, parando variantes."})
                break

            t_var_start = time.time()
            try:
                processed = self.preprocessor.process(image, variant)
                if cancel_event.is_set():
                    break
                text, confidence, detections, timed_out = self.recognizer.recognize(processed, variant)
                if timed_out:
                    warnings.append({"code": "OCR_TIMEOUT", "message": f"OCR da variante '{variant}' excedeu timeout."})
                var_result = VariantResult(
                    text=text.strip(),
                    confidence=confidence,
                    variant=variant,
                    detections=detections,
                    timing=(time.time()-t_var_start)*1000,
                )
                var_result.tokens = self._tokenize_detections(text, detections, variant)
                all_results.append(var_result)
            except Exception as e:
                logger.error(f"Erro na variante {variant}: {e}")
                errors.append(f"Variante {variant}: {e}")
                all_results.append(VariantResult("", 0.0, variant, error=str(e)))

            # Early stopping
            if idx >= 1 and self.config.enable_early_stopping and self._should_early_stop(all_results):
                optimization_events.append({"event": "EARLY_STOP", "after_variants": idx+1,
                                            "reason": "Evidência suficiente alcançada"})
                break

        timing["ocr_ms"] = (time.time()-t0_ocr)*1000

        # Consenso
        t0 = time.time()
        if all_results:
            best, consensus_report = self.consensus.select_best(all_results)
        else:
            best = VariantResult("", 0.0, "none")
        timing["consensus_ms"] = (time.time()-t0)*1000

        # Calibração
        t0 = time.time()
        calibration = self.calibrator.calibrate(best.confidence) if best.text else {
            "raw_confidence": 0.0, "normalized_confidence": 0.0,
            "calibrated_confidence": 0.0, "calibration_status": "heuristic"
        }
        timing["calibration_ms"] = (time.time()-t0)*1000

        # Quality
        t0 = time.time()
        quality_components = self.scorer.evaluate(best, all_results) if best.text else {"final_score": 0.0}
        quality_score = quality_components.get("final_score", 0.0)
        timing["scoring_ms"] = (time.time()-t0)*1000

        # Tokens and warnings
        t0 = time.time()
        tokens = best.tokens if best.tokens else self._tokenize_detections(best.text, best.detections, best.variant)
        warnings.extend(self._collect_warnings(best, all_results, image_quality))
        timing["diagnostics_ms"] = (time.time()-t0)*1000

        total_time = time.time() - start_total
        timing["total_ms"] = total_time*1000

        latency_ms = total_time*1000
        latency_exceeded = latency_ms > self.config.latency_budget_ms
        latency_status = "OPTIMAL"
        if latency_exceeded:
            latency_status = "WARNING" if latency_ms < self.config.latency_budget_ms*1.5 else "EXCEEDED"
        budget_remaining_ms = max(0.0, self.config.latency_budget_ms - latency_ms)

        report = DiagnosticsReport(
            image_name=image_path.name,
            image_path=str(image_path),
            original_dimensions=meta["original_dimensions"],
            processed_dimensions=meta["processed_dimensions"],
            scale_factor=meta["scale_factor"],
            engine_used=self.config.ocr_engine,
            preprocessing_variant=best.variant if best.variant else "unknown",
            strategy_mode=self.config.strategy_mode,
            processing_time=total_time,
            timing_breakdown=timing,
            latency_status=latency_status,
            latency_target_ms=self.config.latency_budget_ms,
            actual_latency_ms=latency_ms,
            latency_exceeded=latency_exceeded,
            budget_remaining_ms=budget_remaining_ms,
            text=best.text,
            engine_confidence=best.confidence,
            calibrated_confidence=calibration.get("calibrated_confidence", 0.0),
            confidence_calibration=calibration,
            quality_score=quality_score,
            quality_components=quality_components,
            character_count=len(best.text),
            word_count=len(best.text.split()) if best.text else 0,
            tokens=tokens,
            detections=best.detections,
            all_variants_results=[r.to_dict() for r in all_results],
            consensus_report=consensus_report,
            image_quality=image_quality,
            warnings=warnings,
            errors=errors,
            optimization_events=optimization_events,
            cache_hit=cache_hit,
            cache_miss=cache_miss,
            cache_entries=len(self.cache.cache) if self.cache else 0,
            device_mode="gpu" if self.config.easyocr_gpu else "cpu",
            gpu_requested=self.config.easyocr_gpu,
            gpu_available=False,
        )

        if self.cache is not None and not cache_hit:
            self.cache.put(cache_key, report)
        return report

    def _should_early_stop(self, results: List[VariantResult]) -> bool:
        valid = [r for r in results if r.text and not r.error]
        if len(valid) < 2:
            return False
        best, _ = self.consensus.select_best(valid)
        quality = self.scorer.evaluate(best, valid)
        conf = best.confidence
        consensus = quality.get("consensus", 0.0)
        stability = quality.get("stability", 0.0)
        final = quality.get("final_score", 0.0)
        th = self.config.early_stop_threshold * 100
        return conf >= th and consensus >= th and stability >= th and final >= th

    def _tokenize_detections(self, text, detections, variant=""):
        if not text:
            return []
        tokens = []
        for word in text.split():
            bbox = None
            conf = 0.0
            for d in detections:
                if d.text.strip() == word:
                    bbox = d.bbox
                    conf = d.confidence
                    break
            tokens.append(TokenInfo(text=word, length=len(word), is_alpha=word.isalpha(),
                                    is_numeric=word.isdigit(), variant=variant,
                                    confidence=conf, bbox=bbox))
        return tokens

    def _collect_warnings(self, best, all_results, image_quality):
        warnings = []
        if not best.text:
            warnings.append({"code": "NO_TEXT", "message": "Nenhum texto detectado."})
            return warnings
        if len(best.text) < 5:
            warnings.append({"code": "TEXT_TOO_SHORT", "message": "Texto muito curto."})
        if best.confidence < 50:
            warnings.append({"code": "LOW_CONFIDENCE", "message": f"Confiança baixa ({best.confidence:.1f}%)"})
        alpha = sum(1 for c in best.text if c.isalpha())
        if len(best.text) > 0 and alpha / len(best.text) < 0.3:
            warnings.append({"code": "LOW_ALPHA_RATIO", "message": "Baixa proporção alfabética."})
        if len(all_results) > 1:
            texts = [r.text for r in all_results if r.text]
            if len(set(texts)) == len(texts) and len(texts) > 1:
                warnings.append({"code": "VARIANT_DIVERGENCE", "message": "Divergência entre variantes."})
        if image_quality.get("laplacian_variance", 0) < 50:
            warnings.append({"code": "HIGH_BLUR", "message": "Imagem possivelmente desfocada."})
        if image_quality.get("contrast", 0) < 60:
            warnings.append({"code": "LOW_CONTRAST", "message": "Contraste baixo."})
        if image_quality.get("noise_std", 0) > 15:
            warnings.append({"code": "HIGH_NOISE", "message": "Ruído alto."})
        suspicious = self._suspicious_text(best.text)
        for code, msg in suspicious:
            warnings.append({"code": code, "message": msg})
        return warnings

    def _suspicious_text(self, text):
        warnings = []
        words = text.split()
        if len(words) > 5:
            if len(set(words)) / len(words) < 0.3:
                warnings.append(("REPETITIVE_OUTPUT", "Alta repetição de palavras."))
        strange = sum(1 for c in text if ord(c) < 32 or (ord(c) > 126 and ord(c) < 160))
        if strange > 0:
            warnings.append(("SUSPICIOUS_CHARACTERS", "Caracteres de controle/estranhos."))
        if len(text) > 0:
            digit_ratio = sum(1 for c in text if c.isdigit()) / len(text)
            if digit_ratio > 0.5:
                warnings.append(("EXCESSIVE_DIGITS", "Excesso de números."))
        if words:
            fragments = sum(1 for w in words if len(w) == 1)
            if fragments / len(words) > 0.3:
                warnings.append(("FRAGMENTED_TOKENS", "Muitos tokens de 1 caractere."))
        if len(set(text)) < 5 and len(text) > 5:
            warnings.append(("LOW_CHARACTER_DIVERSITY", "Baixa diversidade de caracteres."))
        return warnings

# ----------------------------------------------------------------------
# Utility functions
# ----------------------------------------------------------------------
def process_image(image_path: str, config: Optional[EngineConfig] = None) -> DiagnosticsReport:
    if MISSING_DEPS:
        raise ImportError(f"Dependências faltando: {', '.join(MISSING_DEPS)}")
    engine = OCREngine(config)
    return engine.process(Path(image_path))

def verificar_stack_ocr():
    print("=" * 60)
    print("VERIFICAÇÃO DO STACK OCR")
    print("=" * 60)
    deps = {
        "NumPy": "numpy" in globals(),
        "OpenCV": "cv2" in globals(),
        "EasyOCR": "easyocr" in globals(),
        "Pillow": "pillow" not in MISSING_DEPS,
    }
    for name, ok in deps.items():
        print(f"[{'OK' if ok else 'FALHA'}] {name}")
    if all(deps.values()):
        print("\nStack OCR limpo.")
        return True
    print("\nFaltam dependências. Instale com: pip install easyocr opencv-python numpy pillow")
    return False

def percentile(data: List[float], p: float) -> Optional[float]:
    if not data:
        return None
    s = sorted(data)
    n = len(s)
    if n == 1:
        return s[0]
    rank = p * (n - 1)
    lower = int(math.floor(rank))
    upper = int(math.ceil(rank))
    if lower == upper:
        return s[lower]
    weight = rank - lower
    return s[lower] * (1 - weight) + s[upper] * weight

def pearson_correlation(x: List[float], y: List[float]) -> Dict[str, Any]:
    if len(x) != len(y) or len(x) < 2:
        return {"value": None, "reason": "insufficient_sample_size"}
    if np.std(x) == 0 or np.std(y) == 0:
        return {"value": None, "reason": "zero_variance"}
    corr = float(np.corrcoef(x, y)[0, 1])
    return {"value": corr, "reason": "ok"}

def spearman_correlation(x: List[float], y: List[float]) -> Dict[str, Any]:
    if len(x) != len(y) or len(x) < 2:
        return {"value": None, "reason": "insufficient_sample_size"}
    rank_x = {v: i+1 for i, v in enumerate(sorted(set(x)))}
    rank_y = {v: i+1 for i, v in enumerate(sorted(set(y)))}
    rx = [rank_x[v] for v in x]
    ry = [rank_y[v] for v in y]
    if np.std(rx) == 0 or np.std(ry) == 0:
        return {"value": None, "reason": "zero_variance"}
    corr = float(np.corrcoef(rx, ry)[0, 1])
    return {"value": corr, "reason": "ok"}

def compute_tatu_efficiency_score(quality: float, latency_ms: float, cer: Optional[float] = None) -> float:
    if latency_ms <= 0:
        return 0.0
    quality_norm = max(0.0, min(100.0, quality)) / 100.0
    score = quality_norm / (latency_ms / 1000.0)
    if cer is not None:
        score *= (1.0 - cer)
    return round(score, 3)

# ----------------------------------------------------------------------
# Benchmark
# ----------------------------------------------------------------------
def run_benchmark(dataset_dir: str = "./datasets", config: Optional[EngineConfig] = None):
    if MISSING_DEPS:
        print("❌ Dependências faltando:", ", ".join(MISSING_DEPS))
        return
    dataset_path = Path(dataset_dir)
    input_dir = dataset_path / "input"
    gt_dir = dataset_path / "ground_truth"
    if not input_dir.exists():
        print(f"❌ Diretório de entrada não encontrado: {input_dir}")
        print("Crie datasets/input e datasets/ground_truth")
        return

    image_exts = [".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif"]
    images = []
    for ext in image_exts:
        images.extend(input_dir.glob(f"*{ext}"))
        images.extend(input_dir.glob(f"*{ext.upper()}"))
    images = sorted(set(images))
    if not images:
        print("❌ Nenhuma imagem encontrada.")
        return

    print("\n📊 BENCHMARK OCR ENGINE")
    print("=" * 60)

    import copy
    bench_config = copy.deepcopy(config) if config else EngineConfig()
    bench_config.strategy_mode = "full_analysis"
    bench_config.enable_all_variants = True
    bench_config.enable_early_stopping = False
    engine = OCREngine(bench_config)

    all_results = []
    variant_metrics = defaultdict(list)

    for i, img_path in enumerate(images, 1):
        print(f"\n[{i}/{len(images)}] {img_path.name}")
        try:
            result = engine.process(img_path)
            gt_text = None
            gt_file = gt_dir / f"{img_path.stem}.txt" if gt_dir.exists() else None
            if gt_file and gt_file.exists():
                gt_text = gt_file.read_text(encoding="utf-8").strip()

            gt_metrics = None
            if gt_text is not None:
                cer = StringMetrics.calculate_cer(gt_text, result.text)
                wer = StringMetrics.calculate_wer(gt_text, result.text)
                char_prf = StringMetrics.character_prf(gt_text, result.text)
                token_prf = StringMetrics.token_prf(gt_text, result.text)
                diacritic = StringMetrics.diacritic_metrics(gt_text, result.text)
                punct = StringMetrics.punctuation_metrics(gt_text, result.text)
                gt_metrics = {
                    "cer": cer["cer"],
                    "wer": wer["wer"],
                    "exact_match_raw": gt_text == result.text,
                    "exact_match_normalized": TextNormalizer().normalize_for_metrics(gt_text) == TextNormalizer().normalize_for_metrics(result.text),
                    "character_precision": char_prf["precision"],
                    "character_recall": char_prf["recall"],
                    "character_f1": char_prf["f1"],
                    "token_precision": token_prf["precision"],
                    "token_recall": token_prf["recall"],
                    "token_f1": token_prf["f1"],
                    "diacritic_precision": diacritic["precision"],
                    "diacritic_recall": diacritic["recall"],
                    "diacritic_f1": diacritic["f1"],
                    "diacritic_exact_match": diacritic["exact_match"],
                    "punctuation_precision": punct["precision"],
                    "punctuation_recall": punct["recall"],
                    "punctuation_f1": punct["f1"],
                    "punctuation_exact_match": punct["exact_match"],
                }

            for vr in result.all_variants_results:
                if vr.get("error"):
                    continue
                vname = vr["variant"]
                if gt_text is not None:
                    vcer = StringMetrics.calculate_cer(gt_text, vr["text"])["cer"]
                    vwer = StringMetrics.calculate_wer(gt_text, vr["text"])["wer"]
                    vchar = StringMetrics.character_prf(gt_text, vr["text"])["f1"]
                    vtoken = StringMetrics.token_prf(gt_text, vr["text"])["f1"]
                else:
                    vcer = vwer = vchar = vtoken = None
                variant_metrics[vname].append({
                    "confidence": vr["confidence"],
                    "quality": vr.get("quality", {}).get("final_score", 0.0),
                    "cer": vcer,
                    "wer": vwer,
                    "char_f1": vchar,
                    "token_f1": vtoken,
                    "time_ms": vr.get("timing", 0.0),
                })

            all_results.append({
                "image": img_path.name,
                "text": result.text,
                "ground_truth": gt_text,
                "confidence": result.engine_confidence,
                "quality_score": result.quality_score,
                "processing_time_ms": result.actual_latency_ms,
                "cache_hit": result.cache_hit,
                "early_stop": any(e.get("event") == "EARLY_STOP" for e in result.optimization_events),
                "metrics": gt_metrics,
                "warnings": result.warnings,
                "variant_results": result.all_variants_results,
            })
            print(f"  ⏱️ {result.actual_latency_ms:.0f}ms | 🎯 {result.engine_confidence:.1f}% | 📊 {result.quality_score:.1f}/100")
            if gt_metrics:
                print(f"  📏 CER: {gt_metrics['cer']:.4f} | WER: {gt_metrics['wer']:.4f} | Exact: {gt_metrics['exact_match_raw']}")
        except Exception as e:
            print(f"  ❌ Erro: {e}")
            all_results.append({"image": img_path.name, "error": str(e)})

    output_dir = Path("results")
    output_dir.mkdir(exist_ok=True)
    output_file = output_dir / "benchmark_results.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)
    print(f"\n💾 Resultados salvos em: {output_file}")

    successful = [r for r in all_results if "error" not in r]
    if not successful:
        print("Nenhum resultado bem-sucedido.")
        return

    latencies = [r["processing_time_ms"] for r in successful]
    confidences = [r["confidence"] for r in successful]
    qualities = [r["quality_score"] for r in successful]
    sla_pass = sum(1 for lat in latencies if lat <= 1700.0)
    sla_rate = sla_pass / len(latencies) * 100

    print("\n📊 RESUMO GLOBAL")
    print("=" * 60)
    print(f"✅ Processados: {len(successful)} | ❌ Falhas: {len(all_results)-len(successful)}")
    print(f"⏱️ Latência média: {np.mean(latencies):.1f}ms | mediana: {np.median(latencies):.1f}ms")
    for p in [50, 75, 90, 95, 99]:
        val = percentile(latencies, p/100.0)
        print(f"⏱️ P{p}: {val:.1f}ms" if val is not None else f"⏱️ P{p}: N/A")
    print(f"⏱️ Latência máxima: {max(latencies):.1f}ms")
    print(f"✅ SLA ≤1.7s: {sla_rate:.1f}%")
    print(f"🎯 Confiança média: {np.mean(confidences):.1f}%")
    print(f"📊 Quality Score médio: {np.mean(qualities):.1f}/100")

    with_gt = [r for r in successful if r.get("metrics")]
    if with_gt:
        def mean_metric(key):
            vals = [m[key] for m in with_gt if m.get(key) is not None]
            return np.mean(vals) if vals else None
        print("\n📏 MÉTRICAS COM GROUND TRUTH")
        print("-" * 60)
        print(f"Exact Match: {sum(1 for m in with_gt if m['metrics']['exact_match_raw'])/len(with_gt)*100:.1f}%")
        print(f"Exact Match normalizado: {sum(1 for m in with_gt if m['metrics']['exact_match_normalized'])/len(with_gt)*100:.1f}%")
        for key, label in [("cer", "CER médio"), ("wer", "WER médio"),
                           ("character_precision", "Char Precision"), ("character_recall", "Char Recall"),
                           ("character_f1", "Char F1"),
                           ("token_precision", "Token Precision"), ("token_recall", "Token Recall"),
                           ("token_f1", "Token F1"),
                           ("diacritic_precision", "Diacritic Precision"), ("diacritic_recall", "Diacritic Recall"),
                           ("diacritic_f1", "Diacritic F1"),
                           ("punctuation_precision", "Punct Precision"), ("punctuation_recall", "Punct Recall"),
                           ("punctuation_f1", "Punct F1")]:
            val = mean_metric(key)
            print(f"{label}: {val:.4f}" if val is not None else f"{label}: N/A")

        q_scores = [r["quality_score"] for r in with_gt]
        acc_scores = [1 - m["metrics"]["cer"] for m in with_gt]
        if len(q_scores) >= 2:
            corr = pearson_correlation(q_scores, acc_scores)
            print(f"\n📈 Correlação Quality × (1-CER): {corr['value']:.3f}" if corr['value'] is not None else "Correlação: N/A")
        else:
            print("\n📈 Correlação: N/A (poucos dados)")

    print("\n📋 MATRIZ DE VARIANTES")
    print("-" * 100)
    header = f"{'VARIANTE':<28} {'CONF':>6} {'QUALITY':>8} {'CER':>8} {'WER':>8} {'CharF1':>8} {'TokF1':>8} {'TIMEms':>8}"
    print(header)
    print("-" * 100)
    for v in Preprocessor.ALL_VARIANTS:
        entries = variant_metrics.get(v, [])
        if entries:
            conf = np.mean([e["confidence"] for e in entries])
            qual = np.mean([e["quality"] for e in entries])
            cer = np.mean([e["cer"] for e in entries if e["cer"] is not None]) if any(e["cer"] is not None for e in entries) else None
            wer = np.mean([e["wer"] for e in entries if e["wer"] is not None]) if any(e["wer"] is not None for e in entries) else None
            char_f1 = np.mean([e["char_f1"] for e in entries if e["char_f1"] is not None]) if any(e["char_f1"] is not None for e in entries) else None
            tok_f1 = np.mean([e["token_f1"] for e in entries if e["token_f1"] is not None]) if any(e["token_f1"] is not None for e in entries) else None
            t = np.mean([e["time_ms"] for e in entries])
            cer_str = f"{cer:.4f}" if cer is not None else "N/A"
            wer_str = f"{wer:.4f}" if wer is not None else "N/A"
            char_str = f"{char_f1:.4f}" if char_f1 is not None else "N/A"
            tok_str = f"{tok_f1:.4f}" if tok_f1 is not None else "N/A"
            print(f"{v:<28} {conf:>6.1f} {qual:>8.1f} {cer_str:>8} {wer_str:>8} {char_str:>8} {tok_str:>8} {t:>8.1f}")
        else:
            print(f"{v:<28} {'N/A':>6} {'N/A':>8} {'N/A':>8} {'N/A':>8} {'N/A':>8} {'N/A':>8} {'N/A':>8}")
    print("-" * 100)

# ----------------------------------------------------------------------
# Self-Test
# ----------------------------------------------------------------------
def run_self_test() -> bool:
    print("=" * 60)
    print("SELF-TEST")
    print("=" * 60)
    passed = 0
    total = 0

    def assert_equal(name, actual, expected):
        nonlocal passed, total
        total += 1
        if actual == expected:
            passed += 1
            print(f"[PASS] {name}")
        else:
            print(f"[FAIL] {name}: esperado {expected}, obtido {actual}")

    def assert_approx(name, actual, expected, tol=1e-6):
        nonlocal passed, total
        total += 1
        if abs(actual - expected) <= tol:
            passed += 1
            print(f"[PASS] {name}")
        else:
            print(f"[FAIL] {name}: esperado {expected}, obtido {actual}")

    dist = EditAlign.levenshtein_row("gato", "gatos")
    assert_equal("Levenshtein distância", dist, 1)
    assert_approx("Similaridade", StringMetrics.similarity("gato", "gatos"), 0.8, 1e-6)

    cer = StringMetrics.calculate_cer("computação", "computacao")
    assert_approx("CER normalizado", cer["cer"], 1/10, 1e-4)
    assert_approx("CER edit_distance", cer["edit_distance"], 1, 1e-4)

    wer = StringMetrics.calculate_wer("casa grande", "casa pequena")
    assert_approx("WER", wer["wer"], 1/2, 1e-4)

    token_prf = StringMetrics.token_prf("casa casa casa", "casa casa")
    assert_approx("Token PRF precision", token_prf["precision"], 1.0, 1e-4)
    assert_approx("Token PRF recall", token_prf["recall"], 2/3, 1e-4)

    char_prf = StringMetrics.character_prf("ação", "acao")
    assert_approx("Char precision", char_prf["precision"], 3/4, 1e-4)
    assert_approx("Char recall", char_prf["recall"], 3/4, 1e-4)

    diac = StringMetrics.diacritic_metrics("ação", "acao")
    assert_approx("Diacritic recall", diac["recall"], 0.0, 1e-4)
    diac2 = StringMetrics.diacritic_metrics("ação", "ação")
    assert_approx("Diacritic f1", diac2["f1"], 1.0, 1e-4)

    punct = StringMetrics.punctuation_metrics("Olá, Gustavo!", "Olá Gustavo.")
    assert_approx("Punctuation recall", punct["recall"], 0.5, 1e-4)

    norm = TextNormalizer(EngineConfig()).normalize("  Cão   de   guarda  ")
    assert_equal("Normalização espaços", norm, "Cão de guarda")

    vals = [1,2,3,4,5]
    p50 = percentile(vals, 0.5)
    assert_approx("Percentil 50", p50, 3.0, 1e-6)
    p95 = percentile(vals, 0.95)
    assert_approx("Percentil 95", p95, 4.8, 1e-6)

    corr = pearson_correlation([1,2,3], [2,4,6])
    assert_approx("Pearson", corr["value"], 1.0, 1e-6)

    print(f"\nResultado: {passed}/{total} testes passaram.")
    return passed == total

# ----------------------------------------------------------------------
# GUI Responsiva
# ----------------------------------------------------------------------
def run_test_interface():
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
    except ImportError:
        print("❌ tkinter não disponível.")
        return

    class TestInterface:
        def __init__(self):
            self.root = tk.Tk()
            self.root.title("OCR TATU'AI — Interface de Testes")
            self.root.geometry("1200x800")
            self.current_image_path = None
            self.current_result = None
            self.engine = OCREngine()
            self.queue = queue.Queue()
            self.processing = False
            self.cancel_event = threading.Event()
            self.engine.config.cancel_event = self.cancel_event
            self._setup_ui()
            self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        def _setup_ui(self):
            main_frame = ttk.Frame(self.root, padding=10)
            main_frame.pack(fill=tk.BOTH, expand=True)

            left_panel = ttk.Frame(main_frame, width=300)
            left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(0,10))
            left_panel.pack_propagate(False)

            ttk.Label(left_panel, text="OCR TATU'AI ENGINE", font=("Arial",14,"bold")).pack(pady=10)
            ttk.Button(left_panel, text="📂 SELECIONAR IMAGEM", command=self._select_image).pack(fill=tk.X, pady=5)
            self.image_info_label = ttk.Label(left_panel, text="Nenhuma imagem")
            self.image_info_label.pack(pady=5)

            ttk.Separator(left_panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)

            ttk.Label(left_panel, text="Estratégia:").pack(anchor=tk.W)
            self.strategy_var = tk.StringVar(value="balanced")
            for text, mode in [("Fast","fast"),("Balanced","balanced"),("Accuracy","accuracy"),("Full Analysis","full_analysis")]:
                ttk.Radiobutton(left_panel, text=text, variable=self.strategy_var, value=mode).pack(anchor=tk.W)

            ttk.Separator(left_panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)

            self.run_button = ttk.Button(left_panel, text="🔍 EXECUTAR OCR", command=self._run_ocr, state=tk.DISABLED)
            self.run_button.pack(fill=tk.X, pady=5)
            self.stop_button = ttk.Button(left_panel, text="⏹️ CANCELAR", command=self._cancel_ocr, state=tk.DISABLED)
            self.stop_button.pack(fill=tk.X, pady=5)
            self.progress = ttk.Progressbar(left_panel, mode="indeterminate")
            self.progress.pack(fill=tk.X, pady=5)

            ttk.Separator(left_panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)
            self.export_button = ttk.Button(left_panel, text="💾 EXPORTAR JSON", command=self._export_json, state=tk.DISABLED)
            self.export_button.pack(fill=tk.X, pady=5)

            right_panel = ttk.Frame(main_frame)
            right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

            self.notebook = ttk.Notebook(right_panel)
            self.notebook.pack(fill=tk.BOTH, expand=True)

            self.image_frame = ttk.Frame(self.notebook)
            self.notebook.add(self.image_frame, text="📷 Imagem")
            self.image_canvas = tk.Canvas(self.image_frame, bg="#f0f0f0")
            self.image_canvas.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

            self.text_frame = ttk.Frame(self.notebook)
            self.notebook.add(self.text_frame, text="📝 Texto")
            self.text_widget = tk.Text(self.text_frame, wrap=tk.WORD, font=("Consolas",11))
            self.text_widget.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

            self.metrics_frame = ttk.Frame(self.notebook)
            self.notebook.add(self.metrics_frame, text="📊 Métricas")
            self.metrics_text = tk.Text(self.metrics_frame, wrap=tk.WORD, font=("Consolas",11))
            self.metrics_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

            self.compare_frame = ttk.Frame(self.notebook)
            self.notebook.add(self.compare_frame, text="🔄 Variantes")
            self.compare_text = tk.Text(self.compare_frame, wrap=tk.WORD, font=("Consolas",10))
            self.compare_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

            self.status_var = tk.StringVar(value="Pronto")
            ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN).pack(side=tk.BOTTOM, fill=tk.X)

            self.root.after(100, self._poll_queue)

        def _select_image(self):
            if self.processing: return
            path = filedialog.askopenfilename(title="Selecionar imagem",
                filetypes=[("Imagens","*.png *.jpg *.jpeg *.bmp *.tiff *.tif"),("Todos","*.*")])
            if path:
                self.current_image_path = Path(path)
                self.image_info_label.config(text=f"📷 {self.current_image_path.name}")
                self.run_button.config(state=tk.NORMAL)
                self._show_image()
                self.status_var.set(f"Imagem carregada: {self.current_image_path.name}")

        def _show_image(self, draw_boxes=False):
            if not self.current_image_path: return
            pil_img = Image.open(self.current_image_path).convert("RGB")
            if draw_boxes and self.current_result and self.current_result.detections:
                draw = ImageDraw.Draw(pil_img)
                for det in self.current_result.detections:
                    if det.bbox:
                        pts = [(p[0], p[1]) for p in det.bbox]
                        draw.polygon(pts, outline="red", width=2)
                        draw.text((pts[0][0], pts[0][1]-10), f"{det.text[:10]} {det.confidence*100:.0f}%", fill="red")
            canvas_w = self.image_canvas.winfo_width()
            canvas_h = self.image_canvas.winfo_height()
            if canvas_w > 50 and canvas_h > 50:
                pil_img.thumbnail((canvas_w-20, canvas_h-20))
            self.photo = ImageTk.PhotoImage(pil_img)
            self.image_canvas.delete("all")
            self.image_canvas.create_image(canvas_w//2, canvas_h//2, image=self.photo, anchor=tk.CENTER)

        def _run_ocr(self):
            if self.processing or not self.current_image_path: return
            self.processing = True
            self.cancel_event.clear()
            self.engine.config.cancel_event = self.cancel_event
            self.engine.config.strategy_mode = self.strategy_var.get()
            self.run_button.config(state=tk.DISABLED)
            self.stop_button.config(state=tk.NORMAL)
            self.progress.start(10)
            self.status_var.set("Processando OCR...")
            thread = threading.Thread(target=self._worker_ocr, args=(self.current_image_path,), daemon=True)
            thread.start()

        def _worker_ocr(self, image_path):
            try:
                result = self.engine.process(image_path)
                self.queue.put(("success", result, None))
            except Exception as e:
                self.queue.put(("error", None, str(e)))

        def _cancel_ocr(self):
            self.cancel_event.set()
            self.queue.put(("cancel", None, "Cancelamento solicitado."))

        def _poll_queue(self):
            try:
                msg = self.queue.get_nowait()
                if msg[0] == "success":
                    self.current_result = msg[1]
                    self._display_result(self.current_result)
                    self.status_var.set("OCR concluído")
                    self._show_image(draw_boxes=True)
                elif msg[0] == "error":
                    messagebox.showerror("Erro", msg[2])
                    self.status_var.set(f"Erro: {msg[2]}")
                elif msg[0] == "cancel":
                    self.status_var.set(msg[2])
                self.processing = False
                self.progress.stop()
                self.run_button.config(state=tk.NORMAL if self.current_image_path else tk.DISABLED)
                self.stop_button.config(state=tk.DISABLED)
            except queue.Empty:
                pass
            self.root.after(100, self._poll_queue)

        def _display_result(self, result):
            self.text_widget.delete(1.0, tk.END)
            self.text_widget.insert(1.0, result.text if result.text else "(Nenhum texto detectado)")
            self.metrics_text.delete(1.0, tk.END)
            metrics = f"""
MÉTRICAS DO OCR
----------------
Imagem: {result.image_name}
Pré-processamento: {result.preprocessing_variant}
Estratégia: {result.strategy_mode}
Tempo: {result.actual_latency_ms:.0f}ms
Confiança bruta: {result.engine_confidence:.1f}%
Quality Score: {result.quality_score:.1f}/100
Latência status: {result.latency_status}

Timing:
"""
            for stage, t in result.timing_breakdown.items():
                metrics += f"  {stage}: {t:.1f}ms\n"
            metrics += "\nAvisos:\n" if result.warnings else "\n✅ Nenhum aviso\n"
            for w in result.warnings:
                metrics += f"  [{w.get('code','')}] {w.get('message','')}\n"
            self.metrics_text.insert(1.0, metrics)
            self.export_button.config(state=tk.NORMAL)
            self._display_variants(result)

        def _display_variants(self, result):
            self.compare_text.delete(1.0, tk.END)
            self.compare_text.insert(tk.END, "COMPARAÇÃO DE VARIANTES\n" + "="*50 + "\n\n")
            for v in result.all_variants_results:
                self.compare_text.insert(tk.END, f"VARIANTE: {v['variant']}\n")
                self.compare_text.insert(tk.END, f"Confiança: {v['confidence']:.1f}%\n")
                preview = v["text"][:200] + ("..." if len(v["text"])>200 else "")
                self.compare_text.insert(tk.END, f"Texto: {preview}\n\n")
            self.compare_text.insert(tk.END, "="*50 + "\n")
            self.compare_text.insert(tk.END, f"✅ SELECIONADO: {result.preprocessing_variant}\n")

        def _export_json(self):
            if not self.current_result: return
            path = filedialog.asksaveasfilename(title="Exportar diagnóstico", defaultextension=".json",
                                                filetypes=[("JSON","*.json")])
            if path:
                Path(path).write_text(self.current_result.to_json(), encoding="utf-8")
                messagebox.showinfo("Sucesso", f"Exportado para:\n{path}")

        def _on_close(self):
            self.cancel_event.set()
            self.root.destroy()

        def run(self):
            self.root.mainloop()

    app = TestInterface()
    app.run()

# ----------------------------------------------------------------------
# Console menu
# ----------------------------------------------------------------------
def main():
    print("""
╔══════════════════════════════════════════════════╗
║         OCR TATU'AI ENGINE v4.1                ║
╚══════════════════════════════════════════════════╝
  1. Processar imagem
  2. Interface gráfica
  3. Benchmark
  4. Verificar stack OCR
  5. Self-test
  0. Sair
""")
    config = EngineConfig()
    while True:
        choice = input("Escolha: ").strip()
        if choice == "1":
            path = input("Caminho da imagem: ").strip().strip('"')
            if not path: continue
            try:
                result = process_image(path, config)
                print("\n" + result.summary())
                print("\n📄 TEXTO RECONHECIDO:")
                print(result.text if result.text else "(nenhum texto)")
            except Exception as e:
                print(f"❌ Erro: {e}")
        elif choice == "2":
            run_test_interface()
        elif choice == "3":
            dataset_dir = input("Diretório do dataset (./datasets): ").strip() or "./datasets"
            run_benchmark(dataset_dir, config)
        elif choice == "4":
            verificar_stack_ocr()
        elif choice == "5":
            run_self_test()
        elif choice == "0":
            print("Saindo...")
            break
        else:
            print("Opção inválida.")

# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="OCR TATU'AI Engine")
    parser.add_argument("--image", type=str, help="Processar uma imagem")
    parser.add_argument("--gui", action="store_true", help="Abrir interface gráfica")
    parser.add_argument("--benchmark", action="store_true", help="Executar benchmark")
    parser.add_argument("--dataset", type=str, default="./datasets", help="Diretório do dataset")
    parser.add_argument("--verify", action="store_true", help="Verificar stack OCR")
    parser.add_argument("--self-test", action="store_true", help="Executar testes internos")
    parser.add_argument("--fast", action="store_true", help="Modo rápido")
    parser.add_argument("--accurate", action="store_true", help="Modo preciso")
    parser.add_argument("--balanced", action="store_true", help="Modo balanceado (padrão)")
    parser.add_argument("--max-latency", type=float, default=1700.0, help="Orçamento de latência ms")
    parser.add_argument("--all-variants", action="store_true", help="Testar todas as variantes")
    parser.add_argument("--no-cache", action="store_true", help="Desativar cache")
    parser.add_argument("--json", action="store_true", help="Saída JSON (com --image)")
    parser.add_argument("--cpu", action="store_true", help="Forçar CPU")
    parser.add_argument("--gpu", action="store_true", help="Solicitar GPU")
    args = parser.parse_args()

    if args.gui:
        run_test_interface()
    elif args.image:
        config = EngineConfig()
        if args.fast: config.strategy_mode = "fast"
        if args.accurate: config.strategy_mode = "accuracy"
        if args.balanced: config.strategy_mode = "balanced"
        if args.all_variants: config.enable_all_variants = True
        config.latency_budget_ms = args.max_latency
        config.enable_cache = not args.no_cache
        config.easyocr_gpu = args.gpu
        try:
            result = process_image(args.image, config)
            if args.json:
                print(result.to_json())
            else:
                print(result.summary())
                print("\n📄 TEXTO RECONHECIDO:")
                print(result.text if result.text else "(nenhum texto)")
        except Exception as e:
            print(f"❌ Erro: {e}")
            sys.exit(1)
    elif args.benchmark:
        config = EngineConfig()
        if args.fast: config.strategy_mode = "fast"
        if args.accurate: config.strategy_mode = "accuracy"
        config.enable_cache = not args.no_cache
        run_benchmark(args.dataset, config)
    elif args.verify:
        verificar_stack_ocr()
    elif args.self_test:
        ok = run_self_test()
        sys.exit(0 if ok else 1)
    else:
        main()
