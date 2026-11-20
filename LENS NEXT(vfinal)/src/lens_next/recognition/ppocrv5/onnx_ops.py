"""Operadores ONNX dos modelos oficiais PP-OCRv5 (detecção, orientação e reconhecimento).

Pré e pós-processamento reproduzem o `inference.yml` oficial de cada modelo e a semântica do pipeline
OCR do PaddleOCR 3.x (PaddleX), para que o resultado seja comparável ao runtime Paddle nativo. A
paridade é medida em `lab/ppocrv5/parity_cli.py` (ver docs/ai/model-registry.md).

Todas as imagens são `numpy.ndarray` HxWx3 em **BGR** (convenção do PaddleOCR).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import yaml

# Parâmetros do detector usados pelo pipeline OCR do PaddleOCR 3.x para o PP-OCRv5
# (text_det_limit_side_len=64, limit_type=min, max_side_limit=4000, thresh=0.3, box_thresh=0.6,
# unclip_ratio=1.5). Os três últimos coincidem com o PostProcess do inference.yml do detector.
DET_LIMIT_SIDE_LEN = 64
DET_LIMIT_TYPE = "min"
DET_MAX_SIDE_LIMIT = 4000
REC_IMAGE_SHAPE = (3, 48, 320)


def _session(model_path: Path, threads: int | None = None):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.log_severity_level = 3  # avisos do conversor paddle2onnx não são erros
    options.inter_op_num_threads = 1
    if threads:
        options.intra_op_num_threads = threads
    return ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])


def _load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


# --------------------------------------------------------------------------------------------
# Detecção (DB)
# --------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class DetectedBox:
    points: np.ndarray  # (4, 2) float32, sentido horário a partir do canto superior esquerdo
    score: float


class TextDetector:
    def __init__(self, model_dir: Path, *, threads: int | None = None,
                 limit_side_len: int = DET_LIMIT_SIDE_LEN, limit_type: str = DET_LIMIT_TYPE,
                 max_side_limit: int = DET_MAX_SIDE_LIMIT):
        config = _load_yaml(model_dir / "inference.yml")
        post = config["PostProcess"]
        normalize = next(op["NormalizeImage"] for op in config["PreProcess"]["transform_ops"] if "NormalizeImage" in op)
        self.mean = np.array(normalize["mean"], dtype=np.float32).reshape(1, 1, 3)
        self.std = np.array(normalize["std"], dtype=np.float32).reshape(1, 1, 3)
        self.scale = np.float32(1.0 / 255.0)
        self.thresh = float(post["thresh"])
        self.box_thresh = float(post["box_thresh"])
        self.unclip_ratio = float(post["unclip_ratio"])
        self.max_candidates = int(post["max_candidates"])
        self.min_size = 3
        self.limit_side_len = limit_side_len
        self.limit_type = limit_type
        self.max_side_limit = max_side_limit
        self._session = _session(model_dir / "inference.onnx", threads)
        self._input = self._session.get_inputs()[0].name

    def _resize(self, image: np.ndarray) -> tuple[np.ndarray, int, int]:
        h, w = image.shape[:2]
        if self.limit_type == "max":
            ratio = self.limit_side_len / max(h, w) if max(h, w) > self.limit_side_len else 1.0
        else:  # "min"
            ratio = self.limit_side_len / min(h, w) if min(h, w) < self.limit_side_len else 1.0
        resize_h, resize_w = int(h * ratio), int(w * ratio)
        if max(resize_h, resize_w) > self.max_side_limit:
            ratio = self.max_side_limit / max(resize_h, resize_w)
            resize_h, resize_w = int(resize_h * ratio), int(resize_w * ratio)
        resize_h = max(int(round(resize_h / 32) * 32), 32)
        resize_w = max(int(round(resize_w / 32) * 32), 32)
        return cv2.resize(image, (resize_w, resize_h)), resize_h, resize_w

    def __call__(self, image: np.ndarray) -> list[DetectedBox]:
        src_h, src_w = image.shape[:2]
        resized, _, _ = self._resize(image)
        tensor = (resized.astype(np.float32) * self.scale - self.mean) / self.std
        tensor = tensor.transpose(2, 0, 1)[np.newaxis].astype(np.float32)
        pred = self._session.run(None, {self._input: tensor})[0][0, 0]
        bitmap = pred > self.thresh
        return self._boxes_from_bitmap(pred, bitmap, src_w, src_h)

    # -- pós-processamento DB (PaddleX DBPostProcess, box_type=quad, score_mode=fast) --
    def _boxes_from_bitmap(self, pred: np.ndarray, bitmap: np.ndarray, dest_w: int, dest_h: int) -> list[DetectedBox]:
        height, width = bitmap.shape
        contours, _ = cv2.findContours((bitmap * 255).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        boxes: list[DetectedBox] = []
        for contour in contours[: self.max_candidates]:
            points, sside = _mini_box(contour)
            if sside < self.min_size:
                continue
            points = np.array(points)
            score = _box_score_fast(pred, points.reshape(-1, 2))
            if self.box_thresh > score:
                continue
            expanded = _unclip(points, self.unclip_ratio)
            if expanded is None:
                continue
            box, sside = _mini_box(expanded.reshape(-1, 1, 2))
            if sside < self.min_size + 2:
                continue
            box = np.array(box)
            box[:, 0] = np.clip(np.round(box[:, 0] / width * dest_w), 0, dest_w)
            box[:, 1] = np.clip(np.round(box[:, 1] / height * dest_h), 0, dest_h)
            box = _order_clockwise(box.astype(np.float32))
            if np.linalg.norm(box[0] - box[1]) <= 3 or np.linalg.norm(box[0] - box[3]) <= 3:
                continue
            boxes.append(DetectedBox(points=box, score=float(score)))
        return boxes


def _mini_box(contour: np.ndarray) -> tuple[list[np.ndarray], float]:
    bounding = cv2.minAreaRect(contour)
    points = sorted(list(cv2.boxPoints(bounding)), key=lambda p: p[0])
    i1, i4 = (0, 1) if points[1][1] > points[0][1] else (1, 0)
    i2, i3 = (2, 3) if points[3][1] > points[2][1] else (3, 2)
    return [points[i1], points[i2], points[i3], points[i4]], min(bounding[1])


def _box_score_fast(bitmap: np.ndarray, box: np.ndarray) -> float:
    h, w = bitmap.shape[:2]
    box = box.copy()
    xmin = int(np.clip(np.floor(box[:, 0].min()), 0, w - 1))
    xmax = int(np.clip(np.ceil(box[:, 0].max()), 0, w - 1))
    ymin = int(np.clip(np.floor(box[:, 1].min()), 0, h - 1))
    ymax = int(np.clip(np.ceil(box[:, 1].max()), 0, h - 1))
    mask = np.zeros((ymax - ymin + 1, xmax - xmin + 1), dtype=np.uint8)
    box[:, 0] -= xmin
    box[:, 1] -= ymin
    cv2.fillPoly(mask, box.reshape(1, -1, 2).astype(np.int32), 1)
    return float(cv2.mean(bitmap[ymin: ymax + 1, xmin: xmax + 1], mask)[0])


def _polygon_area_length(points: np.ndarray) -> tuple[float, float]:
    x, y = points[:, 0].astype(np.float64), points[:, 1].astype(np.float64)
    area = 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))
    length = float(np.sum(np.hypot(np.roll(x, -1) - x, np.roll(y, -1) - y)))
    return area, length


def _unclip(box: np.ndarray, ratio: float) -> np.ndarray | None:
    import pyclipper

    area, length = _polygon_area_length(box)
    if length == 0:
        return None
    distance = area * ratio / length
    offset = pyclipper.PyclipperOffset()
    offset.AddPath(box.tolist(), pyclipper.JT_ROUND, pyclipper.ET_CLOSEDPOLYGON)
    expanded = offset.Execute(distance)
    if len(expanded) != 1:
        return None
    return np.array(expanded[0])


def _order_clockwise(points: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype=np.float32)
    s = points.sum(axis=1)
    rect[0] = points[np.argmin(s)]
    rect[2] = points[np.argmax(s)]
    rest = np.delete(points, (np.argmin(s), np.argmax(s)), axis=0)
    diff = np.diff(rest, axis=1)
    rect[1] = rest[np.argmin(diff)]
    rect[3] = rest[np.argmax(diff)]
    return rect


# --------------------------------------------------------------------------------------------
# Recorte de linha (PaddleX CropByPolys, det_box_type=quad)
# --------------------------------------------------------------------------------------------

def crop_line(image: np.ndarray, points: np.ndarray) -> np.ndarray:
    rect = cv2.minAreaRect(np.array(points).astype(np.int32))
    corners = sorted(list(cv2.boxPoints(rect)), key=lambda p: p[0])
    ia, id_ = (0, 1) if corners[1][1] > corners[0][1] else (1, 0)
    ib, ic = (2, 3) if corners[3][1] > corners[2][1] else (3, 2)
    box = np.array([corners[ia], corners[ib], corners[ic], corners[id_]], dtype=np.float32)
    width = int(max(np.linalg.norm(box[0] - box[1]), np.linalg.norm(box[2] - box[3])))
    height = int(max(np.linalg.norm(box[0] - box[3]), np.linalg.norm(box[1] - box[2])))
    width, height = max(width, 1), max(height, 1)
    target = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    matrix = cv2.getPerspectiveTransform(box, target)
    crop = cv2.warpPerspective(image, matrix, (width, height), borderMode=cv2.BORDER_REPLICATE,
                               flags=cv2.INTER_CUBIC)
    if crop.shape[0] / crop.shape[1] >= 1.5:
        crop = np.rot90(crop)
    return np.ascontiguousarray(crop)


# --------------------------------------------------------------------------------------------
# Classificadores de orientação (linha 0/180; página 0/90/180/270)
# --------------------------------------------------------------------------------------------

class _Classifier:
    def __init__(self, model_dir: Path, *, threads: int | None = None):
        config = _load_yaml(model_dir / "inference.yml")
        ops = config["PreProcess"]["transform_ops"]
        normalize = next(op["NormalizeImage"] for op in ops if "NormalizeImage" in op)
        self.mean = np.array(normalize["mean"], dtype=np.float32).reshape(1, 1, 3)
        self.std = np.array(normalize["std"], dtype=np.float32).reshape(1, 1, 3)
        self.scale = np.float32(normalize.get("scale", 1.0 / 255.0))
        self.labels = [str(label) for label in config["PostProcess"]["Topk"]["label_list"]]
        self._ops = ops
        self._session = _session(model_dir / "inference.onnx", threads)
        self._input = self._session.get_inputs()[0].name

    def _prepare(self, image: np.ndarray) -> np.ndarray:  # pragma: no cover - sobrescrito
        raise NotImplementedError

    def probabilities(self, images: list[np.ndarray]) -> np.ndarray:
        batch = np.stack([self._normalize(self._prepare(img)) for img in images]).astype(np.float32)
        return self._session.run(None, {self._input: batch})[0]

    def _normalize(self, image: np.ndarray) -> np.ndarray:
        return ((image.astype(np.float32) * self.scale - self.mean) / self.std).transpose(2, 0, 1)


class TextlineOrientation(_Classifier):
    """PP-LCNet_x0_25_textline_ori: linha a 0° ou 180°. Entrada redimensionada direto para 160×80."""

    def _prepare(self, image: np.ndarray) -> np.ndarray:
        size = next(op["ResizeImage"]["size"] for op in self._ops if "ResizeImage" in op)
        return cv2.resize(image, (int(size[0]), int(size[1])))

    def is_upside_down(self, crops: list[np.ndarray], batch: int = 16) -> list[bool]:
        flags: list[bool] = []
        for start in range(0, len(crops), batch):
            probs = self.probabilities(crops[start: start + batch])
            flags.extend(self.labels[int(row.argmax())] == "180_degree" for row in probs)
        return flags


class DocumentOrientation(_Classifier):
    """PP-LCNet_x1_0_doc_ori: página a 0/90/180/270 graus (lado menor → 256, recorte central 224)."""

    def _prepare(self, image: np.ndarray) -> np.ndarray:
        resize_short = next(op["ResizeImage"]["resize_short"] for op in self._ops if "ResizeImage" in op)
        crop = next(op["CropImage"]["size"] for op in self._ops if "CropImage" in op)
        h, w = image.shape[:2]
        percent = float(resize_short) / min(w, h)
        new_w, new_h = int(round(w * percent)), int(round(h * percent))
        resized = cv2.resize(image, (new_w, new_h))
        x0, y0 = (new_w - crop) // 2, (new_h - crop) // 2
        return resized[y0: y0 + crop, x0: x0 + crop]

    def classify(self, image: np.ndarray) -> tuple[int, float]:
        probs = self.probabilities([image])[0]
        index = int(probs.argmax())
        return int(self.labels[index]), float(probs[index])


# --------------------------------------------------------------------------------------------
# Reconhecimento (CTC)
# --------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class RecognizedText:
    text: str
    confidence: float  # média das probabilidades máximas dos caracteres emitidos (convenção PaddleOCR)


class TextRecognizer:
    def __init__(self, model_dir: Path, *, threads: int | None = None):
        config = _load_yaml(model_dir / "inference.yml")
        if config["PostProcess"]["name"] != "CTCLabelDecode":
            raise ValueError("Pós-processamento não suportado: " + str(config["PostProcess"]["name"]))
        characters = [str(c) for c in config["PostProcess"]["character_dict"]]
        self.characters = ["blank", *characters, " "]  # use_space_char=True, blank no índice 0
        self.image_shape = REC_IMAGE_SHAPE
        for op in config["PreProcess"]["transform_ops"]:
            if "RecResizeImg" in op:
                self.image_shape = tuple(op["RecResizeImg"]["image_shape"])
        self._session = _session(model_dir / "inference.onnx", threads)
        self._input = self._session.get_inputs()[0].name
        classes = self._session.get_outputs()[0].shape[-1]
        if isinstance(classes, int) and classes != len(self.characters):
            raise ValueError(f"Dicionário ({len(self.characters)}) não corresponde à saída do modelo ({classes}).")

    def _resize_norm(self, image: np.ndarray) -> np.ndarray:
        channels, height, width = self.image_shape
        h, w = image.shape[:2]
        max_wh_ratio = max(width / height, w / float(h))
        target_w = int(height * max_wh_ratio)
        resized_w = target_w if math.ceil(height * w / float(h)) > target_w else int(math.ceil(height * w / float(h)))
        resized = cv2.resize(image, (resized_w, height)).astype(np.float32)
        resized = resized.transpose(2, 0, 1) / 255.0
        resized = (resized - 0.5) / 0.5
        padded = np.zeros((channels, height, target_w), dtype=np.float32)
        padded[:, :, :resized_w] = resized
        return padded

    def probabilities(self, crop: np.ndarray) -> np.ndarray:
        tensor = self._resize_norm(crop)[np.newaxis]
        return self._session.run(None, {self._input: tensor})[0][0]

    def decode(self, probs: np.ndarray) -> RecognizedText:
        indices = probs.argmax(axis=-1)
        maxima = probs.max(axis=-1)
        keep = np.ones(len(indices), dtype=bool)
        keep[1:] = indices[1:] != indices[:-1]
        keep &= indices != 0
        chars = [self.characters[i] for i in indices[keep]]
        scores = maxima[keep]
        confidence = float(np.mean(scores)) if len(scores) else 0.0
        return RecognizedText("".join(chars), confidence)

    def __call__(self, crop: np.ndarray) -> RecognizedText:
        return self.decode(self.probabilities(crop))
