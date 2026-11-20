"""Avaliação com DADOS REAIS: corpus de 30 fotos (manuscrito, pt/en/es/fr) com ground truth do titular.

Uso (Windows, venv da aplicação):
    python lab/ppocrv5/corpus_eval.py --corpus corpus --out reports/ppocrv5/<run-id>/real_corpus

* Mesmo conjunto da Fase 7: os SHA256 das imagens são conferidos contra reports/htr/manifest.csv.
* Mesma pontuação da Fase 7 (lnx-bench-1): referência via lab/htr/corpus.read_reference, hipótese = blocos de
  `order_page` unidos por quebra de linha, CER micro estrito NFC (lab/metrics.py).
* Motores: `product` (preparo de página + PP-OCRv5 automático = caminho do produto), `v5-latin` (mesma configuração
  da Fase 7: detector mobile + reconhecedor latino, SEM orientação de linha/página, imagem original) e `v6` (RapidOCR ·
  PP-OCRv6 small, motor anterior). Comparação por item com a saída do Paddle NATIVO da
  Fase 7 (`ppocr-v5-latin-mobile`, reports/htr/phase7_per_sample.csv) — paridade de runtime em dados reais.
* Robustez de orientação: as 30 fotos giradas 90/180/270° (rotação exata, sem perda) passam pelo caminho do produto.

O corpus é MANUSCRITO: mede transferência para manuscrito e regressão, não a qualidade em impresso.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "lab"))
sys.path.insert(0, str(ROOT / "lab" / "htr"))

from PIL import Image  # noqa: E402

from corpus import audit, read_reference  # noqa: E402
from lens_next.acquisition.loader import open_document  # noqa: E402
from lens_next.config import Settings  # noqa: E402
from lens_next.layout import order_page  # noqa: E402
from lens_next.paths import default_models_dir  # noqa: E402
from lens_next.preprocessing import PagePreparer, recognition_input  # noqa: E402
from lens_next.quality import analyze_quality  # noqa: E402
from lens_next.recognition.engines.ppocrv5_engine import PpOcrV5Engine  # noqa: E402
from lens_next.recognition.engines.rapidocr_engine import RapidOcrEngine  # noqa: E402
from lens_next.recognition.ppocrv5.store import ModelStore  # noqa: E402
from metrics import ItemResult, aggregate  # noqa: E402

ROTATIONS = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}


def page_text(lines) -> str:
    return "\n".join(block.text for block in order_page(lines, 0, 0.80).blocks)


def load_page(path: Path) -> Image.Image:
    loaded = open_document(path, Settings().limits)
    return next(iter(loaded.pages())).image.copy()


def phase7_native() -> dict[str, str]:
    path = ROOT / "reports" / "htr" / "phase7_per_sample.csv"
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as handle:
        return {row["sample_id"]: row["hypothesis"] for row in csv.DictReader(handle)
                if row["engine"] == "ppocr-v5-latin-mobile" and row["strategy"] == "page"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--skip-rotations", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    corpus = audit(args.corpus, detect_language=False)
    expected = {}
    manifest = ROOT / "reports" / "htr" / "manifest.csv"
    if manifest.is_file():
        with manifest.open(encoding="utf-8") as handle:
            expected = {row["sample_id"]: (row["image_hash"], row["language"]) for row in csv.DictReader(handle)}
    store = ModelStore(default_models_dir())
    v5 = PpOcrV5Engine(store)
    v5.load("cpu")
    v5_phase7 = PpOcrV5Engine(store, use_textline_orientation=False)  # espelha a configuração nativa da Fase 7
    v5_phase7.load("cpu")
    v6 = RapidOcrEngine()
    v6.load("cpu")
    preparer = PagePreparer(store)
    native = phase7_native()

    records = []
    hash_matches = 0
    for row in sorted(corpus.rows, key=lambda r: r.sample_id):
        sid = str(row.sample_id)
        image_path = args.corpus / "images" / row.image_path
        same = expected.get(sid, (None, None))[0] == hashlib.sha256(image_path.read_bytes()).hexdigest()
        hash_matches += int(same)
        language = expected.get(sid, (None, "unknown"))[1]
        reference, _, _ = read_reference(args.corpus / "ground_truth" / row.ground_truth_path)
        page = load_page(image_path)
        variants = [(0, page)] + ([] if args.skip_rotations else [(angle, page.transpose(t)) for angle, t in ROTATIONS.items()])
        for angle, image in variants:
            plan = preparer.plan(image, analyze_quality(image))
            source = recognition_input(image, plan)
            modes = ("product", "v5-latin", "v6") if angle == 0 else ("product",)
            for mode in modes:
                engine = {"v6": v6, "v5-latin": v5_phase7}.get(mode, v5)
                hint = "latin" if mode == "v5-latin" else None
                rec_input = source if mode == "product" else image
                started = time.perf_counter()
                output = engine.recognize_page(rec_input, script_hint=hint)
                latency = (time.perf_counter() - started) * 1000
                text = page_text(output.lines)
                item = ItemResult(f"{sid}-{mode}-{angle}", reference, text)
                parity = None
                if mode == "v5-latin" and sid in native:
                    parity = ItemResult(f"{sid}-parity", native[sid], text)
                records.append({
                    "sample_id": sid, "language": language, "same_image_as_phase7": same, "rotation": angle,
                    "mode": mode, "cer": item.cer, "wer": item.wer, "f1": item.f1, "ref_chars": item.ref_chars,
                    "edits": item.chars.total, "latency_ms": round(latency, 1),
                    "orientation": plan.report.orientation_status, "rotation_applied": plan.report.rotation_degrees,
                    "orientation_conf": plan.report.orientation_confidence,
                    "script_status": output.script.status if output.script else None,
                    "script": output.script.script if output.script else None,
                    "native_vs_onnx_cer": parity.cer if parity else None,
                    "native_vs_onnx_exact": parity.exact_match if parity else None,
                    "_item": item,
                })
        print(f"amostra {sid} ok", flush=True)

    summary = {}
    for key in sorted({(r["mode"], r["rotation"]) for r in records}):
        rows = [r for r in records if (r["mode"], r["rotation"]) == key]
        agg = aggregate([r["_item"] for r in rows], scope=f"{key[0]}/{key[1]}")
        summary[f"{key[0]}@{key[1]}"] = {
            "items": agg.items, "cer_micro": agg.cer_micro, "wer_micro": agg.wer_micro, "f1_micro": agg.f1_micro,
            "exact_match_rate": agg.exact_match_rate,
            "latency_median_ms": statistics.median(r["latency_ms"] for r in rows),
            "orientation_applied": sum(r["orientation"] == "applied" for r in rows),
            "rotation_correct": sum(r["rotation_applied"] == r["rotation"] for r in rows),
        }
    parity_rows = [r for r in records if r["native_vs_onnx_cer"] is not None]
    summary["parity_native_vs_onnx"] = {
        "items": len(parity_rows),
        "exact": sum(bool(r["native_vs_onnx_exact"]) for r in parity_rows),
        "cer_micro_between_outputs": (sum(r["native_vs_onnx_cer"] * r["ref_chars"] for r in parity_rows) /
                                      max(1, sum(r["ref_chars"] for r in parity_rows))) if parity_rows else None,
        "note": "Referência = hipótese do Paddle nativo (Fase 7); 'cer' aqui mede a divergência entre runtimes.",
    }
    for record in records:
        record.pop("_item")
    meta = {"protocol": "lnx-bench-1 — dados reais (manuscrito)", "corpus_images": len(corpus.rows),
            "phase7_native_caveat": ("a Fase 7 passou arrays RGB ao PaddleOCR, que espera BGR "
                                     "(lab/htr/paddle_engines.py, np.asarray(image.convert('RGB'))); a divergência "
                                     "medida mistura runtime e ordem de canais"),
            "same_images_as_phase7": hash_matches, "phase7_reference": "reports/htr/PHASE7_FINAL_AUDIT.md"}
    (args.out / "results.json").write_text(json.dumps({"meta": meta, "summary": summary, "records": records},
                                                      ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"meta": meta, "summary": summary}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
