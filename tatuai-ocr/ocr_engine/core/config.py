from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional
import threading

ENGINE_VERSION = "5.4.0"
SCHEMA_VERSION = "3.3"  # + lens (motores LENS NEXT: blocos, linhas, escrita, idioma, preparo, manuscrito)

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
ALLOWED_DOCUMENT_EXTENSIONS = {".pdf"}
ALLOWED_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | ALLOWED_DOCUMENT_EXTENSIONS
STRATEGY_MODES = ("fast", "balanced", "accuracy", "full_analysis")


@dataclass
class EngineConfig:
    # "lens_next" = motores do LENS NEXT (PP-OCRv5 multiescrita → RapidOCR), com EasyOCR como reserva.
    # "easyocr" = pipeline legado de variantes + consenso, sem LENS.
    ocr_engine: str = "lens_next"
    lens_script_hint: str = "auto"  # "auto" ou chave de escrita do PP-OCRv5 (latin, cyrillic, arabic, korean...)
    lens_language_candidates: List[str] = field(default_factory=lambda: ["pt", "en", "es", "fr", "de", "it"])
    lens_preprocess: bool = True  # orientação da página (PP-LCNet) + autocontraste quando o contraste é baixo
    lens_detect_handwriting: bool = True
    lens_fallback_to_easyocr: bool = True  # LENS indisponível, com falha ou sem texto → variantes EasyOCR
    lens_compare_legacy_in_full_analysis: bool = True  # full_analysis também roda EasyOCR, só para comparação
    preprocessing_variant: str = "auto"
    enable_all_variants: bool = False
    strategy_mode: str = "balanced"
    latency_budget_ms: float = 1700.0
    processing_timeout: float = 30.0

    easyocr_languages: List[str] = field(default_factory=lambda: ["pt", "en"])
    easyocr_gpu: bool = False
    easyocr_verbose: bool = False
    easyocr_paragraph: bool = False

    tesseract_cmd: str = ""
    tesseract_lang: str = "por+eng"
    enable_secondary_backend: bool = False
    secondary_backend: str = "tesseract"
    secondary_quality_threshold: float = 40.0
    enable_trocr: bool = False
    enable_ensemble: bool = False
    use_tesseract_on_sparse: bool = True

    consensus_method: str = "weighted"
    min_text_length: int = 1
    similarity_threshold: float = 0.72
    early_stop_threshold: float = 0.85
    enable_early_stopping: bool = True

    quality_weights: Dict[str, float] = field(
        default_factory=lambda: {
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
        }
    )

    enable_diagnostics: bool = True
    save_diagnostics: bool = False
    log_level: str = "INFO"

    max_image_dimension: int = 4096
    min_image_dimension: int = 50
    max_upload_mb: int = 25

    enable_cache: bool = True
    cache_max_entries: int = 100

    normalization_case_fold: bool = False
    normalization_remove_accents: bool = False
    normalization_remove_punctuation: bool = False
    normalization_unicode: str = "NFC"

    small_text_threshold: int = 32
    large_text_threshold: int = 100
    upscale_factor: float = 2.0
    downscale_factor: float = 0.75

    calibration_enabled: bool = True
    calibration_status: str = "heuristic"

    gpu_requested: bool = False
    include_raw_variant: bool = True
    max_pdf_pages: int = 20
    fast_max_dimension: int = 1600
    high_quality_skip_extra_variants: bool = True

    cancel_event: Optional[threading.Event] = None

    def validate(self) -> None:
        from ocr_engine.core.exceptions import ConfigurationError

        if self.strategy_mode not in STRATEGY_MODES:
            raise ConfigurationError(
                f"strategy_mode inválido: {self.strategy_mode}. Use {STRATEGY_MODES}."
            )
        if self.max_image_dimension < self.min_image_dimension:
            raise ConfigurationError("max_image_dimension deve ser >= min_image_dimension.")
        if self.latency_budget_ms <= 0:
            raise ConfigurationError("latency_budget_ms deve ser positivo.")
