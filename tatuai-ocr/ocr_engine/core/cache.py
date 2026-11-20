from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from ocr_engine.core.config import ENGINE_VERSION, EngineConfig


class SimpleCache:
    def __init__(self, max_entries: int = 100):
        self.cache: Dict[str, Any] = {}
        self.order: List[str] = []
        self.max_entries = max_entries

    def get(self, key: str):
        if key in self.cache:
            self.order.remove(key)
            self.order.append(key)
            return copy.deepcopy(self.cache[key])
        return None

    def put(self, key: str, value: Any) -> None:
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
            "include_raw_variant": config.include_raw_variant,
            "max_pdf_pages": config.max_pdf_pages,
            "fast_max_dimension": config.fast_max_dimension,
            "enable_secondary_backend": config.enable_secondary_backend,
            "secondary_backend": config.secondary_backend,
            "use_tesseract_on_sparse": config.use_tesseract_on_sparse,
            "lens_script_hint": config.lens_script_hint,
            "lens_language_candidates": list(config.lens_language_candidates),
            "lens_preprocess": config.lens_preprocess,
            "lens_detect_handwriting": config.lens_detect_handwriting,
            "lens_fallback_to_easyocr": config.lens_fallback_to_easyocr,
        }
        config_hash = hashlib.sha256(json.dumps(config_dict, sort_keys=True).encode("utf-8")).hexdigest()
        return f"{image_hash}:{config_hash}:{ENGINE_VERSION}"
