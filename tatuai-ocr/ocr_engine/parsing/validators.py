from __future__ import annotations

from typing import Dict, List, Tuple


def _control_chars(text: str) -> int:
    return sum(1 for c in text if (ord(c) < 32 and c not in "\n\r\t") or 126 < ord(c) < 160)


def suspicious_text(text: str) -> List[Tuple[str, str]]:
    warnings: List[Tuple[str, str]] = []
    words = text.split()
    if len(words) > 5 and len(set(words)) / len(words) < 0.3:
        warnings.append(("REPETITIVE_OUTPUT", "Alta repetição de palavras."))
    if _control_chars(text):
        warnings.append(("SUSPICIOUS_CHARACTERS", "Caracteres de controle/estranhos."))
    if text and sum(1 for c in text if c.isdigit()) / len(text) > 0.5:
        warnings.append(("EXCESSIVE_DIGITS", "Excesso de números."))
    if words and sum(1 for w in words if len(w) == 1) / len(words) > 0.3:
        warnings.append(("FRAGMENTED_TOKENS", "Muitos tokens de 1 caractere."))
    if len(text) > 5 and len(set(text)) < 5:
        warnings.append(("LOW_CHARACTER_DIVERSITY", "Baixa diversidade de caracteres."))
    return warnings


def collect_warnings(best, all_results, image_quality: Dict) -> List[Dict[str, str]]:
    warnings: List[Dict[str, str]] = []
    if not best.text:
        return [{"code": "NO_TEXT", "message": "Nenhum texto detectado."}]
    if len(best.text) < 5:
        warnings.append({"code": "TEXT_TOO_SHORT", "message": "Texto muito curto."})
    if best.confidence < 50:
        warnings.append({"code": "LOW_CONFIDENCE", "message": f"Confiança baixa ({best.confidence:.1f}%)"})
    alpha = sum(1 for c in best.text if c.isalpha())
    if best.text and alpha / len(best.text) < 0.3:
        warnings.append({"code": "LOW_ALPHA_RATIO", "message": "Baixa proporção alfabética."})
    texts = [r.text for r in all_results if r.text]
    if len(texts) > 1 and len(set(texts)) == len(texts):
        warnings.append({"code": "VARIANT_DIVERGENCE", "message": "Divergência entre variantes."})
    if image_quality.get("laplacian_variance", 0) < 50:
        warnings.append({"code": "HIGH_BLUR", "message": "Imagem possivelmente desfocada."})
    if image_quality.get("contrast", 0) < 60:
        warnings.append({"code": "LOW_CONTRAST", "message": "Contraste baixo."})
    if image_quality.get("noise_std", 0) > 15:
        warnings.append({"code": "HIGH_NOISE", "message": "Ruído alto."})
    for code, message in suspicious_text(best.text):
        warnings.append({"code": code, "message": message})
    return warnings
