"""Relatório por escrita/idioma a partir de um results.json do `eval_cli.py` (lnx-bench-1, LAB).

Recalcula, sem rodar OCR de novo, as métricas pedidas pela missão multilíngue de 2026-11-04:

* CER micro (ponto de código NFC, oficial) com IC 95% por reamostragem de páginas;
* CER por grafema (aproximação declarada: base + marcas combinantes/ZWJ/ZWNJ) — mostra erros em sinais vocálicos,
  virama, nukta, harakat e acentos combinados que o CER por ponto de código dilui;
* WER micro por espaço — **não reportado** para escritas sem espaço entre palavras (tailandês, chinês/japonês):
  a política está em `NO_SPACE_GROUPS` e em docs/ai/evaluation-protocol.md;
* exact match por página e por linha; acerto da escrita (só modo auto); estados da identificação;
* proxy de detecção/recorte: nº de linhas emitidas == nº de linhas de referência (o conjunto sintético não tem caixas
  anotadas, então IoU/precisão/revocação de caixas não são mensuráveis aqui);
* taxa de falha: página com hipótese vazia;
* latência por página p50/p90/p95 (sem carga a frio) e vazão sequencial derivada (páginas/min = 60000/média);
* comparação com a linha de base latina do mesmo modo e variante (Δ CER em p.p.).

Uso:  python -X utf8 lab/ppocrv5/report_cli.py --results reports/ppocrv5/<run>/results.json --out <dir>
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # lab/

from metrics import ItemResult, aggregate, align, bootstrap_ratio, normalize, percentile  # noqa: E402

REPORT_VERSION = "ppocrv5-report/1"
NO_SPACE_GROUPS = {"thai", "cjk"}  # WER por espaço não tem significado linguístico nesses grupos
_JOINERS = {"‌", "‍"}


def graphemes(text: str) -> list[str]:
    """Aproximação de agrupamento por grafema: caractere base seguido de marcas (Mn/Mc/Me) e ZWJ/ZWNJ.

    Não implementa UAX #29 completo (conjuntos índicos via virama ficam separados por consoante); é suficiente
    para tornar visíveis erros em marcas combinantes, que é o objetivo declarado.
    """

    clusters: list[str] = []
    for ch in normalize(text):
        if clusters and (unicodedata.category(ch).startswith("M") or ch in _JOINERS
                         or clusters[-1][-1] in _JOINERS):
            clusters[-1] += ch
        else:
            clusters.append(ch)
    return clusters


def _group_key(record: dict) -> str:
    return record["expected"] or f"sem-suporte:{record['script']}"


def _row(rows: list[dict]) -> dict:
    results = [ItemResult(r["item"], r["reference"], r["hypothesis"]) for r in rows]
    agg = aggregate(results)
    ci = bootstrap_ratio([r.chars.total for r in results], [r.ref_chars for r in results])
    g_edits = [align(graphemes(r["reference"]), graphemes(r["hypothesis"])).total for r in rows]
    g_ref = [len(graphemes(r["reference"])) for r in rows]
    lat = [r["latency_ms"] for r in rows]
    checks = [r["script_ok"] for r in rows if r.get("script_ok") is not None]
    ref_lines = [len(r["reference"].split("\n")) for r in rows]
    hyp_lines = [len([x for x in r["hypothesis"].split("\n") if x.strip()]) for r in rows]
    statuses: dict[str, int] = defaultdict(int)
    for r in rows:
        statuses[str(r.get("status"))] += 1
    mean = statistics.fmean(lat)
    return {
        "pages": len(rows), "lines": sum(r["lines_total"] for r in rows), "ref_chars": agg.ref_chars,
        "cer": agg.cer_micro, "cer_ci95": [ci["low"], ci["high"]],
        "cer_grapheme": sum(g_edits) / max(1, sum(g_ref)),
        "wer": agg.wer_micro,
        "page_exact": agg.exact_match_rate,
        "line_exact": sum(r["lines_exact"] for r in rows) / max(1, sum(r["lines_total"] for r in rows)),
        "script_id": (sum(checks) / len(checks)) if checks else None,
        "statuses": dict(statuses),
        "line_count_match": sum(h == f for h, f in zip(hyp_lines, ref_lines)) / len(rows),
        "failure_rate": sum(1 for r in rows if not r["hypothesis"].strip()) / len(rows),
        "lat_p50": percentile(lat, 0.50), "lat_p90": percentile(lat, 0.90), "lat_p95": percentile(lat, 0.95),
        "pages_per_min": 60000 / mean if mean else None,
    }


def build(data: dict) -> dict:
    buckets: dict[tuple[str, str, str, str], list[dict]] = defaultdict(list)
    for r in data["records"]:
        buckets[("script", r["mode"], _group_key(r), r["variant"])].append(r)
        buckets[("lang", r["mode"], r["lang"], r["variant"])].append(r)
        buckets[("all", r["mode"], "*", r["variant"])].append(r)
    table = []
    for (level, mode, group, variant), rows in sorted(buckets.items()):
        row = {"level": level, "mode": mode, "group": group, "variant": variant, **_row(rows)}
        if group in NO_SPACE_GROUPS or (level == "lang" and rows[0]["expected"] in NO_SPACE_GROUPS):
            row["wer"] = None
            row["wer_note"] = "sem espaço entre palavras: WER por espaço não reportado"
        table.append(row)
    base = {(t["mode"], t["variant"]): t["cer"] for t in table if t["level"] == "script" and t["group"] == "latin"}
    for t in table:
        b = base.get((t["mode"], t["variant"]))
        t["delta_cer_vs_latin_pp"] = None if b is None or t["cer"] is None else round(100 * (t["cer"] - b), 2)
    return {"report_version": REPORT_VERSION, "source_meta": data.get("meta"), "rows": table}


def _pct(v, digits=1):
    return "—" if v is None else f"{100 * v:.{digits}f}"


def to_markdown(report: dict, level: str = "script") -> str:
    head = ("| Modo | Grupo | Var. | Pág. | CER % [IC95] | CER graf. % | WER % | EM pág. % | EM linha % | Escrita % |"
            " Linhas = GT % | Falha % | p50/p90/p95 ms | Δ CER vs latina p.p. |\n|" + "---|" * 14)
    out = [head]
    for t in report["rows"]:
        if t["level"] != level:
            continue
        lo, hi = t["cer_ci95"]
        out.append(
            f"| {t['mode']} | {t['group']} | {t['variant']} | {t['pages']} | {_pct(t['cer'], 2)} "
            f"[{_pct(lo, 2)}–{_pct(hi, 2)}] | {_pct(t['cer_grapheme'], 2)} | {_pct(t['wer'])} | {_pct(t['page_exact'], 0)} | "
            f"{_pct(t['line_exact'], 0)} | {_pct(t['script_id'], 0)} | {_pct(t['line_count_match'], 0)} | "
            f"{_pct(t['failure_rate'], 0)} | {t['lat_p50']:.0f}/{t['lat_p90']:.0f}/{t['lat_p95']:.0f} | "
            f"{'—' if t['delta_cer_vs_latin_pp'] is None else t['delta_cer_vs_latin_pp']} |")
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.results.read_text(encoding="utf-8"))
    report = build(data)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# Relatório por escrita\n", f"Fonte: `{args.results.as_posix()}` · `{REPORT_VERSION}`\n",
          "## Por reconhecedor esperado\n", to_markdown(report, "script"),
          "\n## Por idioma\n", to_markdown(report, "lang"), "\n## Todas as páginas\n", to_markdown(report, "all")]
    (args.out / "report.md").write_text("\n".join(md), encoding="utf-8")
    print(to_markdown(report, "script"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
