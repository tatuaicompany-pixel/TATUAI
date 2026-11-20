"""Benchmark da revisão pós-OCR por LLM: CER/WER antes × depois contra a referência (ground truth).

Provedores:
- `none`         — linha de base: o texto final é a saída do OCR (nenhuma revisão).
- `groq`         — API Groq REAL (exige GROQ_API_KEY ou o cofre local; consome créditos).
- `sim-adversarial` — SIMULAÇÃO, não mede a Groq: um "LLM" que propõe todas as correções verdadeiras MAIS
                   alterações indevidas (sinônimos, números, nomes, palavras inventadas, trocas visuais
                   plausíveis). Mede o que o validador aceita e rejeita.

Corpora: `pt-1` (desenvolvimento) e `pt-2` (validação separada, com armadilhas de correção excessiva).
Prompts: `--prompt 1 2` compara versões de `prompts.PROMPTS` (padrão: a versão padrão do módulo).

Métricas (lab/metrics.py, lnx-bench-1): CER e WER micro com normalização `fiel` (NFC), precisão/revocação/F1 das
correções por posição de palavra, correções indevidas em itens sem erro, latência, tokens e custo (se configurado).
A confiança do LLM nunca entra em nenhuma métrica.

Uso (na raiz do projeto, com o Python oficial):
    & $py -X utf8 lab\\llm_postprocess\\bench_cli.py --provider none sim-adversarial --mode selective contextual
    & $py -X utf8 lab\\llm_postprocess\\bench_cli.py --corpus pt-1 pt-2 --provider none groq --prompt 1 2
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for entry in (str(ROOT / "src"), str(ROOT)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from lab.llm_postprocess import corpus_pt, corpus_pt2  # noqa: E402
from lab.llm_postprocess.corpus_pt import ADVERSARIAL  # noqa: E402
from lab.metrics import ItemResult, aggregate  # noqa: E402
from lens_next.postprocess.llm import GroqConfig, GroqTextPostProcessor, HttpResponse  # noqa: E402
from lens_next.postprocess.llm.prompts import DEFAULT_PROMPT_VERSION, PROMPTS  # noqa: E402

BENCH_VERSION = "llm-postprocess-bench/2"
CORPORA = {"pt-1": (corpus_pt.CORPUS_ID, corpus_pt.ITEMS), "pt-2": (corpus_pt2.CORPUS_ID, corpus_pt2.ITEMS)}
# Para medir a API real com folga de limite de requisições (429 respeita Retry-After).
BENCH_MIN_RETRIES = 5
BENCH_MIN_TOTAL_SECONDS = 300.0
_PUNCT = ".,;:!?…\"'()"


def _sim_transport(proposals_for: dict[str, list[tuple[str, str]]]):
    """Transporte simulado: responde com as propostas do item cujo texto está no trecho enviado."""

    def transport(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> HttpResponse:
        payload = json.loads(body or b"{}")
        segments = json.loads(payload["messages"][1]["content"].split("Trechos (JSON):\n", 1)[1])
        corrections = []
        for segment in segments:
            for item_text, pairs in proposals_for.items():
                if segment["text"] in item_text or item_text in segment["text"]:
                    for original, corrected in pairs:
                        if original in segment["text"]:
                            corrections.append({"segment_id": segment["segment_id"], "original": original,
                                                "corrected": corrected, "type": "character_confusion",
                                                "reason": "simulação"})
        content = json.dumps({"corrections": corrections}, ensure_ascii=False)
        data = {"model": "simulado", "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}
        return HttpResponse(200, {}, json.dumps(data).encode("utf-8"))

    return transport


def _adversarial_proposals(item: dict[str, str]) -> list[tuple[str, str]]:
    pairs = []
    for ocr_word, ref_word in zip(item["ocr"].split(), item["reference"].split()):
        if ocr_word != ref_word:
            pairs.append((ocr_word.strip(_PUNCT), ref_word.strip(_PUNCT)))
    words = {w.strip(_PUNCT) for w in item["ocr"].split()}
    pairs.extend((a, b) for a, b in ADVERSARIAL if a in words)
    return pairs


def word_scores(ocr: str, reference: str, final: str) -> dict[str, int] | None:
    o, r, f = ocr.split(), reference.split(), final.split()
    if not (len(o) == len(r) == len(f)):
        return None
    scores = {"tp": 0, "fp": 0, "fn": 0, "over": 0, "errors": 0, "changed": 0}
    for ow, rw, fw in zip(o, r, f):
        error, changed, right = ow != rw, fw != ow, fw == rw
        scores["errors"] += error
        scores["changed"] += changed
        if changed and right and error:
            scores["tp"] += 1
        elif changed and not right:
            scores["fp"] += 1
            scores["over"] += not error
        if error and not right:
            scores["fn"] += 1
    return scores


def run(provider: str, mode: str, config: GroqConfig | None, *, corpus: str = "pt-1",
        prompt: str | None = None) -> dict[str, Any]:
    corpus_id, items = CORPORA[corpus]
    per_item = []
    before, after = [], []
    totals = {"tp": 0, "fp": 0, "fn": 0, "over": 0, "errors": 0, "changed": 0}
    misaligned = 0
    latencies, tokens, requests, cost = [], 0, 0, 0.0
    prompt_tokens = completion_tokens = 0
    statuses: dict[str, int] = {}
    prompt_version = prompt or DEFAULT_PROMPT_VERSION
    for item in items:
        started = time.perf_counter()
        if provider == "none":
            final, status, accepted, rejected, outcome = item["ocr"], "baseline", 0, 0, None
        else:
            if provider == "sim-adversarial":
                cfg = GroqConfig(api_key="simulacao-sem-rede-0000000000000000", key_source="env", model="simulado",
                                 prompt_version=prompt_version)
                processor = GroqTextPostProcessor(cfg, transport=_sim_transport({item["ocr"]: _adversarial_proposals(item)}))
            else:
                processor = GroqTextPostProcessor(replace(config, prompt_version=prompt_version))  # type: ignore[arg-type]
            outcome = processor.process(item["ocr"], language="pt", mode=mode)  # type: ignore[arg-type]
            final, status = outcome.final_text, outcome.correction_status
            accepted, rejected = outcome.accepted, outcome.rejected
            tokens += outcome.usage.total_tokens
            prompt_tokens += outcome.usage.prompt_tokens
            completion_tokens += outcome.usage.completion_tokens
            requests += outcome.usage.requests
            cost += outcome.usage.estimated_cost_usd or 0.0
            if outcome.usage.requests:
                latencies.append(outcome.usage.latency_ms_total)
        statuses[status] = statuses.get(status, 0) + 1
        before.append(ItemResult(item["id"], item["reference"], item["ocr"]))
        after.append(ItemResult(item["id"], item["reference"], final))
        scores = word_scores(item["ocr"], item["reference"], final)
        if scores is None:
            misaligned += 1
        else:
            for key in totals:
                totals[key] += scores[key]
        per_item.append({
            "id": item["id"], "kind": item["kind"], "status": status, "accepted": accepted, "rejected": rejected,
            "cer_before": before[-1].cer, "cer_after": after[-1].cer, "wer_before": before[-1].wer,
            "wer_after": after[-1].wer, "final": final, "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
            "corrections": [] if outcome is None else [
                {"original": r.original, "corrected": r.corrected, "status": r.status, "code": r.rejection_code,
                 "edit_class": r.edit_class, "evidence": r.evidence} for r in outcome.correction_details],
        })
    agg_before, agg_after = aggregate(before), aggregate(after)
    precision = totals["tp"] / (totals["tp"] + totals["fp"]) if totals["tp"] + totals["fp"] else None
    recall = totals["tp"] / (totals["tp"] + totals["fn"]) if totals["tp"] + totals["fn"] else None
    f1 = (2 * precision * recall / (precision + recall)) if precision and recall else (0.0 if precision == 0 or recall == 0 else None)
    clean_items = [p for p in per_item if p["kind"] == "clean"]
    ocr_by_id = {i["id"]: i["ocr"] for i in items}
    return {
        "corpus": corpus_id, "provider": provider, "mode": mode if provider != "none" else "-",
        "prompt": prompt_version if provider != "none" else "-", "items": len(items),
        "cer_before": agg_before.cer_micro, "cer_after": agg_after.cer_micro,
        "wer_before": agg_before.wer_micro, "wer_after": agg_after.wer_micro,
        "cer_delta_pp": None if agg_before.cer_micro is None else round((agg_after.cer_micro - agg_before.cer_micro) * 100, 3),
        "wer_delta_pp": None if agg_before.wer_micro is None else round((agg_after.wer_micro - agg_before.wer_micro) * 100, 3),
        "word_errors_in_ocr": totals["errors"], "words_changed": totals["changed"],
        "true_corrections": totals["tp"], "wrong_or_harmful_changes": totals["fp"], "missed_errors": totals["fn"],
        "over_corrections_of_correct_words": totals["over"],
        "precision": precision, "recall": recall, "f1": f1, "misaligned_items": misaligned,
        "clean_items_changed": sum(1 for p in clean_items if p["final"] != ocr_by_id[p["id"]]),
        "clean_items": len(clean_items), "statuses": statuses,
        "requests": requests, "total_tokens": tokens, "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "latency_ms_mean": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "latency_ms_max": round(max(latencies), 1) if latencies else None,
        "estimated_cost_usd": round(cost, 6) if provider == "groq" and config and config.price_input_per_mtok is not None else None,
        "per_item": per_item,
    }


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.2f}%"


def markdown(report: dict[str, Any]) -> str:
    corpora = ", ".join(f"`{CORPORA[c][0]}` ({len(CORPORA[c][1])} itens)" for c in report["corpora"])
    lines = [f"# Benchmark da revisão pós-OCR — {report['generated_at'][:10]}", "",
             f"- Corpora: {corpora} — erros de OCR sintéticos; ver `lab/llm_postprocess/corpus_pt*.py`",
             f"- Benchmark: `{BENCH_VERSION}` · métricas `lab/metrics.py` (normalização `fiel` = NFC)",
             f"- Modelo Groq: {report.get('groq_model') or 'não executado'}", "",
             "| Corpus | Provedor | Prompt | Modo | CER antes | CER depois | WER antes | WER depois | Precisão | Revocação | F1 | Alterações indevidas (total / em palavras corretas) | Itens limpos alterados | Requisições | Tokens (entrada/saída) | Latência média | Situações |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for run_ in report["runs"]:
        lines.append(
            f"| {run_['corpus']} | {run_['provider']} | {run_['prompt']} | {run_['mode']} | {_pct(run_['cer_before'])} | "
            f"{_pct(run_['cer_after'])} | {_pct(run_['wer_before'])} | {_pct(run_['wer_after'])} | "
            f"{_pct(run_['precision'])} | {_pct(run_['recall'])} | {_pct(run_['f1'])} | "
            f"{run_['wrong_or_harmful_changes']} / {run_['over_corrections_of_correct_words']} | "
            f"{run_['clean_items_changed']}/{run_['clean_items']} | {run_['requests']} | "
            f"{run_['total_tokens']} ({run_['prompt_tokens']}/{run_['completion_tokens']}) | "
            f"{run_['latency_ms_mean'] or '—'} ms | {json.dumps(run_['statuses'], ensure_ascii=False)} |")
    lines += ["", "Observações:", "- `sim-adversarial` é SIMULAÇÃO: mede o validador diante de um LLM que acerta tudo e "
              "também tenta alterações indevidas. Não é medida da Groq.",
              "- Precisão/revocação contam palavras por posição (os corpora preservam o número de palavras).",
              "- CER/WER: menor é melhor. Cada execução real é uma amostra: a saída do LLM varia entre execuções.",
              "- Situações `unavailable`/`partial` indicam falha de API (ex.: limite de requisições): o item ficou com o texto do OCR."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", nargs="+", default=["none", "sim-adversarial"],
                        choices=("none", "groq", "sim-adversarial"))
    parser.add_argument("--mode", nargs="+", default=["selective", "contextual"], choices=("auto", "selective", "contextual"))
    parser.add_argument("--corpus", nargs="+", default=["pt-1"], choices=tuple(CORPORA))
    parser.add_argument("--prompt", nargs="+", default=None,
                        help="versões do prompt (ex.: 1 2 ou ocr-review-prompt/2); padrão: a do módulo")
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "llm_postprocess")
    args = parser.parse_args(argv)
    prompts = [p if p.startswith("ocr-review-prompt/") else f"ocr-review-prompt/{p}" for p in (args.prompt or [DEFAULT_PROMPT_VERSION])]
    unknown = [p for p in prompts if p not in PROMPTS]
    if unknown:
        parser.error(f"prompt desconhecido: {unknown}; disponíveis: {list(PROMPTS)}")
    config = None
    if "groq" in args.provider:
        config = GroqConfig.from_env()
        if not config.available:
            print(json.dumps({"ok": False, "error": config.unavailable_reason()}, ensure_ascii=False))
            return 2
        config = replace(config, max_retries=max(config.max_retries, BENCH_MIN_RETRIES),
                         max_total_seconds=max(config.max_total_seconds, BENCH_MIN_TOTAL_SECONDS))
    runs = []
    for corpus in args.corpus:
        for provider in args.provider:
            for prompt in (prompts if provider != "none" else [None]):
                for mode in (args.mode if provider != "none" else ["-"]):
                    runs.append(run(provider, mode, config, corpus=corpus, prompt=prompt))
                    print(json.dumps({k: v for k, v in runs[-1].items() if k != "per_item"}, ensure_ascii=False),
                          flush=True)
    stamp = datetime.now(timezone.utc)
    report = {"bench": BENCH_VERSION, "corpora": args.corpus, "generated_at": stamp.isoformat(),
              "groq_model": config.model if config else None, "prompts": prompts, "runs": runs}
    args.out.mkdir(parents=True, exist_ok=True)
    name = f"{stamp:%Y-%m-%d}-{'+'.join(args.corpus)}-{'-'.join(args.provider)}"
    if "groq" in args.provider or "sim-adversarial" in args.provider:
        name += "-prompt" + "+".join(p.rsplit("/", 1)[-1] for p in prompts)
    (args.out / f"{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.out / f"{name}.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"ok": True, "report": str(args.out / f"{name}.md")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
