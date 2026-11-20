"""Agrega execuções da Fase 7 e gera os relatórios finais.

Lê uma ou mais pastas ``phase7_runs/<run_id>/results.json`` e produz, em ``reports/htr``:

* ``phase7_benchmark.json`` / ``phase7_benchmark.csv`` — resultados por item e resumos;
* ``phase7_model_comparison.md`` — ranking por CER estrito, idioma, estratégia e pré-processamento;
* ``phase7_language_matrix.md`` — matriz documentado × medido, idioma por idioma;
* ``phase7_error_analysis.md`` — confusões, acentos, pontuação, dígitos, linhas perdidas;
* ``phase7_architecture_recommendation.md`` — três recomendações independentes;
* ``phase7_per_image.md`` / ``phase7_per_image.csv`` — relatório individual por imagem;
* ``phase7_manual_review.csv`` — planilha de revisão manual (sem classificação inventada).

Nenhum número é escrito à mão: todos vêm dos ``results.json``. Modelo não executado não entra no
ranking; aparece como indisponível com o motivo.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

RAIZ_LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ_LAB))

import errors as errors_module  # noqa: E402
from metrics import ItemResult, aggregate  # noqa: E402
from phase7_cli import _agg, _latency  # noqa: E402

MERGE_VERSION = "phase7-benchmark/1"
VARIANT_ORDER = ("original", "grayscale", "autocontrast", "clahe", "sauvola", "otsu", "upscale2x")


# --------------------------------------------------------------------------- utilidades de texto

def fmt(valor: Any, casas: int = 3) -> str:
    if valor is None:
        return "n/d"
    if isinstance(valor, float):
        return f"{valor:.{casas}f}"
    return str(valor)


def pct(valor: Any, casas: int = 1) -> str:
    return "n/d" if valor is None else f"{100 * valor:.{casas}f}%"


def ci(boot: dict[str, Any] | None) -> str:
    if not boot:
        return "n/d"
    ponto, baixo, alto = boot.get("point"), boot.get("low"), boot.get("high")
    if ponto is None:
        return "n/d"
    return f"{ponto:.3f} [{fmt(baixo)}–{fmt(alto)}]"


def curto(texto: str, limite: int = 90) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= limite else texto[: limite - 1] + "…"


def celula(texto: Any) -> str:
    return str(texto if texto is not None else "").replace("|", "\\|").replace("\n", " ")


def visivel(texto: Any) -> str:
    """Torna quebra de linha/tab visíveis em listas de confusões, sem sumir com o caractere."""

    return (str(texto).replace("\r", "").replace("\n", "⏎").replace("\t", "⇥")
            .replace(" ", "·") if texto not in (None, " ") else str(texto))


def tabela(cabecalhos: list[str], linhas: Iterable[Iterable[Any]]) -> str:
    saida = ["| " + " | ".join(cabecalhos) + " |",
             "|" + "|".join("---" for _ in cabecalhos) + "|"]
    for linha in linhas:
        saida.append("| " + " | ".join(celula(c) for c in linha) + " |")
    return "\n".join(saida)


# --------------------------------------------------------------------------- carga

def _resultados(caminho: Path) -> list[Path]:
    if caminho.is_file() and caminho.name == "results.json":
        return [caminho]
    if caminho.is_dir():
        diretos = sorted(caminho.glob("*/results.json"))
        if diretos:
            return diretos
        if (caminho / "results.json").is_file():
            return [caminho / "results.json"]
    return []


def carregar_runs(caminhos: list[Path]) -> tuple[list[dict], list[dict], list[str]]:
    runs: list[dict] = []
    rows: list[dict] = []
    avisos: list[str] = []
    vistos: dict[tuple, dict] = {}
    for caminho in caminhos:
        for arquivo in _resultados(caminho):
            try:
                dados = json.loads(arquivo.read_text(encoding="utf-8"))
            except Exception as exc:
                avisos.append(f"{arquivo}: não foi possível ler ({type(exc).__name__}: {exc})")
                continue
            runs.append({"path": str(arquivo), "data": dados})
            for motor in dados.get("engines", []):
                meta = {k: v for k, v in motor.items() if k != "items"}
                variantes_meta = motor.get("variants", {}) if isinstance(motor.get("variants"), dict) else {}
                for item in motor.get("items", []):
                    chave = (motor.get("engine"), item.get("variant"), item.get("sample_id"))
                    linha = {**item, "engine": motor.get("engine"),
                             "engine_name": motor.get("name"), "engine_runtime": motor.get("runtime"),
                             "engine_strategy": motor.get("strategy"),
                             "engine_version": motor.get("version"),
                             "engine_status": motor.get("status"), "engine_card": motor.get("card"),
                             "run_path": str(arquivo),
                             "memory_meta": (variantes_meta.get(item.get("variant"), {}) or {}).get("memory")}
                    if chave in vistos:
                        avisos.append(f"duplicata ignorada: {chave} em {arquivo}")
                        continue
                    vistos[chave] = linha
                    rows.append(linha)
    return runs, rows, avisos


# --------------------------------------------------------------------------- agregação

def _item(row: dict, form: str = "fiel") -> ItemResult:
    return ItemResult(str(row.get("sample_id")), row.get("reference") or "",
                      row.get("hypothesis") or "", status=row.get("status") or "ok", form=form)


def _por_idioma(rows: list[dict], *, bootstrap: int, seed: int, engine: str, variant: str) -> dict[str, Any]:
    saida: dict[str, Any] = {}
    idiomas = sorted({r.get("language") or "unknown" for r in rows})
    for idioma in idiomas:
        selecionados = [r for r in rows if (r.get("language") or "unknown") == idioma]
        if not selecionados:
            continue
        itens = [_item(r) for r in selecionados]
        itens_norm = [_item(r, "normalizado") for r in selecionados]
        saida[idioma] = {
            "n": len(selecionados),
            "strict": _agg(itens, bootstrap=bootstrap, seed=seed,
                           scope=f"{engine}/{variant}/{idioma}"),
            "normalized": _agg(itens_norm, bootstrap=bootstrap, seed=seed,
                               scope=f"{engine}/{variant}/{idioma}"),
        }
    return saida


def _line_counts(rows: list[dict]) -> dict[str, Any]:
    motores = [int(r["engine_lines"]) for r in rows if r.get("engine_lines") is not None]
    refs = [int(r["ref_lines"]) for r in rows if r.get("ref_lines") is not None]
    pares = [(int(r["engine_lines"]), int(r["ref_lines"])) for r in rows
             if r.get("engine_lines") is not None and r.get("ref_lines") is not None]
    exatos = sum(1 for a, b in pares if a == b)
    erro_abs = sum(abs(a - b) for a, b in pares)
    return {
        "engine_total": sum(motores) if motores else None,
        "reference_total": sum(refs) if refs else None,
        "pairs": len(pares),
        "exact_count": exatos,
        "exact_rate": (exatos / len(pares)) if pares else None,
        "mae": (erro_abs / len(pares)) if pares else None,
    }


def agregar(rows: list[dict], *, bootstrap: int, seed: int) -> dict[str, Any]:
    motores: dict[str, dict] = {}
    for row in rows:
        engine = row["engine"]
        if engine not in motores:
            motores[engine] = {
                "engine": engine, "name": row.get("engine_name"),
                "runtime": row.get("engine_runtime"), "strategy": row.get("engine_strategy"),
                "version": row.get("engine_version"), "status": row.get("engine_status"),
                "card": row.get("engine_card") or {}, "variants": {},
            }
        variant = row.get("variant") or "original"
        info = motores[engine]["variants"].setdefault(variant, {"rows": []})
        info["rows"].append(row)

    for engine, info in motores.items():
        saida_variantes: dict[str, Any] = {}
        for variant, dados in info["variants"].items():
            selecionados = dados["rows"]
            itens = [_item(r) for r in selecionados]
            itens_norm = [_item(r, "normalizado") for r in selecionados]
            perfil = errors_module.ErrorProfile()
            for r in selecionados:
                if (r.get("status") or "ok") == "ok":
                    errors_module.profile(r.get("reference") or "", r.get("hypothesis") or "", perfil)
            latencias = [float(r["latency_ms"]) for r in selecionados if r.get("latency_ms") is not None]
            memorias = [r["memory_meta"] for r in selecionados if isinstance(r.get("memory_meta"), dict)]
            memoria = {
                "rss_delta_mb_median": (max((m.get("rss_delta_mb_median") or 0 for m in memorias),
                                           default=0) or None) if memorias else None,
                "rss_delta_mb_max": (max((m.get("rss_delta_mb_max") or 0 for m in memorias),
                                         default=0) or None) if memorias else None,
                "tracemalloc_peak_mb_max": (max((m.get("tracemalloc_peak_mb_max") or 0 for m in memorias),
                                                default=0) or None) if memorias else None,
            }
            saida_variantes[variant] = {
                "n": len(selecionados),
                "strict": _agg(itens, bootstrap=bootstrap, seed=seed,
                               scope=f"{engine}/{variant}/all_inputs"),
                "normalized": _agg(itens_norm, bootstrap=bootstrap, seed=seed,
                                   scope=f"{engine}/{variant}/all_inputs"),
                "by_language": _por_idioma(selecionados, bootstrap=bootstrap, seed=seed,
                                           engine=engine, variant=variant),
                "latency_ms": _latency(latencias),
                "memory": memoria,
                "line_counts": _line_counts(selecionados),
                "errors": perfil.as_dict(),
            }
        info["variants"] = {v: saida_variantes[v] for v in
                            sorted(saida_variantes, key=lambda x: (VARIANT_ORDER.index(x)
                                                                   if x in VARIANT_ORDER else 99, x))}
    return motores


# --------------------------------------------------------------------------- ranking

def _ordenar(linhas: list[dict]) -> list[dict]:
    return sorted(linhas, key=lambda r: (r["cer"] is None, r["cer"] if r["cer"] is not None else 9e9,
                                         r["wer"] if r["wer"] is not None else 9e9))


def _linha_ranking(engine: str, info: dict, variant: str, summary: dict, *, subset: bool) -> dict:
    estrito = summary["strict"]
    boot = estrito.get("bootstrap", {}).get("cer_strict", {})
    return {
        "engine": engine, "name": info.get("name"), "runtime": info.get("runtime"),
        "strategy": info.get("strategy"), "version": info.get("version"),
        "variant": variant, "n": summary.get("n"),
        "cer": estrito.get("cer_micro"), "cer_ci": boot,
        "wer": estrito.get("wer_micro"), "em": estrito.get("exact_match_rate"),
        "precision": estrito.get("precision_micro"), "recall": estrito.get("recall_micro"),
        "f1": estrito.get("f1_micro"),
        "latency_median_ms": summary.get("latency_ms", {}).get("median_ms"),
        "line_counts": summary.get("line_counts", {}),
        "subset": subset,
    }


def rankings(motores: dict[str, Any], *, full_ids: set[int], subset_ids: set[int]) -> dict[str, Any]:
    page: list[dict] = []
    linecrops: list[dict] = []
    detregions: list[dict] = []
    for engine, info in motores.items():
        if info.get("status") != "ok" or engine == "null":
            continue
        for variant, summary in info.get("variants", {}).items():
            if variant != "original":
                continue
            subset = (summary.get("n") or 0) < (len(full_ids) if full_ids else 30)
            linha = _linha_ranking(engine, info, variant, summary, subset=subset)
            estrategia = info.get("strategy")
            if estrategia == "page":
                page.append(linha)
            elif estrategia == "linecrops":
                linecrops.append(linha)
            elif estrategia == "detregions":
                detregions.append(linha)
    return {
        "page_original_strict_cer": _ordenar(page),
        "linecrops_original_strict_cer": _ordenar(linecrops),
        "detregions_original_strict_cer": _ordenar(detregions),
    }


# --------------------------------------------------------------------------- relatórios markdown

def _linhas_txt(lc: dict[str, Any] | None) -> str:
    lc = lc or {}
    motor, ref = lc.get("engine_total"), lc.get("reference_total")
    if motor is None or ref is None:
        return "n/d"
    return f"{motor}/{ref}"


def _cabecalho(titulo: str, runs: list[dict]) -> list[str]:
    datas = sorted({r["data"].get("generated_at") for r in runs if r["data"].get("generated_at")})
    return [f"# {titulo}", "",
            f"Gerado em {datetime.now(timezone.utc).isoformat()} a partir de {len(runs)} execução(ões) "
            f"da Fase 7.", "",
            f"Execuções: {', '.join(datas) if datas else 'n/d'}.", "",
            "**Modo estrito é a classificação principal**: NFC e nada mais. Acento, caixa, pontuação, "
            "espaço e quebra de linha contam como erro. O modo normalizado só reduz espaços e é "
            "secundário. CER pode passar de 1,0; não é acurácia.", ""]


def relatorio_comparativo(motores: dict[str, Any], ranking: dict[str, Any], runs: list[dict],
                          rows: list[dict]) -> str:
    linhas = _cabecalho("Fase 7 — Comparação de motores", runs)
    page = ranking["page_original_strict_cer"]
    linecrops = ranking["linecrops_original_strict_cer"]
    detregions = ranking["detregions_original_strict_cer"]

    linhas += ["## 1. Ranking principal — página integral, original", "",
               "Critério: CER estrito micro, todas as entradas no denominador (falha = hipótese vazia). "
               "IC de 95% por bootstrap de imagens; com 30 imagens é evidência exploratória.", ""]
    if page:
        linhas.append(tabela(
            ["#", "motor", "escopo", "runtime", "n", "CER estrito (IC 95%)", "WER", "EM", "P", "R", "F1",
             "latência mediana", "linhas motor/ref"],
            [[i + 1, e["engine"], "subconjunto" if e.get("subset") else "completo", e["runtime"], e["n"],
              ci(e["cer_ci"]), fmt(e["wer"]), fmt(e["em"], 4),
              fmt(e["precision"]), fmt(e["recall"]), fmt(e["f1"]),
              "n/d" if e["latency_median_ms"] is None else f"{e['latency_median_ms']:.0f} ms",
              _linhas_txt(e["line_counts"])]
             for i, e in enumerate(page)]))
    else:
        linhas.append("Nenhum motor de página foi executado com sucesso.")

    linhas += ["", "### Ranking por recortes de linha (segmentador atual)", ""]
    if linecrops:
        linhas.append(tabela(
            ["#", "motor", "n", "CER estrito (IC 95%)", "WER", "EM", "linhas motor/ref", "latência mediana"],
            [[i + 1, e["engine"], e["n"], ci(e["cer_ci"]), fmt(e["wer"]), fmt(e["em"], 4),
              _linhas_txt(e["line_counts"]),
              "n/d" if e["latency_median_ms"] is None else f"{e['latency_median_ms']:.0f} ms"]
             for i, e in enumerate(linecrops)]))
    else:
        linhas.append("Nenhum motor de recortes foi executado com sucesso.")

    if detregions:
        linhas += ["", "### Ranking por detecção explícita + reconhecimento (multimotor)", ""]
        linhas.append(tabela(
            ["#", "motor", "n", "CER estrito (IC 95%)", "WER", "EM", "linhas motor/ref"],
            [[i + 1, e["engine"], e["n"], ci(e["cer_ci"]), fmt(e["wer"]), fmt(e["em"], 4),
              _linhas_txt(e["line_counts"])]
             for i, e in enumerate(detregions)]))

    # por idioma
    linhas += ["", "## 2. Resultados por idioma (página integral, original)", "",
               "Idioma atribuído pelo texto da referência com o identificador existente na aplicação. "
               "`unknown` não foi preenchido por conveniência: são 13 amostras sem língua confiável.", ""]
    idiomas = ["pt", "en", "es", "fr", "unknown"]
    cab = ["motor", "n"] + [f"{i} CER (n)" for i in idiomas]
    corpo = []
    for e in page:
        info = motores[e["engine"]]
        original = info["variants"].get("original", {})
        por_idioma = original.get("by_language", {})
        corpo.append([e["engine"], original.get("n")] + [
            f"{fmt(por_idioma.get(i, {}).get('strict', {}).get('cer_micro'))} "
            f"({por_idioma.get(i, {}).get('n', 0)})" for i in idiomas])
    linhas.append(tabela(cab, corpo) if corpo else "Sem dados.")

    # estratégias
    linhas += ["", "## 3. Página integral × recortes de linha", "",
               "A comparação separa erro de segmentação de erro de reconhecimento: o mesmo motor "
               "recebe a página inteira ou os recortes do segmentador `handwriting-strokes/1`.", ""]
    por_motor: dict[str, dict[str, dict]] = defaultdict(dict)
    for e in page + linecrops:
        por_motor[e["engine"].replace("+linecrops", "")][e["strategy"]] = e
    linhas.append(tabela(
        ["motor", "página CER", "recortes CER", "Δ (recortes − página)", "página linhas", "recortes linhas"],
        [[motor, fmt(d.get("page", {}).get("cer")), fmt(d.get("linecrops", {}).get("cer")),
          fmt((d.get("linecrops", {}).get("cer") - d.get("page", {}).get("cer"))
              if d.get("linecrops", {}).get("cer") is not None and d.get("page", {}).get("cer") is not None
              else None),
          _linhas_txt(d.get("page", {}).get("line_counts")),
          _linhas_txt(d.get("linecrops", {}).get("line_counts"))]
         for motor, d in sorted(por_motor.items())]))

    # pré-processamento
    linhas += ["", "## 4. Impacto do pré-processamento", "",
               "Cada variante é aplicada à imagem original; a referência é a variante `original`. "
               "Δ CER positivo significa piora. Só variantes com amostras executadas aparecem.", ""]
    def cer_mesmas_imagens(engine: str, variant: str, ids: set[int]) -> tuple[float | None, int]:
        selecionados = [r for r in rows if r.get("engine") == engine and r.get("variant") == variant
                        and int(r.get("sample_id")) in ids]
        if not selecionados:
            return None, 0
        itens = [_item(r) for r in selecionados]
        return aggregate(itens).cer_micro, len(selecionados)

    corpo = []
    for engine, info in sorted(motores.items()):
        variantes = info.get("variants", {})
        if "original" not in variantes or not variantes["original"].get("n"):
            continue
        for variant, summary in variantes.items():
            if not summary.get("n"):
                continue
            # `_rows` não vai para o JSON; reconstruir pelos itens globais daquele motor/variante.
            ids = {int(r["sample_id"]) for r in rows
                   if r.get("engine") == engine and r.get("variant") == variant}
            base, n_base = cer_mesmas_imagens(engine, "original", ids)
            cer = summary["strict"].get("cer_micro")
            delta = (cer - base) if cer is not None and base is not None else None
            corpo.append([engine, variant, summary.get("n"), fmt(cer), fmt(delta),
                          f"{fmt(base)} (n={n_base})"])
    if corpo:
        linhas.append(tabela(["motor", "variante", "n", "CER estrito", "Δ vs original",
                              "CER original nas mesmas imagens"], corpo))
    else:
        linhas.append("Sem experimentos de pré-processamento registrados.")

    # qualidade de segmentação
    linhas += ["", "## 5. Segmentação — linhas encontradas × linhas de referência", ""]
    corpo = []
    for e in page:
        lc = e.get("line_counts", {})
        corpo.append([e["engine"], lc.get("engine_total"), lc.get("reference_total"), lc.get("pairs"),
                      lc.get("exact_count"), fmt(lc.get("exact_rate")), fmt(lc.get("mae"), 2)])
    if corpo:
        linhas.append(tabela(["motor", "linhas motor", "linhas ref", "pares", "contagem exata",
                              "taxa exata", "MAE"], corpo))

    # custo
    linhas += ["", "## 6. Latência e memória", ""]
    corpo = []
    for e in page + linecrops:
        info = motores[e["engine"]]
        var = info["variants"].get("original", {})
        lat = var.get("latency_ms", {})
        mem = var.get("memory", {}) if isinstance(var.get("memory"), dict) else {}
        corpo.append([e["engine"], e.get("strategy"), var.get("n"),
                      "n/d" if lat.get("median_ms") is None else f"{lat['median_ms']:.0f} ms",
                      "n/d" if lat.get("p95_ms") is None else f"{lat['p95_ms']:.0f} ms",
                      fmt(mem.get("rss_delta_mb_median"), 1), fmt(mem.get("rss_delta_mb_max"), 1)])
    if corpo:
        linhas.append(tabela(["motor", "estratégia", "n", "latência mediana", "p95",
                              "RSS Δ mediana (MB)", "RSS Δ máx (MB)"], corpo))
    linhas += ["", "A memória é medida no processo; o carregamento do modelo é separado da inferência "
                   "(`load_ms` no JSON). Variação entre execuções é esperada em CPU compartilhada.", ""]

    # indisponíveis
    indisponiveis = [(e, i) for e, i in motores.items() if i.get("status") != "ok"]
    linhas += ["", "## 7. Motores indisponíveis", ""]
    if indisponiveis:
        linhas.append(tabela(["motor", "status", "motivo"],
                             [[e, i.get("status"), curto(i.get("version") or "", 120)] for e, i in indisponiveis]))
    else:
        linhas.append("Nenhum motor foi marcado como indisponível nesta agregação.")

    linhas += ["", "## 7.1 Candidatos HTR adicionais não executados nesta fase", "",
               "Estes modelos foram considerados na avaliação inicial, mas **não** fazem parte do "
               "escopo executado da Fase 7 e não têm resultado neste benchmark. Não são classificados.", "",
               tabela(["candidato", "situação", "motivo"], [
                   ["TrOCR", "não executado", "PyTorch ausente nos dois runtimes; exigiria instalação e pesos"],
                   ["PARSeq", "não executado", "PyTorch ausente; candidato experimental de sequência"],
                   ["Kraken", "não executado", "não instalado; HTR especializado e treinável"],
               ]), "",
               "A ausência deles impede concluir que o melhor motor medido aqui seja o melhor HTR "
               "possível; conclui apenas que é o melhor entre os executados.", ""]

    linhas += ["", "## 8. Limitações desta comparação", "",
               "- 30 imagens: evidência **exploratória**, não superioridade estatística definitiva.",
               "- O corpus é manuscrito; **não há amostra impressa**. Nenhum número aqui mede OCR impresso.",
               "- `handwriting_style` e `document_category` são `unknown`; não foram inventados.",
               "- A ordem de leitura é reconstruída por `order_page`; erros de layout em colunas múltiplas "
               "não são resolvidos por essa versão.",
               "- Motores executados em runtimes diferentes (ONNX vs PaddlePaddle) não devem ser comparados "
               "como se o runtime fosse o mesmo; a coluna `runtime` registra a diferença.",
               ""]
    return "\n".join(linhas)


def relatorio_matriz(motores: dict[str, Any]) -> str:
    linhas = ["# Fase 7-F — Matriz idioma × manuscrito, com números medidos", "",
              "**Pergunta:** reconhecer 106 idiomas é o mesmo que reconhecer manuscrito nesses 106 idiomas?",
              "**Resposta:** não. As colunas de idioma documentado e de evidência manuscrita são "
              "independentes; a coluna medida foi obtida neste corpus.", "",
              "Nenhum resultado de manuscrito em português foi extrapolado de benchmarks em inglês ou chinês.",
              "", "## Matriz", ""]
    idiomas = ["pt", "en", "es", "fr", "unknown"]
    corpo = []
    for engine, info in sorted(motores.items()):
        var = info.get("variants", {}).get("original")
        if not var:
            continue
        por = var.get("by_language", {})
        card = info.get("card") or {}
        corpo.append([
            engine,
            curto(card.get("documented_languages", "n/d"), 80),
            curto(card.get("documented_handwriting", "n/d"), 110),
            " · ".join(f"{i}: {fmt(por.get(i, {}).get('strict', {}).get('cer_micro'))}"
                       f" (n={por.get(i, {}).get('n', 0)})" for i in idiomas),
        ])
    linhas.append(tabela(["modelo", "idiomas documentados", "evidência manuscrita documentada",
                          "CER estrito medido por idioma (página, original)"], corpo))
    linhas += ["", "## Leitura", "",
               "- **Não existe interseção documentada entre português e manuscrito** na família PP-OCRv5:",
               "  o modelo com benchmark manuscrito publicado (`PP-OCRv5_server_rec`) documenta chinês e inglês;",
               "  o modelo que documenta português (`latin_PP-OCRv5_mobile_rec`) não documenta manuscrito.",
               "- A coluna medida mostra o que aconteceu neste corpus; ela não transforma ausência de",
               "  documentação em capacidade comprovada nem o contrário.",
               "- O PP-OCRv6 medium declara 50 idiomas e melhor benchmark **geral**; o cartão não apresenta",
               "  benchmark de manuscrito. Versão mais nova não é evidência de HTR.",
               "",
               "## Consequência para a arquitetura", "",
               "As duas avaliações devem continuar separadas:", "",
               "1. **OCR impresso multilíngue** — testar com texto impresso nos quatro idiomas; o corpus",
               "   atual não contém essa condição.",
               "2. **HTR manuscrito** — testar transferência para o alfabeto latino com acentuação;",
               "   é o que este corpus mede, com 30 imagens e poder exploratório.",
               "",
               "PaddleOCR é uma plataforma de OCR, não um modelo multimodal de documento. A camada de",
               "extração textual precisa preservar o original; interpretação posterior não pode reescrevê-lo",
               "silenciosamente.", ""]
    return "\n".join(linhas)


def relatorio_erros(motores: dict[str, Any], rows: list[dict]) -> str:
    linhas = ["# Fase 7 — Análise de erros", "",
              "Contagens obtidas pelo alinhamento de Levenshtein do `lab/metrics.py` sobre o texto "
              "estrito. Nada é estimado: caracteres perdidos/inventados e confusões vêm das operações "
              "de alinhamento reais.", ""]
    for engine, info in sorted(motores.items()):
        var = info.get("variants", {}).get("original")
        if not var:
            continue
        perfil = var.get("errors", {})
        estrito = var.get("strict", {})
        linhas += [f"## {engine}", "",
                   f"- runtime: `{info.get('runtime')}` · estratégia: `{info.get('strategy')}` · "
                   f"n: {var.get('n')}",
                   f"- CER estrito: **{fmt(estrito.get('cer_micro'))}** · WER: {fmt(estrito.get('wer_micro'))} "
                   f"· EM: {fmt(estrito.get('exact_match_rate'), 4)}",
                   f"- edições: S={perfil.get('substitutions')} D={perfil.get('deletions')} "
                   f"I={perfil.get('insertions')}",
                   f"- acento perdido: {perfil.get('accent_lost')} · acento inventado: "
                   f"{perfil.get('accent_added')} · caixa: {perfil.get('case_errors')}",
                   f"- pontuação: {perfil.get('punctuation_errors')} · dígitos: {perfil.get('digit_errors')} "
                   f"· espaço (fusão/separação): {perfil.get('space_errors')}",
                   f"- confusões principais: "
                   f"{', '.join(visivel(x) for x in perfil.get('top_confusions', [])[:8]) or 'nenhuma'}",
                   f"- caracteres perdidos: "
                   f"{', '.join(visivel(x) for x in perfil.get('top_lost', [])[:8]) or 'nenhum'}",
                   f"- caracteres inventados: "
                   f"{', '.join(visivel(x) for x in perfil.get('top_invented', [])[:8]) or 'nenhum'}",
                   ""]
        # piores amostras
        piores = []
        for row in rows:
            if row.get("engine") != engine or row.get("variant") != "original":
                continue
            item = _item(row)
            if item.cer is not None:
                piores.append((item.cer, row.get("sample_id"), row.get("language"),
                               curto(row.get("reference") or ""), curto(row.get("hypothesis") or "")))
        piores.sort(reverse=True)
        if piores:
            linhas += ["### Piores amostras (CER estrito)", "",
                       tabela(["id", "idioma", "CER", "referência", "hipótese"],
                              [[p[1], p[2], fmt(p[0]), p[3], p[4]] for p in piores[:5]]), ""]
        # perda de linhas
        lc = var.get("line_counts", {})
        linhas += ["### Linhas", "",
                   f"Motor encontrou {lc.get('engine_total')} linhas contra {lc.get('reference_total')} "
                   f"na referência; contagem exata em {lc.get('exact_count')}/{lc.get('pairs')} imagens "
                   f"(MAE {fmt(lc.get('mae'), 2)}).", ""]
    linhas += ["## O que estes erros não dizem", "",
               "- Não separam erro de segmentação de erro de reconhecimento por si sós; isso exige a "
               "comparação página × recortes (ver `phase7_model_comparison.md`).",
               "- Não classificam estilo de escrita: `handwriting_style` é `unknown` em todas as amostras.",
               "- Não medem OCR impresso: o corpus é manuscrito.",
               ""]
    return "\n".join(linhas)


def relatorio_arquitetura(motores: dict[str, Any], ranking: dict[str, Any]) -> str:
    page = ranking["page_original_strict_cer"]
    linecrops = ranking["linecrops_original_strict_cer"]
    detregions = ranking["detregions_original_strict_cer"]
    melhor = page[0] if page else None
    melhor_recortes = linecrops[0] if linecrops else None
    melhor_det = detregions[0] if detregions else None

    linhas = ["# Fase 7 — Recomendação arquitetural do TATU'AI", "",
              "Três decisões independentes. Nenhuma delas declara vencedor único para problemas "
              "diferentes, e nenhuma recomenda trocar o OCR de produção nesta fase.", ""]

    linhas += ["## 1. Melhor candidato para OCR multilíngue impresso", ""]
    linhas += ["**Não foi medido neste corpus.** As 30 imagens são manuscritas; qualquer número de "
               "CER aqui não é evidência de OCR impresso. O que a documentação permite afirmar:", "",
               "- `latin_PP-OCRv5_mobile_rec` é o único candidato da família que documenta português, "
               "espanhol e francês (47 idiomas latinos, 84,7% de acurácia declarada).",
               "- `PP-OCRv6_medium` declara 50 idiomas e benchmark geral superior ao v5 server; não há "
               "benchmark impresso multilíngue por idioma no cartão consultado.",
               "- O motor atual (PP-OCRv6 small ONNX) tem 17 idiomas declarados no adaptador, incluindo "
               "português.", "",
               "**Recomendação:** manter `latin_PP-OCRv5_mobile_rec` como primeiro candidato a teste "
               "**impresso** multilíngue, com o motor atual como baseline, e não promovê-lo antes de um "
               "corpus impresso nos quatro idiomas. `PP-OCRv6_medium` entra como concorrente, não como "
               "sucessor automático.", ""]

    linhas += ["## 2. Melhor candidato para HTR manuscrito", ""]
    if melhor:
        linhas += [f"O menor CER estrito de página no corpus foi **{melhor['engine']}** "
                   f"(CER {fmt(melhor['cer'])}, IC 95% {ci(melhor['cer_ci'])}, n={melhor['n']}, "
                   f"runtime `{melhor['runtime']}`).", ""]
        if melhor["cer"] is not None and melhor["cer"] >= 0.5:
            linhas += ["O valor absoluto é alto: nenhum motor está pronto para produção em manuscrito "
                       "heterogêneo. A classificação é uma **triagem**, não uma promoção.", ""]
        linhas += ["Ressalvas obrigatórias:", "",
                   "- 30 imagens e IC largo: diferenças pequenas entre motores não são conclusivas.",
                   "- O corpus mistura alfabeto, caligrafia histórica e frases; o resultado agregado "
                   "esconde essa heterogeneidade.",
                   "- O benchmark manuscrito oficial do `PP-OCRv5_server_rec` é de chinês e inglês "
                   "(0,5807/0,5806); não há benchmark oficial em português.",
                   "- `latin_PP-OCRv5_mobile_rec` não documenta manuscrito; se ele ganhar, isso é "
                   "evidência empírica nova, não confirmação da documentação.", ""]
    else:
        linhas += ["Nenhum motor de página foi executado; não há base para escolher um candidato HTR.", ""]
    if melhor_recortes:
        linhas += [f"Nos recortes de linha, o menor CER foi **{melhor_recortes['engine']}** "
                   f"(CER {fmt(melhor_recortes['cer'])}). A diferença entre página e recortes indica "
                   "quanto do erro é atribuível à segmentação; ver a tabela da comparação.", ""]

    linhas += ["## 3. Arquitetura multimotor recomendada", "",
               "A evidência sustenta uma arquitetura **roteada por tipo de conteúdo**, não um único "
               "motor:", "",
               "```mermaid",
               "flowchart TD",
               "  A[Imagem / fotografia / documento] --> B[Detecção e classificação de regiões]",
               "  B --> C{Tipo de conteúdo}",
               "  C -->|Impresso| D[OCR multilíngue: latin_PP-OCRv5_mobile_rec / PP-OCRv6]",
               "  C -->|Manuscrito| E[HTR: candidato medido + fallback]",
               "  C -->|Estrutura| F[Tabelas, fórmulas e ordem de leitura]",
               "  D --> G[Transcrição fiel + confiança]",
               "  E --> G",
               "  F --> G",
               "  G --> H[Validação e incerteza explícita]",
               "  H --> I[Saída acessível]",
               "```", "",
               f"Combinação det+rec medida: {melhor_det['engine'] if melhor_det else 'não executada'}"
               f"{' (CER ' + fmt(melhor_det['cer']) + ')' if melhor_det else ''}.", "",
               "Regras de arquitetura:", "",
               "1. **Separar extração de interpretação.** O texto reconhecido é imutável; correção "
               "determinística, sugestão contextual e reconstrução semântica são camadas distintas e "
               "rotuladas.",
               "2. **Nenhum modelo generativo completa palavra ilegível sem marcar incerteza.** "
               "Confiança por linha e por caractere deve acompanhar a saída.",
               "3. **Não usar suporte de idioma como prova de manuscrito.** O roteador escolhe pelo "
               "conteúdo visual e pela evidência medida, não pelo número de idiomas do cartão.",
               "4. **Fallback obrigatório.** Se o motor especializado falhar ou tiver confiança baixa, "
               "a região é marcada como incerta, não reescrita.",
               "5. **Preservar o original.** Nenhuma etapa pode alterar o ground truth ou o texto bruto "
               "do motor; a avaliação usa o bruto.", "",
               "## Próxima intervenção técnica", "",
               "1. Coletar um corpus **impresso** nos quatro idiomas para responder à pergunta 1.",
               "2. Adicionar ground truth por linha/região para separar segmentação de reconhecimento "
               "sem depender de reconstrução da página.",
               "3. Avaliar TrOCR e Kraken como candidatos HTR independentes, com o mesmo protocolo.",
               "4. Repetir com GPU e medir latência/memória; o runtime atual é CPU e o Server é caro.",
               "5. Só então decidir promoção; a aplicação permanece com o motor atual até decisão "
               "explícita do coordenador.", ""]
    return "\n".join(linhas)


def relatorio_por_imagem(rows: list[dict], *, full_ids: set[int]) -> tuple[str, list[dict]]:
    originais = [r for r in rows if r.get("variant") == "original"
                 and r.get("engine_status") == "ok" and r.get("engine_strategy") == "page"]
    engines = sorted({r["engine"] for r in originais})
    ids = sorted({int(r["sample_id"]) for r in originais})
    csv_rows = []
    for sample_id in ids:
        base = next((r for r in originais if int(r["sample_id"]) == sample_id), None)
        if not base:
            continue
        linha = {"sample_id": sample_id, "image": base.get("image"), "language": base.get("language"),
                 "reference": base.get("reference"), "ref_lines": base.get("ref_lines")}
        for engine in engines:
            row = next((r for r in originais if r["engine"] == engine and int(r["sample_id"]) == sample_id), None)
            if not row:
                continue
            item = _item(row)
            linha[f"{engine}__hypothesis"] = row.get("hypothesis") or ""
            linha[f"{engine}__cer"] = item.cer
            linha[f"{engine}__em"] = item.exact_match
            linha[f"{engine}__lines"] = row.get("engine_lines")
        csv_rows.append(linha)

    linhas = ["# Fase 7 — Resultado por imagem", "",
              "Página integral, variante original. Hipóteses truncadas para leitura; o CSV traz o texto "
              "completo. CER estrito por motor.", "",
              f"Imagens no recorte: {len(ids)}"
              + (" (corpus completo)" if set(ids) == full_ids else " (subconjunto estratificado)"), ""]
    cab = ["id", "imagem", "idioma"] + [f"{e} CER" for e in engines]
    corpo = []
    for sample_id in ids:
        base = next((r for r in originais if int(r["sample_id"]) == sample_id), None)
        if not base:
            continue
        valores = [sample_id, curto(base.get("image"), 40), base.get("language")]
        for engine in engines:
            row = next((r for r in originais if r["engine"] == engine and int(r["sample_id"]) == sample_id), None)
            valores.append(fmt(_item(row).cer) if row else "—")
        corpo.append(valores)
    if corpo:
        linhas.append(tabela(cab, corpo))
    linhas += ["", "## Texto reconhecido × referência", ""]
    for sample_id in ids[:30]:
        base = next((r for r in originais if int(r["sample_id"]) == sample_id), None)
        if not base:
            continue
        linhas += [f"### {sample_id} · `{base.get('image')}` · {base.get('language')}", "",
                   f"**Referência:** {curto(base.get('reference') or '', 240)}", ""]
        for engine in engines:
            row = next((r for r in originais if r["engine"] == engine and int(r["sample_id"]) == sample_id), None)
            if row:
                linhas.append(f"- **{engine}** (CER {fmt(_item(row).cer)}): "
                              f"{curto(row.get('hypothesis') or '', 240) or '(vazio)'}")
        linhas.append("")
    return "\n".join(linhas), csv_rows


def planilha_revisao(rows: list[dict]) -> list[dict]:
    base = {}
    for row in rows:
        sid = int(row["sample_id"])
        base.setdefault(sid, row)
    saida = []
    for sid in sorted(base):
        row = base[sid]
        saida.append({
            "sample_id": sid, "image": row.get("image"), "language": row.get("language"),
            "handwriting_style": "unknown",
            "handwriting_style_revisao": "PENDENTE — revisão humana (não inferir automaticamente)",
            "document_category": "unknown",
            "document_category_revisao": "PENDENTE — revisão humana (não inferir automaticamente)",
            "notes": "",
        })
    return saida


# --------------------------------------------------------------------------- main

def main() -> int:
    parser = argparse.ArgumentParser(description="Agrega a Fase 7 e gera os relatórios")
    parser.add_argument("--runs", nargs="+", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=Path("reports/htr"))
    parser.add_argument("--bootstrap", type=int, default=1000)
    parser.add_argument("--bootstrap-seed", type=int, default=7)
    args = parser.parse_args()

    runs, rows, avisos = carregar_runs(args.runs)
    if not runs:
        print("nenhuma execução encontrada", file=sys.stderr)
        return 1
    if not rows:
        print("execuções encontradas, mas sem itens", file=sys.stderr)
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    motores = agregar(rows, bootstrap=args.bootstrap, seed=args.bootstrap_seed)
    full_ids = set()
    subset_ids = set()
    for run in runs:
        ids = set(run["data"].get("corpus", {}).get("sample_ids") or [])
        if len(ids) >= 30:
            full_ids |= ids
        elif ids:
            subset_ids |= ids
    ranking = rankings(motores, full_ids=full_ids, subset_ids=subset_ids)

    benchmark = {
        "run_version": MERGE_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "runs": [{"path": r["path"], "run_id": r["data"].get("run_id"),
                  "generated_at": r["data"].get("generated_at"),
                  "corpus": r["data"].get("corpus"), "args": r["data"].get("args"),
                  "environment": r["data"].get("environment")} for r in runs],
        "engines": motores,
        "ranking": ranking,
        "items": rows,
        "warnings": avisos,
    }
    (args.out / "phase7_benchmark.json").write_text(
        json.dumps(benchmark, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    # CSV por item
    campos = ["engine", "engine_name", "engine_runtime", "engine_strategy", "engine_version", "variant",
              "sample_id", "language", "image", "status", "error", "latency_ms", "load_ms", "confidence",
              "engine_lines", "ref_lines", "ref_chars", "hyp_chars", "cer", "wer", "exact_match",
              "precision", "recall", "f1", "cer_normalized", "wer_normalized", "exact_match_normalized",
              "substitutions", "deletions", "insertions", "matches", "reference", "hypothesis"]
    with (args.out / "phase7_benchmark.csv").open("w", encoding="utf-8", newline="") as handle:
        escritor = csv.DictWriter(handle, fieldnames=campos, extrasaction="ignore")
        escritor.writeheader()
        for row in rows:
            escritor.writerow({c: row.get(c) for c in campos})

    (args.out / "phase7_model_comparison.md").write_text(
        relatorio_comparativo(motores, ranking, runs, rows), encoding="utf-8")
    (args.out / "phase7_language_matrix.md").write_text(relatorio_matriz(motores), encoding="utf-8")
    (args.out / "phase7_error_analysis.md").write_text(relatorio_erros(motores, rows), encoding="utf-8")
    (args.out / "phase7_architecture_recommendation.md").write_text(
        relatorio_arquitetura(motores, ranking), encoding="utf-8")

    texto_imagem, csv_imagem = relatorio_por_imagem(rows, full_ids=full_ids)
    (args.out / "phase7_per_image.md").write_text(texto_imagem, encoding="utf-8")
    if csv_imagem:
        campos_imagem = list(csv_imagem[0].keys())
        with (args.out / "phase7_per_image.csv").open("w", encoding="utf-8", newline="") as handle:
            escritor = csv.DictWriter(handle, fieldnames=campos_imagem, extrasaction="ignore")
            escritor.writeheader()
            escritor.writerows(csv_imagem)

    revisao = planilha_revisao(rows)
    with (args.out / "phase7_manual_review.csv").open("w", encoding="utf-8", newline="") as handle:
        escritor = csv.DictWriter(handle, fieldnames=list(revisao[0].keys()))
        escritor.writeheader()
        escritor.writerows(revisao)

    print(f"benchmark: {args.out / 'phase7_benchmark.json'} ({len(rows)} itens)")
    print(f"relatórios: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
