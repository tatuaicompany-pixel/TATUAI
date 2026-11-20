from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ocr_engine.core.config import ENGINE_VERSION, SCHEMA_VERSION
from ocr_engine.core.jsonutil import json_safe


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

    def __post_init__(self) -> None:
        if self.bbox:
            xs = [p[0] for p in self.bbox]
            ys = [p[1] for p in self.bbox]
            self.width = max(xs) - min(xs)
            self.height = max(ys) - min(ys)
            self.area = self.width * self.height
            self.center = (sum(xs) / len(xs), sum(ys) / len(ys))

    def to_dict(self) -> Dict[str, Any]:
        return json_safe(asdict(self))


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

    def to_dict(self) -> Dict[str, Any]:
        return json_safe(asdict(self))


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
    motor: str = "easyocr"

    def to_dict(self) -> Dict[str, Any]:
        return json_safe({
            "text": self.text,
            "confidence": self.confidence,
            "variant": self.variant,
            "detections": [d.to_dict() for d in self.detections],
            "tokens": [t.to_dict() for t in self.tokens],
            "timing": self.timing,
            "quality": self.quality,
            "warnings": self.warnings,
            "error": self.error,
            "motor": self.motor,
        })


@dataclass
class DiagnosticsReport:
    engine_version: str = ENGINE_VERSION
    schema_version: str = SCHEMA_VERSION
    timestamp: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S"))
    image_name: str = ""
    image_path: str = ""
    request_file_name: str = ""
    original_dimensions: str = ""
    processed_dimensions: str = ""
    scale_factor: float = 1.0
    engine_used: str = "easyocr"
    ocr_version: str = ENGINE_VERSION
    motors_used: List[str] = field(default_factory=lambda: ["easyocr"])
    variants_used: List[str] = field(default_factory=list)
    selected_variant: str = "unknown"
    preprocessing_variant: str = "unknown"
    raw_text: str = ""
    raw_candidates: Dict[str, str] = field(default_factory=dict)
    confidence_type: str = "heuristic"
    cache_status: str = "DISABLED"
    language: Dict[str, Any] = field(default_factory=dict)
    primary_engine: str = "easyocr"
    fallback_engine: str = ""
    selected_motor: str = "easyocr"
    agreement: float = 0.0
    ocr_consistency: float = 0.0
    pages_processed: int = 1
    strategy_mode: str = ""
    processing_time: float = 0.0
    timing_breakdown: Dict[str, float] = field(default_factory=dict)
    latency_status: str = ""
    latency_target_ms: float = 1700.0
    actual_latency_ms: float = 0.0
    latency_ms: float = 0.0
    latency_exceeded: bool = False
    budget_remaining_ms: float = 0.0
    text: str = ""
    engine_confidence: float = 0.0
    calibrated_confidence: float = 0.0
    confidence_calibration: Dict[str, Any] = field(default_factory=dict)
    quality_score: float = 0.0
    quality_components: Dict[str, float] = field(default_factory=dict)
    image_quality_score: float = 0.0
    consensus_score: float = 0.0
    parsing_confidence: float = 0.0
    final_quality_score: float = 0.0
    character_count: int = 0
    word_count: int = 0
    tokens: List[TokenInfo] = field(default_factory=list)
    detections: List[OCRDetection] = field(default_factory=list)
    all_variants_results: List[Dict[str, Any]] = field(default_factory=list)
    consensus_report: Dict[str, Any] = field(default_factory=dict)
    image_quality: Dict[str, Any] = field(default_factory=dict)
    parsing: Dict[str, Any] = field(default_factory=dict)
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
    pdf_first_page_only: bool = False
    page_count: int = 1
    pages_total: int = 1
    pages: List[Dict[str, Any]] = field(default_factory=list)
    pdf_truncated: bool = False
    # Diagnóstico dos motores LENS NEXT: motor/modelos, preparo da página, blocos e linhas em ordem de leitura,
    # escrita (visual e Unicode), idioma, detecção de manuscrito e transformações do texto. Vazio sem LENS.
    lens: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["tokens"] = [t.to_dict() for t in self.tokens]
        data["detections"] = [d.to_dict() for d in self.detections]
        if not data.get("selected_variant"):
            data["selected_variant"] = data.get("preprocessing_variant") or "unknown"
        if not data.get("raw_text"):
            data["raw_text"] = data.get("text") or ""
        data["pages_processed"] = data.get("pages_processed") or data.get("page_count") or 1
        data["ocr_version"] = data.get("ocr_version") or self.engine_version
        return json_safe(data)

    def to_json(self, indent: int = 2) -> str:
        import json

        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    def summary(self) -> str:
        lines = [
            "=" * 60,
            "DIAGNOSTICO TATUAI OCR",
            "=" * 60,
            f"Imagem: {self.image_name}",
            f"Dimensoes originais: {self.original_dimensions}",
            f"Dimensoes processadas: {self.processed_dimensions}",
            f"Engine: {self.engine_used}",
            f"Pre-processamento: {self.preprocessing_variant}",
            f"Estrategia: {self.strategy_mode}",
            f"Tempo total: {self.processing_time:.3f}s",
            f"Caracteres: {self.character_count}",
            f"Palavras: {self.word_count}",
            f"Confianca bruta: {self.engine_confidence:.1f}%",
            f"Quality Score: {self.quality_score:.1f}/100",
            f"Latencia: {self.actual_latency_ms:.1f}ms ({self.latency_status})",
        ]
        if self.calibrated_confidence > 0:
            lines.append(f"Confianca calibrada: {self.calibrated_confidence:.1f}%")
        if self.cache_hit:
            lines.append("Resultado obtido do cache")
        if self.warnings:
            lines.append("-" * 60)
            lines.append("AVISOS:")
            for warning in self.warnings:
                lines.append(f"  [{warning.get('code', '')}] {warning.get('message', '')}")
        if self.errors:
            lines.append("-" * 60)
            lines.append("ERROS:")
            for error in self.errors:
                lines.append(f"  - {error}")
        lines.append("=" * 60)
        if not self.text:
            lines.append("NENHUM TEXTO DETECTADO")
        return "\n".join(lines)
