"""Triagem multiescrita do motor PP-OCRv5 pelo MESMO caminho do produto (preparo de página → motor → layout).

Uso (Windows, venv da aplicação; o LAB não instala nada):
    python lab/ppocrv5/eval_cli.py --set .lab_runtime/ppocrv5_set --out reports/ppocrv5/<run-id> \
        --modes auto manual v6 [--split A|B|all]

Modos:
* auto   — produto padrão: identificação automática de escrita (probe-ctc/1);
* manual — reconhecedor correto forçado (isola reconhecimento de roteamento; não roda para escritas sem suporte);
* v6     — motor anterior (RapidOCR · PP-OCRv6 small), para comparação de regressão no mesmo conjunto.

Métricas (lab/metrics.py, lnx-bench-1): CER micro por ponto de código NFC (estrito), exact match por página e por
linha, acerto da escrita identificada (auto), latência por página. Resultado é TRIAGEM SINTÉTICA, não validação.
"""

from __future__ import annotations

import argparse
import csv
import json
import platform
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "lab"))

from PIL import Image  # noqa: E402

from lens_next.layout import order_page  # noqa: E402
from lens_next.paths import default_models_dir  # noqa: E402
from lens_next.preprocessing import PagePreparer, recognition_input  # noqa: E402
from lens_next.quality import analyze_quality  # noqa: E402
from lens_next.recognition.engines.ppocrv5_engine import PpOcrV5Engine  # noqa: E402
from lens_next.recognition.engines.rapidocr_engine import RapidOcrEngine  # noqa: E402
from lens_next.recognition.ppocrv5.manifest import MODELS  # noqa: E402
from lens_next.recognition.ppocrv5.store import ModelStore  # noqa: E402
from metrics import ItemResult, aggregate  # noqa: E402


def page_text(lines) -> tuple[str, list[str], list]:
    ordered = order_page(lines, 0, 0.80)
    rows = [" ".join(line.text for line in row) for row in ordered.rows]
    return "\n".join(rows), rows, ordered.rows


def _git() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        return "desconhecido"


def run(args) -> dict:
    manifest = json.loads((args.set / "manifest.json").read_text(encoding="utf-8"))
    splits = {"all": None, "dev": {"A", "B"}}.get(args.split, {args.split})
    items = [i for i in manifest["items"] if splits is None or i["split"] in splits]
    if args.probe_window is not None:  # experimento de LAB: sobrepõe a janela de sondagem (registrado em meta)
        import lens_next.recognition.engines.ppocrv5_engine as engine_module

        engine_module.PROBE_WINDOW_RATIO = args.probe_window if args.probe_window > 0 else 1e9
    store = ModelStore(default_models_dir())
    v5 = PpOcrV5Engine(store)
    v5.load("cpu")
    v6 = RapidOcrEngine() if "v6" in args.modes else None
    if v6:
        v6.load("cpu")
    preparer = PagePreparer(store)
    records = []
    for index, item in enumerate(items, start=1):
        image = Image.open(args.set / item["path"]).convert("RGB")
        plan = preparer.plan(image, analyze_quality(image))
        source = recognition_input(image, plan)
        reference = "\n".join(item["lines"])
        for mode in args.modes:
            if mode == "manual" and not item["expected"]:
                continue
            if mode == "manual" and item["line_scripts"]:
                continue  # página mista: manual forçaria uma única escrita (avaliada só em auto)
            engine = v6 if mode == "v6" else v5
            hint = item["expected"] if mode == "manual" else None
            started = time.perf_counter()
            output = engine.recognize_page(source, script_hint=hint)
            latency = (time.perf_counter() - started) * 1000
            text, rows, ordered_rows = page_text(output.lines)
            result = ItemResult(item["item"], reference, text)
            line_items = [ItemResult(f"{item['item']}#{n}", ref, rows[n] if n < len(rows) else "")
                          for n, ref in enumerate(item["lines"])]
            analysis = output.script
            line_scripts = [row[0].script if row else None for row in ordered_rows]
            expected_lines = item["line_scripts"] or ([item["expected"]] * len(item["lines"]) if item["expected"] else None)
            script_ok = None
            if mode == "auto" and expected_lines:
                script_ok = line_scripts[: len(expected_lines)] == expected_lines
            records.append({
                "item": item["item"], "sample": item["sample"], "split": item["split"], "lang": item["lang"],
                "script": item["script"], "expected": item["expected"], "font": item["font"],
                "variant": item["variant"], "mode": mode, "latency_ms": round(latency, 1),
                "cer": result.cer, "exact_page": result.exact_match,
                "lines_exact": sum(li.exact_match for li in line_items), "lines_total": len(line_items),
                "ref_chars": result.ref_chars, "edits": result.chars.total,
                "status": analysis.status if analysis else None, "primary": analysis.script if analysis else None,
                "secondary": list(analysis.secondary) if analysis else [],
                "margin": analysis.margin if analysis else None,
                "top_scores": [(c.script, c.score) for c in analysis.candidates[:3]] if analysis else [],
                "line_scripts": line_scripts, "script_ok": script_ok,
                "rotation": plan.report.rotation_degrees, "orientation": plan.report.orientation_status,
                "hypothesis": text, "reference": reference,
                "_result": result,
            })
        print(f"[{index}/{len(items)}] {item['item']}", flush=True)
    return {"manifest_version": manifest["version"], "records": records}


