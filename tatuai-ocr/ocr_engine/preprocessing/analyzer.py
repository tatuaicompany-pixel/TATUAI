from __future__ import annotations

from typing import Any, Dict

import cv2
import numpy as np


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
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        noise = float(np.std(gray_f - blurred.astype(np.float32)))
        edges = cv2.Canny(gray, 50, 150)
        edge_density = float(np.count_nonzero(edges) / edges.size)
        if image.ndim == 3:
            hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
            saturation = float(np.mean(hsv[:, :, 1]))
        else:
            saturation = 0.0
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        coords = np.column_stack(np.where(binary > 0))
        skew_angle = 0.0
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
        total_area = sum(cv2.contourArea(c) for c in contours) if contours else 0.0
        foreground_ratio = float(total_area / (w * h)) if w * h else 0.0
        bg_var = float(np.var(gray_f[binary == 0])) if np.any(binary == 0) else 0.0
        image_quality_score = ImageQualityAnalyzer.score(
            contrast, laplacian_var, noise, abs(skew_angle), brightness
        )
        return {
            "width": w,
            "height": h,
            "megapixels": round(w * h / 1e6, 3),
            "channels": image.shape[2] if image.ndim == 3 else 1,
            "mean_brightness": round(brightness, 2),
            "contrast": round(contrast, 2),
            "laplacian_variance": round(laplacian_var, 2),
            "blur_score": round(laplacian_var, 2),
            "noise_std": round(noise, 2),
            "edge_density": round(edge_density, 4),
            "saturation": round(saturation, 2),
            "saturated_pixel_ratio": round(
                float(np.count_nonzero(gray >= 245) + np.count_nonzero(gray <= 10)) / gray.size, 4
            ),
            "skew_angle": round(skew_angle, 2),
            "text_density": round(text_density, 4),
            "mean_char_height": round(mean_char_height, 2),
            "foreground_ratio": round(foreground_ratio, 4),
            "background_variance": round(bg_var, 2),
            "orientation": 0,
            "image_quality_score": image_quality_score,
        }

    @staticmethod
    def score(contrast: float, blur: float, noise: float, skew: float, brightness: float) -> float:
        contrast_s = min(100.0, contrast / 80.0 * 100.0)
        blur_s = min(100.0, blur / 200.0 * 100.0)
        noise_s = max(0.0, 100.0 - noise * 4.0)
        skew_s = max(0.0, 100.0 - abs(skew) * 8.0)
        bright_s = 100.0 - min(100.0, abs(brightness - 128.0) / 128.0 * 100.0)
        return round(0.25 * contrast_s + 0.25 * blur_s + 0.2 * noise_s + 0.15 * skew_s + 0.15 * bright_s, 2)
