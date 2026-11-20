"""Custo de execução do motor `ppocrv5-mobile` pelo caminho do produto (lnx-bench-1, LAB).

Mede, num processo novo e no runtime oficial: carga a frio do motor (detector + orientação de linha), RAM residente
(RSS) antes/depois da carga e após cada página, pico de RSS (amostragem a cada 20 ms), latência por página
p50/p90/p95, vazão sequencial (páginas/min) e quais reconhecedores ficaram carregados. VRAM: não se aplica —
o produto roda onnxruntime em CPU (registrado em `meta.device`).

Uso:  python -X utf8 lab/ppocrv5/resource_cli.py --set .lab_runtime/ppocrv5_set_C --variant clean --out <dir>
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "lab"))

import psutil  # noqa: E402
from PIL import Image  # noqa: E402

from lens_next.paths import default_models_dir  # noqa: E402
from lens_next.preprocessing import PagePreparer, recognition_input  # noqa: E402
from lens_next.quality import analyze_quality  # noqa: E402
from lens_next.recognition.engines.ppocrv5_engine import PpOcrV5Engine  # noqa: E402
from lens_next.recognition.ppocrv5.store import ModelStore  # noqa: E402
from metrics import percentile  # noqa: E402

MB = 1024 * 1024


class PeakSampler:
    def __init__(self, interval: float = 0.02) -> None:
        self.proc = psutil.Process(os.getpid())
        self.peak = self.proc.memory_info().rss
        self.interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.peak = max(self.peak, self.proc.memory_info().rss)
            time.sleep(self.interval)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", type=Path, required=True)
    parser.add_argument("--variant", default="clean", choices=["clean", "photo", "all"])
    parser.add_argument("--mode", default="auto", choices=["auto", "manual"])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads((args.set / "manifest.json").read_text(encoding="utf-8"))
    items = [i for i in manifest["items"] if args.variant == "all" or i["variant"] == args.variant]
    proc = psutil.Process(os.getpid())
    rss_start = proc.memory_info().rss
    with PeakSampler() as sampler:
        store = ModelStore(default_models_dir())
        started = time.perf_counter()
        engine = PpOcrV5Engine(store)
        engine.load("cpu")
        cold_ms = (time.perf_counter() - started) * 1000
        rss_loaded = proc.memory_info().rss
        preparer = PagePreparer(store)
        rows = []
        wall = time.perf_counter()
        for item in items:
            image = Image.open(args.set / item["path"]).convert("RGB")
            t0 = time.perf_counter()
            plan = preparer.plan(image, analyze_quality(image))
            source = recognition_input(image, plan)
            hint = item["expected"] if args.mode == "manual" else None
            if args.mode == "manual" and (not item["expected"] or item.get("line_scripts")):
                continue
            engine.recognize_page(source, script_hint=hint)
            rows.append({"item": item["item"], "expected": item["expected"],
                         "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                         "rss_mb": round(proc.memory_info().rss / MB, 1),
                         "recognizers_loaded": len(engine.loaded_recognizers())})
        wall_s = time.perf_counter() - wall
    lat = [r["latency_ms"] for r in rows]
    summary = {
        "pages": len(rows), "cold_start_ms": round(cold_ms, 1),
        "rss_start_mb": round(rss_start / MB, 1), "rss_after_load_mb": round(rss_loaded / MB, 1),
        "rss_end_mb": rows[-1]["rss_mb"] if rows else None, "rss_peak_mb": round(sampler.peak / MB, 1),
        "latency_p50_ms": percentile(lat, .5), "latency_p90_ms": percentile(lat, .9),
        "latency_p95_ms": percentile(lat, .95), "latency_max_ms": max(lat) if lat else None,
        "throughput_pages_per_min": round(len(rows) / wall_s * 60, 2) if wall_s else None,
        "recognizers_loaded_end": engine.loaded_recognizers(), "failures": 0,
    }
    meta = {"protocol": "lnx-bench-1 — custo de execução (inclui preparo de página; sem render/IO de rede)",
            "set": args.set.as_posix(), "set_manifest": manifest["version"], "variant": args.variant,
            "mode": args.mode, "device": "cpu (onnxruntime CPUExecutionProvider); VRAM não se aplica",
            "python": platform.python_version(), "executable": sys.executable, "machine": platform.platform(),
            "processor": platform.processor(), "cpu_logical": psutil.cpu_count(),
            "ram_total_gb": round(psutil.virtual_memory().total / 1024 ** 3, 1)}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "resources.json").write_text(json.dumps({"meta": meta, "summary": summary, "pages": rows},
                                                        ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
