from __future__ import annotations

from typing import Any, Callable, Dict, List, Tuple

import cv2
import numpy as np

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.exceptions import IngestionError, PreprocessingError
from ocr_engine.core.logging_setup import get_logger

logger = get_logger("preprocessing")


class Preprocessor:
    """Variantes nomeadas com despacho exato. Substring matching do baseline foi removido."""

    ALL_VARIANTS = [
        "raw",
        "grayscale",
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
    A_B_VARIANTS = [
        "raw",
        "grayscale",
        "grayscale_denoise_contrast",
        "grayscale_clahe_sharpen",
        "adaptive_threshold",
        "deskew_contrast_binarize",
    ]

    EXPERIMENTAL_VARIANTS = [
        "gaussian_blur",
        "median_blur",
        "bilateral",
    ]

    def __init__(self, config: EngineConfig):
        self.config = config
        self._handlers: Dict[str, Callable[[np.ndarray], np.ndarray]] = {
            "raw": self._raw,
            "grayscale": self._grayscale,
            "grayscale_denoise_contrast": self._denoise_contrast,
            "grayscale_clahe_sharpen": self._clahe_sharpen,
            "adaptive_threshold": self._adaptive,
            "otsu": self._otsu,
            "binarize_morphology": self._morphology,
            "upscale_sharpen_threshold": self._upscale,
            "deskew_contrast_binarize": self._deskew,
            "small_text_enhance": self._small,
            "large_text_normalize": self._large,
            "gaussian_blur": self._gaussian,
            "median_blur": self._median,
            "bilateral": self._bilateral,
        }

    def load_and_resize(self, image_path) -> Tuple[np.ndarray, Dict[str, Any]]:
        from pathlib import Path

        path = Path(image_path)
        if not path.exists():
            raise IngestionError(f"Imagem não encontrada: {path}")
        image = cv2.imread(str(path))
        if image is None:
            raise IngestionError(f"Não foi possível carregar: {path}")
        original_h, original_w = image.shape[:2]
        if original_h < self.config.min_image_dimension or original_w < self.config.min_image_dimension:
            raise IngestionError(f"Imagem muito pequena: {original_w}x{original_h}")
        meta = {
            "original_dimensions": f"{original_w}x{original_h}",
            "processed_dimensions": f"{original_w}x{original_h}",
            "scale_factor": 1.0,
        }
        max_dim = self.config.fast_max_dimension if self.config.strategy_mode == "fast" else self.config.max_image_dimension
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
            requested = self.config.preprocessing_variant
            if requested not in self._handlers:
                raise PreprocessingError(f"Variante desconhecida: {requested}")
            return [requested]

        mode = self.config.strategy_mode.lower()
        chosen: List[str] = []
        if self.config.include_raw_variant:
            chosen.append("raw")
        chosen.append("grayscale_denoise_contrast")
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
            chosen.extend(["grayscale_clahe_sharpen", "upscale_sharpen_threshold"])
        if abs(skew) > 0.5:
            chosen.append("deskew_contrast_binarize")
        if text_density > 0.1 and contrast < 80:
            chosen.append("otsu")
        if text_density > 0.2:
            chosen.append("adaptive_threshold")
        # Recibo sintético: canvas quase branco, poucas linhas, std global baixo.
        # Não exigir contraste alto — o outlier receipt tinha contrast=22 e density=0.012.
        sparse = text_density < 0.04
        if char_h:
            if char_h < self.config.small_text_threshold:
                chosen.append("small_text_enhance")
            elif char_h > self.config.large_text_threshold:
                chosen.append("large_text_normalize")

        unique = list(dict.fromkeys(chosen))
        if mode == "fast":
            good = (
                contrast >= 60
                and 80 <= brightness <= 180
                and blur >= 80
                and abs(skew) <= 1.0
                and noise <= 15
            )
            if sparse:
                keep = [v for v in unique if v in ("raw", "grayscale_denoise_contrast", "grayscale_clahe_sharpen", "small_text_enhance")]
                unique = (keep or unique)[:2]
            elif self.config.high_quality_skip_extra_variants and good and "raw" in unique:
                unique = ["raw"]
            else:
                unique = unique[:1]
        elif mode == "balanced":
            unique = unique[:4] if len(unique) > 1 else unique
        elif mode == "accuracy":
            unique = list(dict.fromkeys(unique + ["otsu", "adaptive_threshold", "small_text_enhance"]))
        elif mode == "full_analysis":
            unique = list(self.ALL_VARIANTS)

        return unique[:9] if unique else ["raw"]

    def process(self, image: np.ndarray, variant: str) -> np.ndarray:
        handler = self._handlers.get(variant)
        if handler is None:
            raise PreprocessingError(f"Variante desconhecida: {variant}")
        try:
            return handler(image)
        except PreprocessingError:
            raise
        except Exception as exc:
            logger.exception("Falha na variante %s", variant)
            raise PreprocessingError(f"Falha na variante {variant}: {exc}") from exc

    def _as_gray(self, img: np.ndarray) -> np.ndarray:
        return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img

    def _raw(self, img: np.ndarray) -> np.ndarray:
        return img

    def _grayscale(self, img: np.ndarray) -> np.ndarray:
        return self._as_gray(img)

    def _denoise_contrast(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        denoised = cv2.fastNlMeansDenoising(gray, None, 10, 7, 21)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        return clahe.apply(denoised)

    def _clahe_sharpen(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
        kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])
        return cv2.filter2D(enhanced, -1, kernel)

    def _adaptive(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)

    def _otsu(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        _, binary = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        return binary

    def _morphology(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        _, binary = cv2.threshold(gray, 127, 255, cv2.THRESH_BINARY)
        kernel = np.ones((2, 2), np.uint8)
        cleaned = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
        return cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, kernel)

    def _upscale(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        h, w = gray.shape
        up = cv2.resize(gray, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC)
        kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])
        sharp = cv2.filter2D(up, -1, kernel)
        _, binary = cv2.threshold(sharp, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        return binary

    def _deskew(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        coords = np.column_stack(np.where(binary > 0))
        if len(coords) >= 10:
            angle = cv2.minAreaRect(coords)[-1]
            if angle < -45:
                angle = 90 + angle
            elif angle > 45:
                angle = angle - 90
            if abs(angle) > 0.5:
                h, w = gray.shape
                center = (w // 2, h // 2)
                matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
                gray = cv2.warpAffine(gray, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
        _, binary = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        return binary

    def _small(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        h, w = gray.shape
        scale = self.config.upscale_factor
        up = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_LANCZOS4)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(up)
        kernel = np.array([[0, -0.5, 0], [-0.5, 3, -0.5], [0, -0.5, 0]])
        return cv2.filter2D(enhanced, -1, kernel)

    def _large(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        h, w = gray.shape
        scale = self.config.downscale_factor
        down = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        denoised = cv2.fastNlMeansDenoising(down, None, 5, 7, 21)
        clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
        return clahe.apply(denoised)

    def _gaussian(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        return cv2.GaussianBlur(gray, (5, 5), 0)

    def _median(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        return cv2.medianBlur(gray, 3)

    def _bilateral(self, img: np.ndarray) -> np.ndarray:
        gray = self._as_gray(img)
        return cv2.bilateralFilter(gray, 9, 75, 75)
