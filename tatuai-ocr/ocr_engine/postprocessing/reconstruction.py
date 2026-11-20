from __future__ import annotations

from typing import List

from ocr_engine.core.models import OCRDetection


class TextReconstructor:
    """Reconstrói linhas a partir de bounding boxes, não da ordem do motor."""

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
        line_h_sum = dets[0].height if dets[0].height > 0 else 20.0
        for det in dets[1:]:
            y = det.center[1]
            h = det.height if det.height > 0 else 20.0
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
            result_lines.append(" ".join(d.text.strip() for d in line_sorted))
        return "\n".join(result_lines).strip()
