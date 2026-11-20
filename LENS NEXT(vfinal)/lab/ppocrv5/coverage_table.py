"""Gera a matriz de cobertura (Markdown) e aplica os critérios PRÉ-REGISTRADOS em docs/ai/language-coverage.md §1.

Uso:  python lab/ppocrv5/coverage_table.py reports/ppocrv5/<run>/results.json > matriz.md

Lê só o results.json de uma rodada do eval_cli (modos auto, manual e v6) e não executa modelos.
Critérios (por reconhecedor, modo auto, partição avaliada):
  validated      escrita correta em 100% das páginas  e  CER ≤ 2% (limpa)  e  CER ≤ 5% (foto)
  limited        escrita correta em ≥ 75% das páginas e  CER ≤ 15% (limpa)
  not_validated  demais casos
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__file__), "..", "..", "src"))
from lens_next.recognition.ppocrv5.manifest import RECOGNIZERS, UNSUPPORTED_SCRIPTS  # noqa: E402

LANG_NAMES = {
    "pt": "Português", "es": "Espanhol", "fr": "Francês", "de": "Alemão", "it": "Italiano", "pl": "Polonês",
    "tr": "Turco", "vi": "Vietnamita", "cs": "Tcheco", "en": "Inglês", "ru": "Russo", "uk": "Ucraniano",
    "bg": "Búlgaro", "sr": "Sérvio (cirílico)", "kk": "Cazaque", "mn": "Mongol (cirílico)", "el": "Grego",
    "ar": "Árabe", "fa": "Persa", "ur": "Urdu", "hi": "Hindi", "mr": "Marati", "ne": "Nepalês", "ta": "Tâmil",
    "te": "Télugo", "th": "Tailandês", "ko": "Coreano", "zh-Hans": "Chinês simplificado",
    "zh-Hant": "Chinês tradicional", "ja": "Japonês", "he": "Hebraico", "bn": "Bengali", "hy": "Armênio",
    "ka": "Georgiano", "am": "Amárico (ge'ez)", "km": "Khmer", "lo": "Laosiano",
}
SCRIPT_NAMES = {"Latin": "Latina", "Cyrillic": "Cirílica", "Greek": "Grega", "Arabic": "Árabe",
                "Devanagari": "Devanágari", "Tamil": "Tâmil", "Telugu": "Télugo", "Thai": "Tailandesa",
                "Hangul": "Hangul", "Han": "Han", "Han+Kana": "Han + kana", "Mixed": "Mista", **UNSUPPORTED_SCRIPTS}


def cer(rows) -> float | None:
    chars = sum(r["ref_chars"] for r in rows)
    return sum(r["edits"] for r in rows) / chars if chars else None


def pct(value) -> str:
    return "—" if value is None else f"{100 * value:.1f}%"


def status(script_rate, cer_clean, cer_photo) -> str:
    if script_rate is None or cer_clean is None:
        return "not_validated"
    if script_rate == 1.0 and cer_clean <= 0.02 and (cer_photo is not None and cer_photo <= 0.05):
        return "validated"
    if script_rate >= 0.75 and cer_clean <= 0.15:
        return "limited"
    return "not_validated"


def lang_status(expected, checks, clean_rows, photo_rows) -> str:
    if not expected:
        return "sem suporte"
    rate = sum(checks) / len(checks) if checks else None
    return status(rate, cer(clean_rows), cer(photo_rows))


def main() -> int:
    data = json.loads(open(sys.argv[1], encoding="utf-8").read())
    recs = data["records"]
    split = data.get("meta", {}).get("split", "?")
    by = defaultdict(list)
    for r in recs:
        by[(r["mode"], r["lang"], r["variant"])].append(r)

    print("| Idioma | Escrita | Modelo | Testado | CER auto limpa / foto | CER manual limpa / foto | Escrita certa (auto) | "
          "CER PP-OCRv6 (anterior) limpa / foto | Estado do idioma |")
    print("|---|---|---|---|---|---|---|---|---|")
    lang_key = {r["lang"]: r["expected"] for r in recs if "+" not in r["lang"] and r["expected"]}
    langs = []
    for r in recs:
        if r["lang"] not in langs:
            langs.append(r["lang"])
    for lang in langs:
        sample = next(r for r in recs if r["lang"] == lang)
        expected = sample["expected"]
        auto = by[("auto", lang, "clean")] + by[("auto", lang, "photo")]
        checks = [r["script_ok"] for r in auto if r["script_ok"] is not None]
        if "+" in lang:
            keys = [lang_key.get(part) for part in lang.split("+")]
            model = " + ".join(dict.fromkeys(RECOGNIZERS[k].model_id for k in keys if k))
            name = " + ".join(LANG_NAMES.get(p, p) for p in lang.split("+")) + " (página mista)"
        else:
            model = RECOGNIZERS[expected].model_id if expected else "— (sem modelo oficial)"
            name = LANG_NAMES.get(lang, lang)
        print(f"| {name} | {SCRIPT_NAMES.get(sample['script'], sample['script'])} | `{model}` | Sim ({len(auto)} pág.) | "
              f"{pct(cer(by[('auto', lang, 'clean')]))} / {pct(cer(by[('auto', lang, 'photo')]))} | "
              f"{pct(cer(by[('manual', lang, 'clean')]))} / {pct(cer(by[('manual', lang, 'photo')]))} | "
              f"{(f'{sum(checks)}/{len(checks)}' if checks else '—')} | "
              f"{pct(cer(by[('v6', lang, 'clean')]))} / {pct(cer(by[('v6', lang, 'photo')]))} | "
              f"{lang_status(expected, checks, by[('auto', lang, 'clean')], by[('auto', lang, 'photo')])} |")

    print()
    print("| Reconhecedor | Páginas (auto) | Escrita certa | CER auto limpa | CER auto foto | CER manual limpa | "
          "Mediana de latência auto | Estado (critério §1) |")
    print("|---|---|---|---|---|---|---|---|")
    verdicts = {}
    details = {}
    for key in RECOGNIZERS:
        auto = [r for r in recs if r["mode"] == "auto" and r["expected"] == key and "+" not in r["lang"]]
        if not auto:
            verdicts[key] = "not_validated"
            details[key] = "Disponível só por escolha manual; não medido na triagem."
            print(f"| `{key}` | 0 | — | — | — | — | — | not_validated (não medido no modo auto) |")
            continue
        checks = [r["script_ok"] for r in auto if r["script_ok"] is not None]
        rate = sum(checks) / len(checks) if checks else None
        clean = cer([r for r in auto if r["variant"] == "clean"])
        photo = cer([r for r in auto if r["variant"] == "photo"])
        manual = cer([r for r in recs if r["mode"] == "manual" and r["expected"] == key and r["variant"] == "clean"
                      and "+" not in r["lang"]])
        lat = sorted(r["latency_ms"] for r in auto)
        verdicts[key] = status(rate, clean, photo)
        label = {"validated": "Validada em triagem sintética", "limited": "Validação limitada (triagem sintética)",
                 "not_validated": "Não validada (triagem sintética abaixo do critério)"}[verdicts[key]]
        details[key] = (f"{label}, partição {split}: escrita correta {sum(checks)}/{len(checks)} páginas, "
                        f"CER {pct(clean).replace('.', ',')} (limpa) e {pct(photo).replace('.', ',')} (foto). "
                        "Validação com documentos reais pendente.")
        print(f"| `{key}` | {len(auto)} | {sum(checks)}/{len(checks)} | {pct(clean)} | {pct(photo)} | {pct(manual)} | "
              f"{lat[len(lat) // 2]:.0f} ms | {verdicts[key]} |")
    print()
    print("```python")
    print("VALIDATION: dict[str, tuple[str, str]] = {")
    for key in RECOGNIZERS:
        print(f"    {key!r}: ({verdicts[key]!r},\n         {details[key]!r}),")
    print("}")
    print("```")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
