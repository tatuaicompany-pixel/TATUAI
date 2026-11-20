"""Benchmark da Fase 7 — executa um ou mais motores e grava resultados brutos.

O runner é o mesmo nos dois ambientes do projeto:

* **venv da aplicação** (RapidOCR/ONNX) — executa a baseline ``ppocr-current``.
* **venv Paddle** (PaddleOCR/PaddlePaddle) — executa os candidatos PP-OCRv5/v6.

Cada execução grava numa pasta própria ``reports/htr/phase7_runs/<run_id>/``; nada é sobrescrito.
A agregação e os relatórios finais ficam em ``phase7_merge.py``, que lê várias execuções.

Uso (baseline, no venv da aplicação):

    python lab/htr/phase7_cli.py --corpus "C:/.../HTR_CORPUS" \
        --engines ppocr-current ppocr-current+linecrops \
        --variants original grayscale clahe \
        --out reports/htr/phase7_runs/app_baseline

Uso (Paddle, no runtime Paddle):

    python lab/htr/phase7_cli.py --corpus "C:/.../HTR_CORPUS" \
        --engines ppocr-v5-server ppocr-v5-mobile ppocr-v5-latin-mobile ppocr-v6-medium \
        --variants original \
        --out reports/htr/phase7_runs/paddle_core
"""

from __future__ import annotations

import argparse
import csv
import json
import platform
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image

RAIZ_LAB = Path(__file__).resolve().parents[1]
RAIZ_PROJETO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ_LAB))

import engines as engines_module  # noqa: E402
import errors as errors_module  # noqa: E402
import preprocessing as prep  # noqa: E402
import runtime_support  # noqa: E402
from corpus import audit, read_reference  # noqa: E402
from metrics import (METRIC_VERSION, ItemResult, aggregate, bootstrap_mean,  # noqa: E402
                     bootstrap_ratio)

PHASE7_RUN_VERSION = "phase7-run/1"


def _git_state() -> dict[str, Any]:
    try:
        commit = subprocess.run(["git", "-C", str(RAIZ_PROJETO), "rev-parse", "HEAD"],
                                capture_output=True, text=True, timeout=10).stdout.strip()
        status = subprocess.run(["git", "-C", str(RAIZ_PROJETO), "status", "--porcelain"],
                                capture_output=True, text=True, timeout=10).stdout.strip()
        return {"commit": commit or None, "dirty": bool(status), "status_lines": len(status.splitlines())}
    except Exception as exc:
        return {"commit": None, "dirty": None, "error": f"{type(exc).__name__}: {exc}"}


def _rss_mb() -> float | None:
    try:
        import psutil

        return round(psutil.Process().memory_info().rss / 1024 / 1024, 1)
    except Exception:
        return None


