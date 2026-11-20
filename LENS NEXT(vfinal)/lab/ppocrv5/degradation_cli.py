"""Experimento de pré-processamento por escrita (skill ocr-image-degradation-binarization, LAB).

Pergunta: alguma transformação radiométrica melhora o reconhecimento PP-OCRv5 nas escritas não latinas, onde a
Fase 7 (só manuscrito latino) não mediu? Desenho:

* Só partições de DESENVOLVIMENTO (A+B); a confirmação C não é tocada.
* Reconhecedor certo FORÇADO (modo manual) para isolar o efeito do pré-processamento do roteamento.
* Mesma página orientada pelo preparo do produto; muda só o ramo radiométrico. O original é o controle.
* Ramos: original · cinza (luminância) · autocontraste 1% · CLAHE (clip 2, 8×8, em L) · Sauvola (w=31, k=0,2) ·
  Otsu. Nenhuma imagem de origem é regravada; os derivados existem só em memória.
* Diagnóstico por imagem: desvio-padrão da luminância, variância do laplaciano (nitidez), percentis 1/99.

Uso:  python -X utf8 lab/ppocrv5/degradation_cli.py --set .lab_runtime/ppocrv5_set --out reports/ppocrv5/<id>
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "lab"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageOps  # noqa: E402

from lens_next.layout import order_page  # noqa: E402
from lens_next.paths import default_models_dir  # noqa: E402
from lens_next.preprocessing import PagePreparer, upright  # noqa: E402
from lens_next.quality import analyze_quality  # noqa: E402
from lens_next.recognition.engines.ppocrv5_engine import PpOcrV5Engine  # noqa: E402
from lens_next.recognition.ppocrv5.store import ModelStore  # noqa: E402
from metrics import ItemResult, aggregate, bootstrap_ratio  # noqa: E402


def _gray(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("L"))


def _rgb(gray: np.ndarray) -> Image.Image:
    return Image.fromarray(gray).convert("RGB")


def sauvola(gray: np.ndarray, window: int = 31, k: float = 0.2, r: float = 128.0) -> np.ndarray:
    g = gray.astype(np.float64)
    mean = cv2.boxFilter(g, -1, (window, window), borderType=cv2.BORDER_REFLECT)
    sq = cv2.boxFilter(g * g, -1, (window, window), borderType=cv2.BORDER_REFLECT)
    std = np.sqrt(np.maximum(sq - mean * mean, 0))
    thresh = mean * (1 + k * (std / r - 1))
    return np.where(g > thresh, 255, 0).astype(np.uint8)


BRANCHES = {
    "original": lambda im: im,
    "gray": lambda im: _rgb(_gray(im)),
    "autocontrast": lambda im: ImageOps.autocontrast(im, cutoff=1),
    "clahe": lambda im: _rgb(cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(_gray(im))),
    "sauvola": lambda im: _rgb(sauvola(_gray(im))),
    "otsu": lambda im: _rgb(cv2.threshold(_gray(im), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]),
}


def diagnose(img: Image.Image) -> dict:
    g = _gray(img)
    return {"lum_std": round(float(g.std()), 1), "p1": int(np.percentile(g, 1)), "p99": int(np.percentile(g, 99)),
            "lap_var": round(float(cv2.Laplacian(g, cv2.CV_64F).var()), 1)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--variants", nargs="+", default=["photo", "clean"])
    parser.add_argument("--splits", nargs="+", default=["A", "B"],
                        help="padrão A+B (desenvolvimento). C só para CONFIRMAR hipótese pré-registrada, uma vez.")
    parser.add_argument("--groups", nargs="+", default=None, help="reconhecedores esperados a incluir (padrão: todos)")
    parser.add_argument("--branches", nargs="+", default=list(BRANCHES), choices=list(BRANCHES))
    args = parser.parse_args()
    manifest = json.loads((args.set / "manifest.json").read_text(encoding="utf-8"))
    branches = {name: BRANCHES[name] for name in args.branches}
    if "original" not in branches:
        branches = {"original": BRANCHES["original"], **branches}  # o controle é obrigatório
    items = [i for i in manifest["items"] if i["split"] in set(args.splits) and i["expected"]
             and not i.get("line_scripts") and i["variant"] in args.variants
             and (args.groups is None or i["expected"] in args.groups)]
    store = ModelStore(default_models_dir())
    engine = PpOcrV5Engine(store)
    engine.load("cpu")
    preparer = PagePreparer(store)
    records = []
    started = time.time()
    for n, item in enumerate(items, 1):
        image = Image.open(args.set / item["path"]).convert("RGB")
        plan = preparer.plan(image, analyze_quality(image))
        base = upright(image, plan)
        diag = diagnose(base)
        reference = "\n".join(item["lines"])
        for branch, fn in branches.items():
            t0 = time.perf_counter()
            out = engine.recognize_page(fn(base), script_hint=item["expected"])
            ms = (time.perf_counter() - t0) * 1000
            ordered = order_page(out.lines, 0, 0.80)
            text = "\n".join(" ".join(line.text for line in row) for row in ordered.rows)
            res = ItemResult(item["item"], reference, text)
            records.append({"item": item["item"], "lang": item["lang"], "group": item["expected"],
                            "variant": item["variant"], "branch": branch, "latency_ms": round(ms, 1),
                            "cer": res.cer, "edits": res.chars.total, "ref_chars": res.ref_chars,
                            "exact": res.exact_match, "hypothesis": text, **diag})
        print(f"[{n}/{len(items)}] {item['item']}", flush=True)
    buckets = defaultdict(list)
    for r in records:
        buckets[(r["variant"], r["group"], r["branch"])].append(r)
        buckets[(r["variant"], "*", r["branch"])].append(r)
    summary = []
    for (variant, group, branch), rows in sorted(buckets.items()):
        ci = bootstrap_ratio([r["edits"] for r in rows], [r["ref_chars"] for r in rows])
        summary.append({"variant": variant, "group": group, "branch": branch, "pages": len(rows),
                        "cer": ci["point"], "cer_ci95": [ci["low"], ci["high"]],
                        "page_exact": sum(r["exact"] for r in rows) / len(rows)})
    base_cer = {(s["variant"], s["group"]): s["cer"] for s in summary if s["branch"] == "original"}
    for s in summary:
        b = base_cer.get((s["variant"], s["group"]))
        s["delta_pp_vs_original"] = None if b is None else round(100 * (s["cer"] - b), 2)
    # pareado: páginas em que o ramo piora/melhora o original
    by_item = defaultdict(dict)
    for r in records:
        by_item[(r["item"])][r["branch"]] = r["edits"]
    paired = {b: {"better": sum(1 for v in by_item.values() if v[b] < v["original"]),
                  "worse": sum(1 for v in by_item.values() if v[b] > v["original"])} for b in branches}
    meta = {"protocol": "lnx-bench-1 — pré-processamento por escrita (reconhecedor forçado)",
            "splits": args.splits, "groups": args.groups, "branches": list(branches),
            "set_manifest": manifest["version"], "pages": len(items), "python": platform.python_version(),
            "executable": sys.executable, "elapsed_s": round(time.time() - started, 1)}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps({"meta": meta, "summary": summary, "paired": paired,
                                                       "records": records}, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    for s in summary:
        if s["group"] == "*" or args.groups:
            print(s["variant"], s["branch"], f"{100 * s['cer']:.2f}", s["delta_pp_vs_original"])
    print(json.dumps(paired))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
