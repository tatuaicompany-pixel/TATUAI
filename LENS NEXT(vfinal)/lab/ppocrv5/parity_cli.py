"""Paridade de runtime: ONNX oficial (produto) × PaddlePaddle nativo, nos MESMOS pixels.

Três etapas (nenhuma instala nada; o runtime Paddle é o já existente da Fase 7):
    # 1) venv da aplicação: detecção + recortes + leituras ONNX (sem orientação de linha, sem bidi)
    python lab/ppocrv5/parity_cli.py dump --set .lab_runtime/ppocrv5_set --work .lab_runtime/ppocrv5_parity
    # 2) runtime Paddle nativo (venv-paddle312): mesmas imagens e mesmos recortes, entrada BGR
    <venv-paddle312>/python lab/ppocrv5/parity_cli.py native --work .lab_runtime/ppocrv5_parity
    # 3) qualquer venv: comparação
    python lab/ppocrv5/parity_cli.py compare --work .lab_runtime/ppocrv5_parity --out reports/ppocrv5/<run>/parity

Detecção comparada por IoU das caixas (retângulo envolvente); reconhecimento comparado texto a texto no MESMO recorte.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PER_SCRIPT = 8  # imagens por reconhecedor (partição B, fonte 1, variantes limpa e foto)


def imread(path) -> "np.ndarray | None":
    """cv2.imread não abre caminhos não ASCII no Windows (ex.: "Área de Trabalho") e devolve None."""
    import cv2
    import numpy as np

    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def imwrite(path, image, params=()) -> None:
    import cv2

    ok, buffer = cv2.imencode(Path(path).suffix or ".png", image, list(params))
    if not ok:
        raise OSError(f"falha ao codificar {path}")
    buffer.tofile(str(path))


def cmd_dump(args) -> int:
    sys.path.insert(0, str(ROOT / "src"))
    import cv2

    from lens_next.paths import default_models_dir
    from lens_next.recognition.ppocrv5.manifest import DET_MODEL, RECOGNIZERS
    from lens_next.recognition.ppocrv5.onnx_ops import TextDetector, TextRecognizer, crop_line

    models = default_models_dir()
    manifest = json.loads((args.set / "manifest.json").read_text(encoding="utf-8"))
    chosen: dict[str, list[dict]] = defaultdict(list)
    for item in manifest["items"]:
        if (item["split"] == "B" and item["expected"] in args.keys and not item["line_scripts"]
                and "-f1-" in item["item"] and len(chosen[item["expected"]]) < args.per_script):
            chosen[item["expected"]].append(item)
    detector = TextDetector(models / DET_MODEL, threads=2)
    recognizers: dict[str, TextRecognizer] = {}
    crops_dir = args.work / "crops"
    crops_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for key, items in chosen.items():
        model_id = RECOGNIZERS[key].model_id
        recognizer = recognizers.setdefault(key, TextRecognizer(models / model_id, threads=2))
        for item in items:
            image_path = (args.set / item["path"]).resolve()
            bgr = imread(image_path)
            boxes = detector(bgr)
            entry = {"item": item["item"], "image": str(image_path), "rec_model": model_id,
                     "onnx_boxes": [b.points.tolist() for b in boxes], "crops": []}
            for index, box in enumerate(boxes):
                crop = crop_line(bgr, box.points)
                name = f"{item['item']}_{index}.png"
                imwrite(crops_dir / name, crop)
                reading = recognizer(crop)
                entry["crops"].append({"file": name, "onnx_text": reading.text, "onnx_conf": reading.confidence})
            out.append(entry)
            print("dump", item["item"], len(boxes), flush=True)
    (args.work / "dump.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def cmd_native(args) -> int:
    sys.path.insert(0, str(ROOT / "lab" / "htr"))
    import runtime_support  # contornos medidos da Fase 7 (caminho 8.3, DACL, oneDNN desligado)

    # Paridade só com pesos nativos JÁ em cache (regra do LAB: nenhum download de modelo sem autorização).
    os.environ["HF_HUB_OFFLINE"] = "1"
    runtime_support.prepare_paddle_runtime()
    import cv2
    from paddleocr import TextDetection, TextRecognition

    dump = json.loads((args.work / "dump.json").read_text(encoding="utf-8"))
    det_kwargs = dict(model_name="PP-OCRv5_mobile_det", device="cpu", enable_mkldnn=False, limit_side_len=64,
                      limit_type="min", thresh=0.3, box_thresh=0.6, unclip_ratio=1.5, max_side_limit=4000)
    try:
        detector = TextDetection(**det_kwargs)
    except TypeError:
        det_kwargs.pop("max_side_limit")
        detector = TextDetection(**det_kwargs)
    recognizers: dict[str, object] = {}
    for entry in dump:
        image = imread(entry["image"])  # BGR, como o PaddleOCR espera
        result = next(iter(detector.predict(image)))
        polys = result["dt_polys"]
        entry["native_boxes"] = [[[float(x), float(y)] for x, y in poly] for poly in polys]
        model = entry["rec_model"]
        if model not in recognizers:
            recognizers[model] = TextRecognition(model_name=model, device="cpu", enable_mkldnn=False)
        for crop in entry["crops"]:
            pixels = imread(args.work / "crops" / crop["file"])
            rec = next(iter(recognizers[model].predict(pixels)))
            crop["native_text"] = str(rec["rec_text"])
            crop["native_conf"] = float(rec["rec_score"])
        print("native", entry["item"], flush=True)
    try:
        import paddle
        import paddleocr
        versions = {"paddlepaddle": paddle.__version__, "paddleocr": paddleocr.__version__}
    except Exception:  # noqa: BLE001
        versions = {}
    (args.work / "native.json").write_text(json.dumps({"versions": versions, "det_kwargs": det_kwargs,
                                                       "items": dump}, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    return 0


def _iou(a, b) -> float:
    ax0, ay0, ax1, ay1 = min(p[0] for p in a), min(p[1] for p in a), max(p[0] for p in a), max(p[1] for p in a)
    bx0, by0, bx1, by1 = min(p[0] for p in b), min(p[1] for p in b), max(p[0] for p in b), max(p[1] for p in b)
    iw, ih = max(0.0, min(ax1, bx1) - max(ax0, bx0)), max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = iw * ih
    union = (ax1 - ax0) * (ay1 - ay0) + (bx1 - bx0) * (by1 - by0) - inter
    return inter / union if union else 0.0


def cmd_compare(args) -> int:
    sys.path.insert(0, str(ROOT / "lab"))
    from metrics import ItemResult, aggregate

    data = json.loads((args.work / "native.json").read_text(encoding="utf-8"))
    det_ious, det_matched, det_onnx, det_native = [], 0, 0, 0
    by_model: dict[str, list] = defaultdict(list)
    conf_diffs = []
    for entry in data["items"]:
        onnx_boxes, native_boxes = entry["onnx_boxes"], entry["native_boxes"]
        det_onnx += len(onnx_boxes)
        det_native += len(native_boxes)
        used = set()
        for box in onnx_boxes:
            best, best_index = 0.0, None
            for index, other in enumerate(native_boxes):
                if index in used:
                    continue
                value = _iou(box, other)
                if value > best:
                    best, best_index = value, index
            if best_index is not None and best >= 0.5:
                used.add(best_index)
                det_matched += 1
                det_ious.append(best)
        for crop in entry["crops"]:
            by_model[entry["rec_model"]].append(ItemResult(crop["file"], crop["native_text"], crop["onnx_text"]))
            conf_diffs.append(abs(crop["native_conf"] - crop["onnx_conf"]))
    recognition = {}
    for model, items in sorted(by_model.items()):
        agg = aggregate(items, scope=model)
        recognition[model] = {"crops": agg.items, "identical": sum(i.exact_match for i in items),
                              "divergence_cer": agg.cer_micro}
    all_items = [i for items in by_model.values() for i in items]
    report = {
        "versions_native": data.get("versions"), "det_kwargs": data.get("det_kwargs"),
        "detection": {"onnx_boxes": det_onnx, "native_boxes": det_native, "matched_iou_ge_0_5": det_matched,
                      "mean_iou": sum(det_ious) / len(det_ious) if det_ious else None,
                      "min_iou": min(det_ious) if det_ious else None},
        "recognition": {"crops": len(all_items), "identical": sum(i.exact_match for i in all_items),
                        "divergence_cer": aggregate(all_items).cer_micro,
                        "mean_abs_conf_diff": sum(conf_diffs) / len(conf_diffs) if conf_diffs else None,
                        "max_abs_conf_diff": max(conf_diffs) if conf_diffs else None, "by_model": recognition},
        "divergent_examples": [
            {"crop": c["file"], "native": c["native_text"], "onnx": c["onnx_text"]}
            for entry in data["items"] for c in entry["crops"] if c["native_text"] != c["onnx_text"]][:20],
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "parity.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "divergent_examples"}, ensure_ascii=False, indent=1))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    dump = sub.add_parser("dump")
    dump.add_argument("--set", type=Path, required=True)
    dump.add_argument("--work", type=Path, required=True)
    dump.add_argument("--keys", nargs="+", default=["latin", "cjk"],
                      help="reconhecedores comparados; só os que têm peso nativo em cache (sem download)")
    dump.add_argument("--per-script", type=int, default=PER_SCRIPT)
    native = sub.add_parser("native")
    native.add_argument("--work", type=Path, required=True)
    compare = sub.add_parser("compare")
    compare.add_argument("--work", type=Path, required=True)
    compare.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    return {"dump": cmd_dump, "native": cmd_native, "compare": cmd_compare}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