def _serializable(valor: Any) -> Any:
    if isinstance(valor, dict):
        return {str(k): _serializable(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_serializable(v) for v in valor]
    if hasattr(valor, "item"):
        try:
            return valor.item()
        except Exception:
            pass
    return valor


def _agg(items: list[ItemResult], *, bootstrap: int, seed: int, scope: str) -> dict[str, Any]:
    resultado = asdict(aggregate(items, scope=scope))
    resultado["bootstrap"] = {
        "cer_strict": bootstrap_ratio([i.chars.total for i in items], [i.ref_chars for i in items],
                                      n_boot=bootstrap, seed=seed),
        "wer_strict": bootstrap_ratio([i.word_edits.total for i in items], [i.ref_words for i in items],
                                      n_boot=bootstrap, seed=seed + 1),
        "exact_match": bootstrap_mean([1.0 if i.exact_match else 0.0 for i in items],
                                      n_boot=bootstrap, seed=seed + 2),
        "precision_recall_f1": {
            "precision": resultado.get("precision_micro"),
            "recall": resultado.get("recall_micro"),
            "f1": resultado.get("f1_micro"),
        },
    }
    return _serializable(resultado)


def _latency(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "mean_ms": None, "median_ms": None, "p95_ms": None, "max_ms": None}
    ordenados = sorted(values)

    def pct(fracao: float) -> float:
        indice = min(len(ordenados) - 1, int(fracao * len(ordenados)))
        return round(ordenados[indice], 1)

    return {
        "n": len(values),
        "mean_ms": round(sum(values) / len(values), 1),
        "median_ms": pct(0.50),
        "p95_ms": pct(0.95),
        "max_ms": round(max(values), 1),
    }


@dataclass
class EngineRun:
    engine: str
    name: str
    runtime: str
    strategy: str
    version: str
    card: dict[str, Any]
    status: str = "ok"
    load_ms: float | None = None
    detail: str = ""
    variants: dict[str, Any] = field(default_factory=dict)
    items: list[dict[str, Any]] = field(default_factory=list)


def _card_dict(motor: Any) -> dict[str, Any]:
    cartao = getattr(motor, "card", None)
    if cartao is None:
        return {}
    return {
        "documented_languages": cartao.documented_languages,
        "documented_handwriting": cartao.documented_handwriting,
        "source": cartao.source,
    }


def _run_engine(*, engine_id: str, corpus, args, samples) -> EngineRun:
    motor = engines_module.build(engine_id)
    registro = EngineRun(
        engine=engine_id,
        name=getattr(motor, "name", engine_id),
        runtime=getattr(motor, "runtime", "desconhecido"),
        strategy=getattr(motor, "strategy", "page"),
        version="não carregado",
        card=_card_dict(motor),
    )

    if hasattr(motor, "cpu_threads"):
        motor.cpu_threads = args.threads

    disponivel, detalhe = motor.available()
    if not disponivel:
        registro.status = "unavailable"
        registro.detail = detalhe
        print(f"[{engine_id}] INDISPONÍVEL — {detalhe}", flush=True)
        return registro

    if getattr(motor, "input_kind", "page") == "line" and registro.strategy != "linecrops":
        registro.status = "unavailable"
        registro.detail = "reconhecedor de recorte exige o envelope +linecrops"
        print(f"[{engine_id}] INDISPONÍVEL — {registro.detail}", flush=True)
        return registro

    inicio = time.perf_counter()
    try:
        motor.load()
    except Exception as exc:
        registro.status = "unavailable"
        registro.detail = f"falha ao carregar: {type(exc).__name__}: {exc}"
        print(f"[{engine_id}] FALHA AO CARREGAR — {registro.detail}", flush=True)
        return registro
    registro.load_ms = round((time.perf_counter() - inicio) * 1000, 1)
    registro.version = motor.version()
    print(f"[{engine_id}] carregado em {registro.load_ms} ms · {registro.version}", flush=True)

    for variante_nome in args.variants:
        if variante_nome not in prep.VARIANTS:
            print(f"  variante desconhecida ignorada: {variante_nome}", flush=True)
            continue
        itens: list[ItemResult] = []
        itens_norm: list[ItemResult] = []
        perfil = errors_module.ErrorProfile()
        latencias: list[float] = []
        picos_rss: list[float] = []
        linhas_motor: list[int] = []
        linhas_ref: list[int] = []

        for amostra in samples:
            caminho = args.corpus / "images" / amostra.image_path
            referencia, _, _ = read_reference(args.corpus / "ground_truth" / amostra.ground_truth_path)
            base = {
                "engine": engine_id, "variant": variante_nome, "sample_id": amostra.sample_id,
                "language": amostra.language, "image": amostra.image_path,
                "image_hash": amostra.image_hash, "image_width": amostra.width,
                "image_height": amostra.height, "reference": referencia,
            }
            try:
                with Image.open(caminho) as handle:
                    imagem = handle.copy()
                variante = prep.VARIANTS[variante_nome](imagem)
            except Exception as exc:
                item = ItemResult(str(amostra.sample_id), referencia, "", status="failed")
                itens.append(item)
                itens_norm.append(ItemResult(str(amostra.sample_id), referencia, "", status="failed",
                                             form="normalizado"))
                registro.items.append({**base, "status": "failed",
                                       "error": f"pré-processamento: {type(exc).__name__}: {exc}",
                                       "latency_ms": 0.0, "variant_geometry": {},
                                       "load_ms": registro.load_ms, "engine_version": registro.version,
                                       "hypothesis": "", **_item_metrics(item, None, None, None, None)})
                continue

            rss_antes = _rss_mb()
            resultado = motor.recognize(variante.image)
            rss_depois = _rss_mb()

            if rss_antes is not None and rss_depois is not None:
                picos_rss.append(max(0.0, rss_depois - rss_antes))
            latencias.append(resultado.latency_ms)
            linhas_motor.append(int(resultado.line_count or 0))
            linhas_ref.append(int(amostra.line_count or 0))

            estado = "failed" if resultado.error and not resultado.text else "ok"
            item = ItemResult(str(amostra.sample_id), referencia, resultado.text, status=estado)
            item_norm = ItemResult(str(amostra.sample_id), referencia, resultado.text, status=estado,
                                   form="normalizado")
            itens.append(item)
            itens_norm.append(item_norm)
            if estado == "ok":
                errors_module.profile(referencia, resultado.text, perfil)

            registro.items.append({
                **base, "status": estado, "error": resultado.error or "",
                "latency_ms": resultado.latency_ms, "load_ms": registro.load_ms,
                "engine_version": registro.version, "engine_lines": resultado.line_count,
                "ref_lines": amostra.line_count, "confidence": resultado.confidence,
                "hypothesis": resultado.text,
                "variant_geometry": asdict(variante.geometry),
                **_item_metrics(item, item_norm, resultado.line_count, amostra.line_count,
                                resultado.confidence),
            })
            cer = "n/d" if item.cer is None else f"{item.cer:.3f}"
            print(f"  {variante_nome:<12} id={amostra.sample_id:<3} CER={cer} "
                  f"lat={resultado.latency_ms:.0f}ms linhas={resultado.line_count}", flush=True)

        estrito = _agg(itens, bootstrap=args.bootstrap, seed=args.bootstrap_seed,
                       scope=f"{engine_id}/{variante_nome}/all_inputs")
        normalizado = _agg(itens_norm, bootstrap=args.bootstrap, seed=args.bootstrap_seed,
                           scope=f"{engine_id}/{variante_nome}/all_inputs")
        por_idioma = {}
        for idioma in sorted({i.language for i in samples}):
            selecionados = [it for it, am in zip(itens, samples) if am.language == idioma]
            if selecionados:
                por_idioma[idioma] = _agg(selecionados, bootstrap=args.bootstrap,
                                         seed=args.bootstrap_seed,
                                         scope=f"{engine_id}/{variante_nome}/{idioma}")
        registro.variants[variante_nome] = {
            "strict": estrito,
            "normalized": normalizado,
            "by_language": por_idioma,
            "latency": _latency(latencias),
            "memory": {
                "rss_delta_mb_median": round(sorted(picos_rss)[len(picos_rss) // 2], 1) if picos_rss else None,
                "rss_delta_mb_max": round(max(picos_rss), 1) if picos_rss else None,
                # tracemalloc foi removido do caminho de medição: ele desacelera a inferência e não
                # mede a memória nativa do Paddle. O RSS delta é a medida usada.
                "tracemalloc_peak_mb_max": None,
            },
            "line_counts": {
                "engine_total": sum(linhas_motor),
                "reference_total": sum(linhas_ref),
                "engine_by_sample": linhas_motor,
                "reference_by_sample": linhas_ref,
            },
            "errors": perfil.as_dict(),
        }
        cer = estrito["cer_micro"]
        print(f"  {variante_nome:<12} CER={cer if cer is None else round(cer, 4)} "
              f"WER={estrito['wer_micro'] if estrito['wer_micro'] is None else round(estrito['wer_micro'], 4)} "
              f"EM={estrito['exact_match_rate']} lat.med={registro.variants[variante_nome]['latency']['median_ms']}ms",
              flush=True)

    motor.unload()
    return registro


def _item_metrics(item: ItemResult, item_norm: ItemResult | None, engine_lines: int | None,
                  ref_lines: int | None, confidence: float | None) -> dict[str, Any]:
    normalizado = item_norm or item
    return {
        "engine_lines": engine_lines, "ref_lines": ref_lines, "confidence": confidence,
        "ref_chars": item.ref_chars, "hyp_chars": item.hyp_chars,
        "cer": item.cer, "wer": item.wer, "exact_match": item.exact_match,
        "precision": item.precision, "recall": item.recall, "f1": item.f1,
        "cer_normalized": normalizado.cer, "wer_normalized": normalizado.wer,
        "exact_match_normalized": normalizado.exact_match,
        "substitutions": item.chars.substitutions, "deletions": item.chars.deletions,
        "insertions": item.chars.insertions,
        "matches": item.matches,
    }


def _write_items_csv(caminho: Path, registros: list[dict[str, Any]]) -> None:
    if not registros:
        caminho.write_text("", encoding="utf-8")
        return
    proibidos = {"reference", "hypothesis"}
    campos = [c for c in sorted({k for r in registros for k in r})]
    campos = [c for c in campos if c not in proibidos] + ["reference", "hypothesis"]
    with caminho.open("w", encoding="utf-8", newline="") as handle:
        escritor = csv.DictWriter(handle, fieldnames=campos, extrasaction="ignore")
        escritor.writeheader()
        for registro in registros:
            escritor.writerow({c: registro.get(c) for c in campos})


def main() -> int:
    runtime_support.ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Executa um motor da Fase 7 e grava resultados brutos")
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--engines", nargs="+", required=True)
    parser.add_argument("--variants", nargs="+", default=["original"])
    parser.add_argument("--sample-ids", nargs="*", type=int, default=None)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--bootstrap", type=int, default=1000)
    parser.add_argument("--bootstrap-seed", type=int, default=7)
    parser.add_argument("--limit", type=int, default=0, help="usa só as N primeiras amostras")
    parser.add_argument("--threads", type=int, default=8,
                        help="threads de CPU repassadas aos adaptadores Paddle")
    parser.add_argument("--notes", default="")
    args = parser.parse_args()

    corpus = audit(args.corpus, detect_language=True)
    if not corpus.approved:
        print("corpus reprovado na auditoria; benchmark não executado:", flush=True)
        for item in corpus.issues:
            print("  -", item, flush=True)
        return 1

    samples = corpus.rows
    if args.sample_ids:
        desejados = set(args.sample_ids)
        samples = [s for s in samples if s.sample_id in desejados]
        if len(samples) != len(desejados):
            faltantes = sorted(desejados - {s.sample_id for s in samples})
            print(f"amostras inexistentes: {faltantes}", flush=True)
            return 1
    if args.limit:
        samples = samples[: args.limit]
    if not samples:
        print("nenhuma amostra selecionada", flush=True)
        return 1

    run_id = args.run_id or datetime.now().strftime("run_%Y%m%dT%H%M%S")
    destino = args.out / run_id
    destino.mkdir(parents=True, exist_ok=True)

    rodada = {
        "run_version": PHASE7_RUN_VERSION, "metric_version": METRIC_VERSION,
        "run_id": run_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "corpus": {"root": str(args.corpus), "pairs": corpus.pairs,
                   "manifest_version": corpus.manifest_version,
                   "sample_ids": [s.sample_id for s in samples]},
        "args": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
        "environment": {
            "python": sys.version, "executable": sys.executable,
            "platform": platform.platform(), "packages": runtime_support.package_versions(),
            "git": _git_state(), "paddle_runtime": runtime_support.prepare_paddle_runtime().as_dict()
            if any(e.startswith(("ppocr-v5", "ppocr-v6-")) for e in args.engines) else None,
        },
        "engines": [],
    }

    for engine_id in args.engines:
        print(f"\n=== {engine_id} ===", flush=True)
        try:
            registro = _run_engine(engine_id=engine_id, corpus=corpus, args=args, samples=samples)
        except Exception as exc:
            registro = EngineRun(engine=engine_id, name=engine_id, runtime="desconhecido",
                                 strategy="desconhecido", version="não carregado", card={},
                                 status="unavailable",
                                 detail=f"erro não tratado: {type(exc).__name__}: {exc}")
            print(f"[{engine_id}] ERRO NÃO TRATADO — {registro.detail}", flush=True)
        rodada["engines"].append(asdict(registro))

    (destino / "results.json").write_text(json.dumps(_serializable(rodada), ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    todos_itens = [item for motor in rodada["engines"] for item in motor.get("items", [])]
    _write_items_csv(destino / "items.csv", todos_itens)
    print(f"\nresultados brutos: {destino / 'results.json'}", flush=True)
    print(f"itens: {destino / 'items.csv'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
