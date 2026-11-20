"""Executa o benchmark HTR (Fase 7) e grava CSV, JSON e relatório.

Exemplo (no venv da aplicação, que é onde o RapidOCR está instalado):

    python lab/htr/run_cli.py --corpus "C:/.../HTR_CORPUS" \
        --engines ppocr-current ppocr-current+linecrops \
        --variants original grayscale clahe \
        --out reports/htr

Regras honradas: nenhuma falha sai do agregado (`all_inputs`), o texto bruto é gravado como veio do
motor, e a latência separa carregamento de inferência.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import engines as engines_module  # noqa: E402
import errors as errors_module  # noqa: E402
import preprocessing as prep  # noqa: E402
from corpus import audit, read_reference  # noqa: E402
from metrics import METRIC_VERSION, ItemResult, aggregate  # noqa: E402

RUN_VERSION = "htr-bench/1"


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark HTR zero-shot")
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--engines", nargs="+", default=["ppocr-current"])
    parser.add_argument("--variants", nargs="+", default=["original"])
    parser.add_argument("--out", type=Path, default=Path("reports/htr"))
    parser.add_argument("--limit", type=int, default=0, help="usa só as N primeiras amostras (depuração)")
    args = parser.parse_args()

    corpus = audit(args.corpus, detect_language=True)
    if not corpus.approved:
        print("corpus reprovado na auditoria; benchmark não executado:")
        for item in corpus.issues:
            print("  -", item)
        return 1
    amostras = corpus.rows[: args.limit] if args.limit else corpus.rows
    args.out.mkdir(parents=True, exist_ok=True)

    registros: list[dict] = []
    resumos: list[dict] = []

    for engine_id in args.engines:
        motor = engines_module.build(engine_id)
        disponivel, detalhe = motor.available()
        if not disponivel:
            resumos.append({"engine": engine_id, "status": "indisponivel", "detail": detalhe})
            print(f"[{engine_id}] INDISPONÍVEL — {detalhe}")
            continue

        carregamento = time.perf_counter()
        motor.load()
        carregamento_ms = round((time.perf_counter() - carregamento) * 1000, 1)
        print(f"[{engine_id}] carregado em {carregamento_ms} ms · {motor.version()}")

        for variante_nome in args.variants:
            if variante_nome not in prep.VARIANTS:
                print(f"  variante desconhecida ignorada: {variante_nome}")
                continue
            itens: list[ItemResult] = []
            perfil = errors_module.ErrorProfile()
            latencias: list[float] = []
            picos: list[float] = []

            for linha in amostras:
                caminho = args.corpus / "images" / linha.image_path
                referencia, _, _ = read_reference(args.corpus / "ground_truth" / linha.ground_truth_path)
                try:
                    with Image.open(caminho) as handle:
                        imagem = handle.copy()
                    variante = prep.VARIANTS[variante_nome](imagem)
                except Exception as exc:
                    itens.append(ItemResult(str(linha.sample_id), referencia, "", status="failed"))
                    registros.append({"engine": engine_id, "variant": variante_nome,
                                      "sample_id": linha.sample_id, "status": "failed",
                                      "error": f"pré-processamento: {type(exc).__name__}",
                                      "hypothesis": "", "latency_ms": 0, "cer": None, "wer": None})
                    continue

                tracemalloc.start()
                resultado = motor.recognize(variante.image)
                _, pico = tracemalloc.get_traced_memory()
                tracemalloc.stop()
                picos.append(pico / 1024 / 1024)
                latencias.append(resultado.latency_ms)

                estado = "failed" if resultado.error and not resultado.text else "ok"
                item = ItemResult(str(linha.sample_id), referencia, resultado.text, status=estado)
                itens.append(item)
                errors_module.profile(referencia, resultado.text if estado == "ok" else "", perfil)
                registros.append({
                    "engine": engine_id, "variant": variante_nome, "sample_id": linha.sample_id,
                    "image": linha.image_path, "language": linha.language, "status": estado,
                    "error": resultado.error or "", "latency_ms": resultado.latency_ms,
                    "engine_lines": resultado.line_count, "engine_confidence": resultado.confidence,
                    "ref_chars": item.ref_chars, "ref_words": item.ref_words,
                    "cer": item.cer, "wer": item.wer, "exact_match": item.exact_match,
                    "substitutions": item.chars.substitutions, "deletions": item.chars.deletions,
                    "insertions": item.chars.insertions,
                    "hypothesis": resultado.text,
                })

            total = aggregate(itens)
            latencias_ordenadas = sorted(latencias)
            resumo = {
                "run_version": RUN_VERSION, "metric_version": METRIC_VERSION,
                "engine": engine_id, "engine_version": motor.version(), "variant": variante_nome,
                "samples": len(itens), "load_ms": carregamento_ms,
                "cer_micro": total.cer_micro, "cer_macro": total.cer_macro,
                "wer_micro": total.wer_micro, "exact_match_rate": total.exact_match_rate,
                "ref_chars": total.ref_chars, "ref_words": total.ref_words,
                "items_by_status": total.items_by_status,
                "latency_ms_mean": round(sum(latencias) / len(latencias), 1) if latencias else None,
                "latency_ms_median": latencias_ordenadas[len(latencias_ordenadas) // 2] if latencias else None,
                "latency_ms_p95": (latencias_ordenadas[min(len(latencias_ordenadas) - 1,
                                   int(0.95 * len(latencias_ordenadas)))] if latencias else None),
                "peak_mem_mb_max": round(max(picos), 1) if picos else None,
                "errors": perfil.as_dict(),
            }
            resumos.append(resumo)
            cer = "n/d" if total.cer_micro is None else f"{total.cer_micro:.4f}"
            wer = "n/d" if total.wer_micro is None else f"{total.wer_micro:.4f}"
            print(f"  {variante_nome:<14} CER={cer}  WER={wer}  EM={total.exact_match_rate:.2f}  "
                  f"lat.med={resumo['latency_ms_median']} ms")
        motor.unload()

    if registros:
        campos = sorted({chave for registro in registros for chave in registro})
        with (args.out / "htr_benchmark.csv").open("w", encoding="utf-8", newline="") as handle:
            escritor = csv.DictWriter(handle, fieldnames=campos)
            escritor.writeheader()
            escritor.writerows(registros)
    (args.out / "htr_benchmark.json").write_text(json.dumps({
        "run_version": RUN_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "corpus": {"root": str(args.corpus), "pairs": corpus.pairs,
                   "manifest_version": corpus.manifest_version},
        "summaries": resumos,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nresultados: {args.out}/htr_benchmark.csv e htr_benchmark.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
