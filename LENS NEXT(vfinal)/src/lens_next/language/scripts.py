"""Identificação de sistemas de escrita a partir do texto reconhecido (faixas Unicode).

Somente letras e marcas são contadas; dígitos e pontuação são comuns a todas as escritas.
Tokens que misturam escritas (ex.: latim + cirílico na mesma palavra) são contados e sinalizados,
mas NUNCA convertidos: a política do projeto proíbe mapear caracteres semelhantes entre alfabetos.

A identificação visual de escrita (antes do OCR) não está instalada; ver capacidade `script_visual`.
"""

from __future__ import annotations

import bisect
import unicodedata

from ..contracts import ScriptReport, ScriptShare

SCRIPT_METHOD = "unicode-ranges/1"

_RANGES: list[tuple[int, int, str]] = sorted([
    (0x0041, 0x005A, "Latin"), (0x0061, 0x007A, "Latin"), (0x00AA, 0x00AA, "Latin"), (0x00BA, 0x00BA, "Latin"),
    (0x00C0, 0x00D6, "Latin"), (0x00D8, 0x00F6, "Latin"), (0x00F8, 0x024F, "Latin"), (0x0250, 0x02AF, "Latin"),
    (0x1D00, 0x1D7F, "Latin"), (0x1E00, 0x1EFF, "Latin"), (0x2C60, 0x2C7F, "Latin"), (0xA720, 0xA7FF, "Latin"),
    (0xAB30, 0xAB6F, "Latin"), (0xFB00, 0xFB06, "Latin"), (0xFF21, 0xFF3A, "Latin"), (0xFF41, 0xFF5A, "Latin"),
    (0x0370, 0x03FF, "Greek"), (0x1F00, 0x1FFF, "Greek"),
    (0x0400, 0x052F, "Cyrillic"), (0x1C80, 0x1C8F, "Cyrillic"), (0x2DE0, 0x2DFF, "Cyrillic"), (0xA640, 0xA69F, "Cyrillic"),
    (0x0530, 0x058F, "Armenian"),
    (0x0590, 0x05FF, "Hebrew"), (0xFB1D, 0xFB4F, "Hebrew"),
    (0x0600, 0x06FF, "Arabic"), (0x0750, 0x077F, "Arabic"), (0x08A0, 0x08FF, "Arabic"), (0xFB50, 0xFDFF, "Arabic"),
    (0xFE70, 0xFEFF, "Arabic"),
    (0x0900, 0x097F, "Devanagari"), (0x0980, 0x09FF, "Bengali"), (0x0A00, 0x0A7F, "Gurmukhi"),
    (0x0A80, 0x0AFF, "Gujarati"), (0x0B80, 0x0BFF, "Tamil"), (0x0C00, 0x0C7F, "Telugu"), (0x0C80, 0x0CFF, "Kannada"),
    (0x0D00, 0x0D7F, "Malayalam"), (0x0E00, 0x0E7F, "Thai"), (0x10A0, 0x10FF, "Georgian"), (0x1200, 0x139F, "Ethiopic"),
    (0x1100, 0x11FF, "Hangul"), (0x3130, 0x318F, "Hangul"), (0xAC00, 0xD7AF, "Hangul"),
    (0x3040, 0x309F, "Hiragana"), (0x30A0, 0x30FF, "Katakana"), (0x31F0, 0x31FF, "Katakana"),
    (0x3400, 0x4DBF, "Han"), (0x4E00, 0x9FFF, "Han"), (0xF900, 0xFAFF, "Han"), (0x20000, 0x2FA1F, "Han"),
])
_STARTS = [start for start, _, _ in _RANGES]

SCRIPT_NAMES_PT = {
    "Latin": "Latina", "Greek": "Grega", "Cyrillic": "Cirílica", "Armenian": "Armênia", "Hebrew": "Hebraica",
    "Arabic": "Árabe", "Devanagari": "Devanágari", "Bengali": "Bengali", "Gurmukhi": "Gurmukhi",
    "Gujarati": "Guzerate", "Tamil": "Tâmil", "Telugu": "Télugo", "Kannada": "Canarês", "Malayalam": "Malaiala",
    "Thai": "Tailandesa", "Georgian": "Georgiana", "Ethiopic": "Etiópica", "Hangul": "Hangul",
    "Hiragana": "Hiragana", "Katakana": "Katakana", "Han": "Han (ideogramas)", "Unknown": "Não classificada",
}


def script_of(char: str) -> str | None:
    """Escrita do caractere, ou None para caracteres comuns (dígitos, pontuação, espaços, símbolos)."""

    category = unicodedata.category(char)
    if category[0] not in ("L", "M"):
        return None
    code = ord(char)
    position = bisect.bisect_right(_STARTS, code) - 1
    if position >= 0:
        start, end, script = _RANGES[position]
        if start <= code <= end:
            return script
    if category[0] == "M":
        return None  # marca combinante genérica herda a escrita do caractere base
    return "Unknown"


def identify_scripts(text: str) -> ScriptReport:
    counts: dict[str, int] = {}
    mixed_tokens = 0
    for token in text.split():
        token_scripts: set[str] = set()
        for char in token:
            script = script_of(char)
            if script is None:
                continue
            counts[script] = counts.get(script, 0) + 1
            token_scripts.add(script)
        if len(token_scripts) > 1:
            mixed_tokens += 1
    total = sum(counts.values())
    shares = [
        ScriptShare(script=name, share=round(count / total, 4), characters=count)
        for name, count in sorted(counts.items(), key=lambda item: -item[1])
    ] if total else []
    if not total:
        detail = "Nenhuma letra reconhecida; escrita não determinada."
    else:
        dominant = SCRIPT_NAMES_PT.get(shares[0].script, shares[0].script)
        detail = f"Escrita predominante: {dominant} ({shares[0].share:.0%} das letras)."
        if mixed_tokens:
            detail += f" {mixed_tokens} palavra(s) misturam escritas e foram mantidas sem conversão."
    return ScriptReport(
        method=SCRIPT_METHOD,
        scripts=shares,
        mixed_script_tokens=mixed_tokens,
        visual_identification="unavailable",
        detail=detail,
    )
