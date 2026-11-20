"""Análise local (determinística, sem rede) da transcrição produzida pelo OCR.

Encontra palavras suspeitas por regras de alta precisão (caracteres confundidos, acentuação impossível,
símbolos espúrios, mistura de alfabetos) e marca o conteúdo protegido (números, medidas, fórmulas, códigos,
URLs, e-mails, siglas e nomes próprios). Usa a confiança do OCR quando o chamador a fornece.

As regras só DECIDEM SE vale consultar o LLM e servem de EVIDÊNCIA para o validador. Elas nunca corrigem nada.
Sem dicionário embarcado: palavras plausíveis mas erradas (ex.: "manuscrilo") não são detectadas aqui — ficam
para o modo contextual ou para trechos de baixa confiança do OCR (limitação declarada).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from .schemas import AnalysisReport, ProtectedSpan, Segment, SuspiciousToken

ANALYZER_VERSION = "ocr-suspicion/1"

RULE_LABELS: dict[str, str] = {
    "digit_in_word": "dígito no meio de uma palavra (0/o, 1/l, 5/s…)",
    "digit_at_word_end": "dígito colado ao fim de uma palavra (ex.: l lido como 1)",
    "mixed_script": "letras de alfabetos diferentes na mesma palavra",
    "stray_symbol": "símbolo espúrio dentro da palavra",
    "case_noise": "maiúscula isolada no meio da palavra",
    "invalid_cedilla": "cedilha em posição impossível",
    "missing_tilde": "terminação sem til (-ção/-ões)",
    "confusable_suffix": "terminação típica de confusão de OCR (menlo, êncla, rn…)",
    "rare_double_letter": "letra dobrada atípica (ll, letra triplicada)",
    "multiple_accents": "mais de um acento agudo/circunflexo",
    "no_vowel": "palavra longa sem vogal",
    "long_token": "palavra longa demais (possível junção de palavras)",
    "low_confidence": "confiança do OCR abaixo do limiar",
}

_LEAD = set("\"'“”‘’«»()[]{}¿¡<>*_")
_TRAIL = set("\"'“”‘’«»()[]{}.,;:!?…<>*_")
_URL = re.compile(r"^(?:https?://|www\.)|://", re.IGNORECASE)
_EMAIL = re.compile(r"^[\w.+-]+@[\w-]+(?:\.[\w-]+)+$")
_NUMERIC = re.compile(r"^[+\-−±~≈]?(?:R\$|US\$|\$|€|£|¥)?[\d.,:/\-–]*\d[\d.,:/\-–%‰]*$")
_MEASURE = re.compile(r"^[+\-−±]?(?:R\$|US\$|\$|€|£)?\d+(?:[.,]\d+)*(?:º|ª|°[CFK]?|%|‰|[a-zA-Zµμ]{1,4}(?:[²³]|/[a-zA-Z]{1,3})?)$")
_FORMULA_CHARS = set("=<>+×÷^√∑∏∫∂∞≈≠≤≥±·⋅∈∉⊂⊃∪∩→←⇒⇔∀∃∇′″")
_CODE = re.compile(r"_|::|->|^[A-Z]{1,6}[-/]?\d[\w\-/.]*$|^[\w-]+\.[A-Za-z]{2,4}$")
_ACRONYM = re.compile(r"^[A-ZÀ-ÖØ-Þ]{2,6}s?(?:[-/][A-Z0-9À-ÖØ-Þ]{1,6})*$")
_CONFUSABLE_DIGITS = set("015689")
_DIGIT_AT_END = re.compile(r"^[^\W\d_]{4,}[015]$")
_STRAY = set("|¦\\~^`´¨°")
_SPACING_ACCENTS = set("´`~^¨")
_VOWELS = set("aeiouyáéíóúâêôãõàüïèìòùäöëÿ")
_ACUTE_CIRCUMFLEX = set("áéíóúâêôàÁÉÍÓÚÂÊÔÀ")
_PT_SUFFIX_RULES = (
    re.compile(r"menlos?$"),            # -mento lido como -menlo (t→l)
    re.compile(r"rnent[eo]s?$"),        # -mente/-mento com m→rn
    re.compile(r"[êe]ncl[ao]s?$"),      # -ência lido como -êncla (i→l)
    re.compile(r"^rn[aeiouáéíóúâêôãõ]"),  # m inicial lido como rn (nenhuma palavra portuguesa começa com "rn")
    re.compile(r"[^c]clade$"),          # -dade lido como -clade (d→cl)
)
_SENTENCE_END = tuple(".!?…:")
_PROFILES = {"pt": "pt", "en": "latin", "es": "latin", "fr": "latin", "de": "latin", "it": "latin"}


@dataclass
class Token:
    start: int
    end: int
    text: str
    core_start: int
    core_end: int
    core: str
    segment_id: str
    eligible: bool
    rules: list[str] = field(default_factory=list)
    protected: str | None = None
    low_confidence: bool = False

    @property
    def is_word(self) -> bool:
        return any(ch.isalpha() for ch in self.core)

    @property
    def local_rules(self) -> list[str]:
        return [rule for rule in self.rules if rule != "low_confidence"]


@dataclass
class TextAnalysis:
    text: str
    language: str | None
    profile: str
    segments: list[Segment]
    tokens: list[Token]
    report: AnalysisReport
    doc_words: Counter

    def segment(self, segment_id: str) -> Segment:
        for segment in self.segments:
            if segment.id == segment_id:
                return segment
        raise KeyError(segment_id)

    def tokens_in(self, start: int, end: int) -> list[Token]:
        return [t for t in self.tokens if t.start < end and t.end > start]

    def suspicious_tokens(self, segment_id: str | None = None) -> list[Token]:
        return [t for t in self.tokens if t.eligible and t.rules and (segment_id is None or t.segment_id == segment_id)]


# ------------------------------------------------------------------------------------------------
def _letter_script(ch: str) -> str | None:
    if not ch.isalpha():
        return None
    name = unicodedata.name(ch, "")
    for script in ("LATIN", "CYRILLIC", "GREEK", "ARABIC", "HEBREW", "CJK", "HANGUL", "HIRAGANA", "KATAKANA",
                   "DEVANAGARI", "THAI", "TAMIL", "TELUGU"):
        if name.startswith(script) or f" {script} " in f" {name} ":
            return script
    return "OTHER"


def _strip_core(token: str) -> tuple[int, int]:
    start, end = 0, len(token)
    while start < end and token[start] in _LEAD:
        start += 1
    while end > start and token[end - 1] in _TRAIL:
        end -= 1
    return start, end


def segment_text(text: str, *, provenance: str = "ocr") -> list[Segment]:
    """Divide o texto em parágrafos (linhas em branco separam parágrafos). Preserva os deslocamentos."""

    segments: list[Segment] = []
    cursor = 0
    number = 0
    for match in list(re.finditer(r"\n[ \t]*\n(?:[ \t]*\n)*", text)) + [None]:
        stop = match.start() if match else len(text)
        chunk = text[cursor:stop]
        if chunk.strip():
            left = len(chunk) - len(chunk.lstrip())
            right = len(chunk.rstrip())
            number += 1
            segments.append(Segment(id=f"s{number}", text=chunk[left:right], start=cursor + left,
                                    end=cursor + right, provenance=provenance))  # type: ignore[arg-type]
        if match:
            cursor = match.end()
    return segments


def _check_segments(text: str, segments: list[Segment]) -> list[Segment]:
    ordered = sorted(segments, key=lambda s: s.start)
    previous_end = 0
    seen: set[str] = set()
    for segment in ordered:
        if segment.id in seen:
            raise ValueError(f"segmento duplicado: {segment.id}")
        seen.add(segment.id)
        if segment.start < previous_end or segment.end > len(text) or segment.start > segment.end:
            raise ValueError(f"segmento {segment.id} fora dos limites ou sobreposto")
        if text[segment.start:segment.end] != segment.text:
            raise ValueError(f"segmento {segment.id} não corresponde ao texto nas posições informadas")
        previous_end = segment.end
    return ordered


def _rules_for(core: str, profile: str) -> list[str]:
    rules: list[str] = []
    lower = core.lower()
    letters = [ch for ch in core if ch.isalpha()]
    # mistura de alfabetos dentro de uma mesma sequência de letras (homóglifos: о cirílico em palavra latina…)
    for run in re.findall(r"[^\W\d_]+", core):
        scripts = {_letter_script(ch) for ch in run} - {None}
        if "LATIN" in scripts and scripts & {"CYRILLIC", "GREEK"}:
            rules.append("mixed_script")
            break
    if any(ch in _STRAY for ch in core) and len(letters) >= 2:
        rules.append("stray_symbol")
    elif re.search(r"[^\W\d_][!?][^\W\d_]", core):
        rules.append("stray_symbol")
    if re.search(r"(\w)\1\1", lower) and len(letters) >= 3:
        rules.append("rare_double_letter")
    if profile in ("pt", "latin"):
        if (core[:1].islower() and len(core) >= 4 and core.isalpha()
                and any(ch.isupper() for ch in core[2:])):
            rules.append("case_noise")
        if core.isalpha() and len(core) >= 5 and not any(ch in _VOWELS for ch in lower):
            rules.append("no_vowel")
        if core.isalpha() and len(core) >= 25:
            rules.append("long_token")
    if profile == "pt" and core.replace("-", "").isalpha():
        if re.search(r"ç(?=[eiéíêî])|^ç|ç$", lower):
            rules.append("invalid_cedilla")
        # "-çao", "-coes", "-mae"… sem til; "caos" e "aos" não casam (exigem consoante + ao/oes/aes no fim)
        if len(lower) >= 4 and re.search(r"[b-df-hj-np-tv-zç](?:ao|oes|aes)$", lower) and not re.search(r"[ãõ]", lower[-4:]):
            rules.append("missing_tilde")
        if any(pattern.search(lower) for pattern in _PT_SUFFIX_RULES):
            rules.append("confusable_suffix")
        if "rare_double_letter" not in rules and core.islower() and len(core) >= 5 and "ll" in lower:
            rules.append("rare_double_letter")
        if sum(1 for ch in core if ch in _ACUTE_CIRCUMFLEX) >= 2:
            rules.append("multiple_accents")
    return rules


def _digit_in_word(core: str) -> bool:
    if core.isupper() or sum(ch.isalpha() for ch in core) < 2:
        return False
    digits = [i for i, ch in enumerate(core) if ch.isdigit()]
    if not digits or len(digits) > 2 or any(core[i] not in _CONFUSABLE_DIGITS for i in digits):
        return False
    for i in digits:
        left = any(ch.isalpha() for ch in core[:i])
        right = any(ch.isalpha() for ch in core[i + 1:])
        if not (left and right):
            return False
    return True


def _classify(token_text: str, core: str, *, sentence_initial: bool, profile: str) -> tuple[str | None, list[str]]:
    """(tipo de proteção, regras de suspeita)."""

    if not core:
        if token_text and all(ch in _SPACING_ACCENTS for ch in token_text):
            return None, ["stray_symbol"]
        return None, []
    if _URL.search(core):
        return "url", []
    if _EMAIL.match(core):
        return "email", []
    if any(ch in _FORMULA_CHARS for ch in core) or re.search(r"[A-Za-z0-9]\([A-Za-z0-9,]+\)", token_text):
        return "formula", []
    if profile in ("pt", "latin"):
        letters = [ch for ch in core if ch.isalpha()]
        if letters and all(_letter_script(ch) == "GREEK" for ch in letters) and len(letters) <= 3:
            return "formula", []
    if _MEASURE.match(core):
        return "measure", []
    if _NUMERIC.match(core):
        return "number", []
    if any(ch.isdigit() for ch in core):
        if _digit_in_word(core):
            rules = ["digit_in_word"] + _rules_for(core, profile)
            kind = "proper_name" if (core[:1].isupper() and not sentence_initial) else None
            return kind, rules
        if _DIGIT_AT_END.match(core) and not core.isupper() and profile in ("pt", "latin"):
            # "Federa1", "digita1": l lido como 1 no fim da palavra (o validador só aceita SUBSTITUIR o dígito)
            kind = "proper_name" if (core[:1].isupper() and not sentence_initial) else None
            return kind, ["digit_at_word_end"]
        return "code", []
    if _CODE.search(core) and not core.replace("-", "").isalpha():
        return "code", []
    rules = _rules_for(core, profile)
    if _ACRONYM.match(core):
        return "acronym", rules
    if core[:1].isupper() and any(ch.islower() for ch in core) and not sentence_initial:
        return "proper_name", rules
    return None, rules


def analyze_text(text: str, *, segments: list[Segment] | None = None, language: str | None = None,
                 low_confidence_threshold: float = 0.80) -> TextAnalysis:
    profile = _PROFILES.get((language or "").lower(), "latin" if language is None else "universal")
    segs = _check_segments(text, segments) if segments is not None else segment_text(text)
    tokens: list[Token] = []
    for segment in segs:
        eligible = segment.provenance == "ocr"
        low_spans = list(segment.low_confidence_spans)
        if eligible and segment.confidence is not None and segment.confidence < low_confidence_threshold and not low_spans:
            low_spans = [(0, len(segment.text))]
        previous: Token | None = None
        for match in re.finditer(r"\S+", segment.text):
            raw = match.group(0)
            core_start, core_end = _strip_core(raw)
            core = raw[core_start:core_end]
            start = segment.start + match.start()
            line_initial = match.start() == 0 or segment.text[match.start() - 1] == "\n"
            sentence_initial = line_initial or previous is None or previous.text.endswith(_SENTENCE_END)
            protected, rules = _classify(raw, core, sentence_initial=sentence_initial, profile=profile)
            low = eligible and any(a < match.end() and b > match.start() for a, b in low_spans)
            token = Token(start=start, end=start + len(raw), text=raw, core_start=start + core_start,
                          core_end=start + core_end, core=core, segment_id=segment.id, eligible=eligible,
                          rules=rules + (["low_confidence"] if low and core else []), protected=protected,
                          low_confidence=low)
            tokens.append(token)
            previous = token

    eligible_segments = [s for s in segs if s.provenance == "ocr" and s.text.strip()]
    eligible_tokens = [t for t in tokens if t.eligible]
    word_tokens = [t for t in eligible_tokens if t.is_word]
    suspicious = [t for t in eligible_tokens if t.local_rules]
    low_segments = {t.segment_id for t in eligible_tokens if t.low_confidence}
    protected = Counter(t.protected for t in eligible_tokens if t.protected)
    report = AnalysisReport(
        method=ANALYZER_VERSION,
        language=language,
        rules_profile=profile,
        total_tokens=len(eligible_tokens),
        word_tokens=len(word_tokens),
        suspicious=[SuspiciousToken(segment_id=t.segment_id, start=t.core_start, end=t.core_end, text=t.core or t.text,
                                    rules=list(t.rules), low_confidence=t.low_confidence)
                    for t in eligible_tokens if t.rules],
        suspicious_count=len(suspicious),
        suspicious_ratio=round(len(suspicious) / len(word_tokens), 4) if word_tokens else 0.0,
        low_confidence_segments=len(low_segments),
        eligible_segments=len(eligible_segments),
        ineligible_segments=len(segs) - len(eligible_segments),
        protected_count=sum(protected.values()),
        protected_by_kind=dict(protected),
    )
    doc_words = Counter(t.core.lower() for t in tokens if t.is_word)
    return TextAnalysis(text=text, language=language, profile=profile, segments=segs, tokens=tokens, report=report,
                        doc_words=doc_words)


def protected_spans(analysis: TextAnalysis) -> list[ProtectedSpan]:
    return [ProtectedSpan(start=t.core_start, end=t.core_end, kind=t.protected, text=t.core)  # type: ignore[arg-type]
            for t in analysis.tokens if t.protected]


__all__ = ["ANALYZER_VERSION", "RULE_LABELS", "TextAnalysis", "Token", "analyze_text", "protected_spans",
           "segment_text"]
