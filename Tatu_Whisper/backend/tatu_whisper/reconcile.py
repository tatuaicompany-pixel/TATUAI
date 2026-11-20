"""Pure text logic for caption continuity: overlap reconciliation, duplicate and hallucination filtering."""
from __future__ import annotations

import difflib
import re
import unicodedata

_WORD = re.compile(r"\w+", re.UNICODE)

# Phrases Whisper is known to produce on silence/noise (training-data subtitles), compared normalized.
HALLUCINATIONS = {
    "obrigado", "obrigada", "obrigado por assistir", "obrigada por assistir", "tchau", "ate a proxima",
    "inscrevase no canal", "legendas pela comunidade amaraorg", "legenda adriana zanotto",
    "thank you", "thanks for watching", "thank you for watching", "subtitles by the amaraorg community",
    "you", "e ai", "musica", "risos", "aplausos",
}
LANG_CODES = {"portuguese": "pt", "english": "en", "spanish": "es", "french": "fr", "german": "de",
              "italian": "it", "pt": "pt", "en": "en", "es": "es", "fr": "fr", "de": "de", "it": "it"}


def norm(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", word.lower()) if unicodedata.category(c) != "Mn")


def tokens(text: str) -> list[str]:
    return [norm(m.group()) for m in _WORD.finditer(text)]


def overlap_cut(prev_text: str, new_text: str, max_window: int = 15, max_skip: int = 2) -> str:
    """Drop from `new_text` the leading words that repeat the end of `prev_text`.

    Chunks forced to cut mid-speech carry ~0.8 s of the previous audio, so the new transcript starts with
    words already shown. The first new word may be a fragment of a split word, hence `max_skip`.
    """
    prev = tokens(prev_text)[-max_window:]
    spans = list(_WORD.finditer(new_text))
    new = [norm(m.group()) for m in spans]
    for k in range(min(len(prev), len(new)), 0, -1):
        for skip in range(0, max_skip + 1):
            window = new[skip:skip + k]
            if len(window) < k:
                continue
            hits = sum(a == b for a, b in zip(window, prev[-k:]))
            exact = hits == k
            if not (exact or (k >= 4 and hits >= k - 1)):
                continue
            if k == 1 and len(window[0]) < 5:
                continue  # a single short word ("de", "e") is not evidence of overlap
            cut = spans[skip + k - 1].end()
            return new_text[cut:].lstrip(" ,;:.!?…-")
    return new_text.strip()


def is_hallucination(seg: dict, voiced_ms: int) -> bool:
    """Whisper decoding thresholds (no_speech 0.6 / logprob -1.0 / compression 2.4) plus known silence phrases."""
    text = seg.get("text", "")
    if not re.search(r"\w", text):
        return True
    nsp = float(seg.get("no_speech_prob") or 0.0)
    lp = float(seg.get("avg_logprob") or 0.0)
    if nsp > 0.6 and lp < -1.0:
        return True
    if float(seg.get("compression_ratio") or 0.0) > 2.4:
        return True
    words = tokens(text)
    if len(words) == 1 and len(words[0]) <= 2 and voiced_ms < 1000:
        return True  # e.g. a lone "o" decoded from a mostly-noise tail chunk (seen with the real Groq Whisper)
    joined = "".join(words)
    known = any(joined == "".join(h.split()) for h in HALLUCINATIONS)
    return known and (voiced_ms < 1500 or nsp > 0.3 or lp < -0.7)


def same_text(a: str, b: str) -> bool:
    return tokens(a) == tokens(b)


def word_changes(original: str, corrected: str) -> list[dict]:
    """Word-level diff used to show exactly which parts the reviewer changed."""
    a, b = original.split(), corrected.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op != "equal":
            out.append({"from": " ".join(a[i1:i2]), "to": " ".join(b[j1:j2])})
    return out


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(a=tokens(a), b=tokens(b), autojunk=False).ratio()
