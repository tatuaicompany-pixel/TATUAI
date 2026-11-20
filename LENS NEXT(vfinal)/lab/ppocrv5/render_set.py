"""Gera o conjunto de TRIAGEM multiescrita: texto renderizado por navegador (shaping completo) + variante "foto".

Uso (Windows, venv da aplicação):
    python lab/ppocrv5/render_set.py --out .lab_runtime/ppocrv5_set

* Renderização: Chrome/Edge headless com perfil temporário isolado (nunca o perfil do usuário), fontes do Windows.
  O navegador faz shaping (árabe, índicas, tailandês) que o PIL sem libraqm não faz.
* Variantes: "clean" (render) e "photo" (perspectiva, rotação ±2,5°, iluminação irregular, desfoque, ruído, JPEG 55),
  determinísticas (semente por amostra). Continua sendo dado SINTÉTICO: serve para triagem, não validação.
* Saída: <out>/manifest.json + imagens. O GT de cada imagem são as linhas renderizadas.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from texts import samples  # noqa: E402

FONT_SIZE = 36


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
BROWSERS = (
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
)


def _browser() -> Path:
    for candidate in BROWSERS:
        if candidate.is_file():
            return candidate
    raise SystemExit("Chrome/Edge não encontrado.")


def _html(lines: tuple[str, ...], font: str, direction: str, lang: str) -> str:
    body = "<br>".join(html.escape(line) for line in lines)
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><style>
html,body{{margin:0;background:#fff}}
.p{{display:inline-block;padding:40px 48px;font-family:'{font}',sans-serif;font-size:{FONT_SIZE}px;line-height:1.9;
color:#111;white-space:nowrap;direction:{direction};text-align:{'right' if direction == 'rtl' else 'left'}}}
</style></head><body><div class="p" dir="{direction}">{body}</div></body></html>"""


def _trim(image: np.ndarray, margin: int = 24) -> np.ndarray:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    ys, xs = np.where(gray < 200)
    if not len(xs):
        return image
    y0, y1 = max(0, ys.min() - margin), min(image.shape[0], ys.max() + margin)
    x0, x1 = max(0, xs.min() - margin), min(image.shape[1], xs.max() + margin)
    return image[y0:y1, x0:x1]


def photo(image: np.ndarray, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = image.shape[:2]
    pad = 60
    canvas = np.full((h + 2 * pad, w + 2 * pad, 3), (226, 230, 233), np.uint8)
    canvas[pad:pad + h, pad:pad + w] = image
    H, W = canvas.shape[:2]
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    jitter = rng.uniform(-0.025, 0.025, size=(4, 2)) * np.float32([W, H])
    dst = (src + jitter).astype(np.float32)
    canvas = cv2.warpPerspective(canvas, cv2.getPerspectiveTransform(src, dst), (W, H),
                                 borderMode=cv2.BORDER_REPLICATE)
    angle = float(rng.uniform(-2.5, 2.5))
    matrix = cv2.getRotationMatrix2D((W / 2, H / 2), angle, 1.0)
    canvas = cv2.warpAffine(canvas, matrix, (W, H), borderMode=cv2.BORDER_REPLICATE)
    direction = rng.uniform(0, 2 * np.pi)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ramp = (np.cos(direction) * xx / W + np.sin(direction) * yy / H)
    ramp = (ramp - ramp.min()) / max(float(ramp.max() - ramp.min()), 1e-6)
    light = 0.72 + 0.28 * ramp
    canvas = np.clip(canvas.astype(np.float32) * light[..., None], 0, 255)
    canvas = cv2.GaussianBlur(canvas, (0, 0), 1.1)
    canvas = np.clip(canvas + rng.normal(0, 7, canvas.shape), 0, 255).astype(np.uint8)
    ok, buffer = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, 55])
    assert ok
    return cv2.imdecode(buffer, cv2.IMREAD_COLOR)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--splits", nargs="+", default=["A", "B", "C"], choices=["A", "B", "C"],
                        help="partições renderizadas (ex.: só C numa pasta nova, sem tocar no conjunto A/B)")
    args = parser.parse_args()
    out: Path = args.out
    (out / "clean").mkdir(parents=True, exist_ok=True)
    (out / "photo").mkdir(parents=True, exist_ok=True)
    browser = _browser()
    profile = Path(tempfile.mkdtemp(prefix="lens_render_profile_"))
    workdir = Path(tempfile.mkdtemp(prefix="lens_render_html_"))
    manifest = []
    try:
        for sample in (s for s in samples() if s.split in args.splits):
            for font_index, font in enumerate(sample.fonts):
                item_id = f"{sample.id}-f{font_index + 1}"
                page = workdir / f"{item_id}.html"
                page.write_text(_html(sample.lines, font, sample.direction, sample.lang), encoding="utf-8")
                shot = workdir / f"{item_id}.png"
                height = 80 + int(len(sample.lines) * FONT_SIZE * 1.9) + 40
                subprocess.run([str(browser), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                                "--no-first-run", "--no-default-browser-check", "--force-device-scale-factor=1",
                                f"--user-data-dir={profile}", f"--window-size=2200,{height}",
                                f"--screenshot={shot}", page.as_uri()],
                               check=True, capture_output=True, timeout=60)
                clean = _trim(imread(shot))
                clean_path = out / "clean" / f"{item_id}.png"
                imwrite(clean_path, clean)
                seed = int(hashlib.sha256(item_id.encode()).hexdigest()[:8], 16)
                photo_path = out / "photo" / f"{item_id}.jpg"
                imwrite(photo_path, photo(clean, seed), [cv2.IMWRITE_JPEG_QUALITY, 95])
                for variant, path in (("clean", clean_path), ("photo", photo_path)):
                    manifest.append({
                        "item": f"{item_id}-{variant}", "sample": sample.id, "split": sample.split, "lang": sample.lang,
                        "script": sample.script, "expected": sample.expected,
                        "line_scripts": list(sample.line_scripts) if sample.line_scripts else None,
                        "font": font, "variant": variant, "direction": sample.direction,
                        "path": str(path.relative_to(out)), "lines": list(sample.lines),
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    })
                print("ok", item_id, flush=True)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
        shutil.rmtree(workdir, ignore_errors=True)
    (out / "manifest.json").write_text(json.dumps({"version": "ppocrv5-triage/2", "splits": args.splits,
                                                   "font_size": FONT_SIZE,
                                                   "browser": str(browser), "items": manifest},
                                                  ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(manifest)} imagens em {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
