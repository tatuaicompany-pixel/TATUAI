"""Diagnóstico da sondagem de escrita (probe-ctc/1): escores por linha × reconhecedor × orientação × janela.

Uso (Windows, venv da aplicação; só leitura):
    python lab/ppocrv5/diag_probe.py --set .lab_runtime/ppocrv5_set --items th-B1-f2-clean ru-B1-f1-clean ...

Para cada linha detectada mostra: se o classificador de orientação de linha a marcou como 180°, e o escore
(confiança × fração de letras nativas) de cada reconhecedor lendo (a) a janela de sondagem em pé, (b) a janela girada,
(c) a linha inteira em pé. Serve para localizar a causa de escores baixos do reconhecedor correto.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from lens_next.paths import default_models_dir  # noqa: E402
from lens_next.preprocessing import PagePreparer, recognition_input  # noqa: E402
from lens_next.quality import analyze_quality  # noqa: E402
from lens_next.recognition.engines.ppocrv5_engine import _probe_window  # noqa: E402
from lens_next.recognition.ppocrv5.manifest import AUTO_RECOGNIZERS, DET_MODEL, RECOGNIZERS, TEXTLINE_ORI_MODEL  # noqa: E402
from lens_next.recognition.ppocrv5.onnx_ops import TextDetector, TextlineOrientation, TextRecognizer, crop_line  # noqa: E402
from lens_next.recognition.ppocrv5.script_router import line_score  # noqa: E402
from lens_next.recognition.ppocrv5.store import ModelStore  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", type=Path, required=True)
    parser.add_argument("--items", nargs="+", required=True)
    args = parser.parse_args()
    manifest = json.loads((args.set / "manifest.json").read_text(encoding="utf-8"))
    by_id = {item["item"]: item for item in manifest["items"]}
    store = ModelStore(default_models_dir())
    detector = TextDetector(store.root / DET_MODEL, threads=2)
    textline = TextlineOrientation(store.root / TEXTLINE_ORI_MODEL, threads=2)
    recognizers = {k: TextRecognizer(store.root / RECOGNIZERS[k].model_id, threads=2) for k in AUTO_RECOGNIZERS}
    preparer = PagePreparer(store)
    for item_id in args.items:
        item = by_id[item_id]
        image = Image.open(args.set / item["path"]).convert("RGB")
        source = recognition_input(image, preparer.plan(image, analyze_quality(image)))
        bgr = np.ascontiguousarray(np.asarray(source)[:, :, ::-1])
        boxes = detector(bgr)
        crops = [crop_line(bgr, b.points) for b in boxes]
        probs = textline.probabilities(crops) if crops else []
        print(f"=== {item_id} expected={item['expected']} lines={len(crops)}")
        for n, crop in enumerate(crops):
            p180 = float(probs[n][textline.labels.index("180_degree")])
            turned = np.ascontiguousarray(np.rot90(crop, 2))
            print(f"  line {n}: {crop.shape[1]}x{crop.shape[0]} p180={p180:.2f}")
            rows = []
            for key, rec in recognizers.items():
                win_up = rec(_probe_window(crop))
                win_turn = rec(_probe_window(turned))
                full_up = rec(crop)
                s = [line_score(key, r) for r in (win_up, win_turn, full_up)]
                rows.append((key, s, full_up.text, full_up.confidence, win_up.text))
            rows.sort(key=lambda r: -(r[1][2] or 0))
            for key, s, text, conf, wtext in rows[:5]:
                fmt = " ".join(f"{v:.2f}" if v is not None else "None" for v in s)
                print(f"    {key:11} win/turn/full={fmt} conf={conf:.2f} full={text[:50]!r} win={wtext[:30]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
