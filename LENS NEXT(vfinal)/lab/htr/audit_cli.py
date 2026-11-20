"""Executa a auditoria do corpus e grava manifesto + relatório.

Uso:  python lab/htr/audit_cli.py --corpus <raiz do HTR_CORPUS> [--out reports/htr]
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from corpus import audit, write_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Auditoria de integridade do corpus HTR")
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=Path("reports/htr"))
    args = parser.parse_args()

    resultado = audit(args.corpus)
    manifesto = write_manifest(resultado, args.out / "manifest.csv")

    linhas = resultado.rows
    por_idioma = Counter(r.language for r in linhas)
    por_formato = Counter(r.format for r in linhas)
    por_modo = Counter(r.color_mode for r in linhas)
    caracteres = sum(r.character_count for r in linhas)
    nao_brancos = sum(r.non_space_character_count for r in linhas)
    palavras = sum(r.word_count for r in linhas)
    larguras = [r.width for r in linhas if r.width]
    alturas = [r.height for r in linhas if r.height]

    relatorio = [
        "# Auditoria do corpus HTR",
        "",
        f"- Manifesto: `{resultado.manifest_version}`",
        f"- Raiz: `{resultado.corpus_root}`",
        f"- Imagens: **{resultado.images}** · Transcrições: **{resultado.references}** · "
        f"Pares válidos: **{resultado.pairs}**",
        f"- Critério da Fase 2 (30/30/30 sem bloqueio): **{'APROVADO' if resultado.approved else 'REPROVADO'}**",
        "",
        "## Conteúdo das referências",
        f"- Caracteres (com espaços e quebras): **{caracteres}**",
        f"- Caracteres não brancos: **{nao_brancos}**",
        f"- Tokens separados por espaço: **{palavras}**",
        f"- Linhas não vazias: **{sum(r.line_count for r in linhas)}**",
        "",
        "## Imagens",
        f"- Dimensões: de {min(larguras)}×{min(alturas)} a {max(larguras)}×{max(alturas)} pixels"
        if larguras else "- Dimensões: nenhuma imagem legível",
        f"- Formatos: {dict(por_formato)}",
        f"- Modos de cor: {dict(por_modo)}",
        "",
        "## Idioma (pelo texto da referência, não pela imagem)",
        f"- {dict(por_idioma)}",
        "",
        "## Pendências",
    ]
    if resultado.issues:
        relatorio += [f"- {item}" for item in resultado.issues]
    else:
        relatorio.append("- Nenhum bloqueio de integridade.")
    relatorio += [
        "- `handwriting_style` e `document_category` estão `unknown` em todas as amostras: não são "
        "determináveis automaticamente e exigem revisão humana antes de qualquer resultado por estilo.",
        "- O ZIP não traz licença. A autorização de uso comercial do material precisa ser confirmada "
        "antes de distribuição ou de qualquer treinamento.",
        "",
        "## Amostras",
        "",
        "| id | imagem | w×h | modo | caracteres | palavras | idioma | notas |",
        "|---:|---|---|---|---:|---:|---|---|",
    ]
    for r in linhas:
        relatorio.append(
            f"| {r.sample_id} | `{r.image_path}` | {r.width}×{r.height} | {r.color_mode} | "
            f"{r.character_count} | {r.word_count} | {r.language} | {r.annotation_notes or '—'} |")

    destino = args.out / "htr_corpus_audit.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("\n".join(relatorio) + "\n", encoding="utf-8")

    print(f"pares: {resultado.pairs} | aprovado: {resultado.approved}")
    print(f"manifesto: {manifesto}")
    print(f"relatório: {destino}")
    for item in resultado.issues:
        print("  -", item)
    return 0 if resultado.approved else 1


if __name__ == "__main__":
    raise SystemExit(main())
