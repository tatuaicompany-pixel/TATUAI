"""Diagnóstico: efeito do autocontraste condicional do produto (page-prep/1) por escrita (LAB, uma vez)."""
from __future__ import annotations
import json, sys
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "lab"))
from PIL import Image
from lens_next.layout import order_page
from lens_next.paths import default_models_dir
from lens_next.preprocessing import PagePreparer, recognition_input, upright
from lens_next.quality import analyze_quality
from lens_next.recognition.engines.ppocrv5_engine import PpOcrV5Engine
from lens_next.recognition.ppocrv5.store import ModelStore
from metrics import ItemResult

def text(out):
    return "\n".join(" ".join(l.text for l in row) for row in order_page(out.lines, 0, 0.80).rows)

def main():
    sets = [Path(p) for p in sys.argv[1:-1]]; out = Path(sys.argv[-1])
    store = ModelStore(default_models_dir()); eng = PpOcrV5Engine(store); eng.load("cpu"); prep = PagePreparer(store)
    rows = []
    for s in sets:
        man = json.loads((s / "manifest.json").read_text(encoding="utf-8"))
        for it in man["items"]:
            if not it["expected"] or it.get("line_scripts"):
                continue
            img = Image.open(s / it["path"]).convert("RGB")
            plan = prep.plan(img, analyze_quality(img))
            if not plan.autocontrast:
                continue
            ref = "\n".join(it["lines"])
            with_ac = ItemResult(it["item"], ref, text(eng.recognize_page(recognition_input(img, plan), script_hint=it["expected"])))
            without = ItemResult(it["item"], ref, text(eng.recognize_page(upright(img, plan), script_hint=it["expected"])))
            rows.append({"set": s.name, "item": it["item"], "split": it["split"], "group": it["expected"], "variant": it["variant"],
                         "ref_chars": with_ac.ref_chars, "edits_with": with_ac.chars.total, "edits_without": without.chars.total})
            print(it["item"], with_ac.chars.total, without.chars.total, flush=True)
    agg = defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        for k in ((r["split"] in "AB" and "dev" or "C"), "all"):
            a = agg[(k, r["group"], r["variant"])]; a[0] += 1; a[1] += r["ref_chars"]; a[2] += r["edits_with"]; a[3] += r["edits_without"]
    summary = [{"split": k[0], "group": k[1], "variant": k[2], "pages": v[0], "cer_with_autocontrast": v[2] / v[1],
                "cer_without": v[3] / v[1]} for k, v in sorted(agg.items())]
    out.mkdir(parents=True, exist_ok=True)
    (out / "autocontrast_check.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    for s in summary:
        print(s["split"], s["group"], s["variant"], s["pages"], f"{100*s['cer_with_autocontrast']:.2f}", f"{100*s['cer_without']:.2f}")

if __name__ == "__main__":
    main()