def summarize(records: list[dict]) -> dict:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        groups[(r["mode"], r["expected"] or f"sem suporte:{r['script']}", r["variant"])].append(r)
        groups[(r["mode"], "lang:" + r["lang"], r["variant"])].append(r)
    table = []
    for (mode, key, variant), rows in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
        agg = aggregate([r["_result"] for r in rows], scope=f"{mode}/{key}/{variant}")
        script_checks = [r["script_ok"] for r in rows if r["script_ok"] is not None]
        latencies = [r["latency_ms"] for r in rows]
        table.append({
            "mode": mode, "group": key, "variant": variant, "pages": len(rows),
            "cer_micro": agg.cer_micro, "page_exact_rate": agg.exact_match_rate,
            "line_exact_rate": sum(r["lines_exact"] for r in rows) / max(1, sum(r["lines_total"] for r in rows)),
            "script_id_accuracy": (sum(script_checks) / len(script_checks)) if script_checks else None,
            "statuses": {s: sum(1 for r in rows if r["status"] == s) for s in {r["status"] for r in rows}},
            "latency_median_ms": statistics.median(latencies), "latency_max_ms": max(latencies),
            "ref_chars": agg.ref_chars,
        })
    return {"groups": table}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--modes", nargs="+", default=["auto", "manual", "v6"], choices=["auto", "manual", "v6"])
    parser.add_argument("--split", default="all", choices=["A", "B", "C", "dev", "all"],
                        help="A = calibração, B = triagem já vista (desenvolvimento), C = confirmação, dev = A+B")
    parser.add_argument("--probe-window", type=float, default=None,
                        help="LAB: janela de sondagem em múltiplos da altura da linha (0 = linha inteira)")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    data = run(args)
    summary = summarize(data["records"])
    meta = {
        "protocol": "lnx-bench-1 (triagem sintética — não é validação com dados reais)",
        "git_head": _git(), "python": platform.python_version(), "machine": platform.platform(),
        "processor": platform.processor(), "split": args.split, "modes": args.modes,
        "probe_window_override": args.probe_window,
        "set_manifest": data["manifest_version"], "models": {k: v.revision for k, v in MODELS.items()},
        "elapsed_s": round(time.time() - started, 1),
    }
    for record in data["records"]:
        record.pop("_result")
    (args.out / "results.json").write_text(json.dumps({"meta": meta, **summary, "records": data["records"]},
                                                      ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    with (args.out / "items.csv").open("w", encoding="utf-8", newline="") as handle:
        fields = [k for k in data["records"][0] if k not in ("hypothesis", "reference")]
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(data["records"])
    print(json.dumps(meta, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
