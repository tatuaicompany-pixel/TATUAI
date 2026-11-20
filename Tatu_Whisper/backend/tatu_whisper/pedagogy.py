"""Pedagogical classification and contextual correction (Groq LLM), sharing one lecture context.

The LLM is never trusted blindly: corrections pass mechanical guards (similarity and length bounds per level,
minimum confidence) and are rejected — keeping Whisper's original — when they look like invention or summary.
"""
from __future__ import annotations

import json

from tatu_whisper.reconcile import similarity, word_changes

SUBJECTS = [
    "Matemática", "Física", "Química", "Biologia", "História", "Geografia", "Filosofia", "Sociologia",
    "Língua Portuguesa", "Literatura", "Inglês", "Artes", "Educação Física", "Ciências", "Tecnologia",
    "Outras / Não identificado",
]
UNKNOWN = SUBJECTS[-1]

_STR_LIST = {"type": "array", "items": {"type": "string"}}
CLASSIFICATION_SCHEMA = {
    "type": "object",
    "properties": {
        "subject": {"type": "string", "enum": SUBJECTS},
        "knowledge_area": {"type": "string"},
        "topic": {"type": "string"},
        "subtopics": _STR_LIST,
        "concepts": _STR_LIST,
        "keywords": _STR_LIST,
        "definitions": {"type": "array", "items": {
            "type": "object", "properties": {"term": {"type": "string"}, "definition": {"type": "string"}},
            "required": ["term", "definition"], "additionalProperties": False}},
        "formulas": _STR_LIST,
        "names": {"type": "array", "items": {
            "type": "object", "properties": {"name": {"type": "string"},
                                             "kind": {"type": "string", "enum": ["histórico", "científico",
                                                                                 "geográfico", "outro"]}},
            "required": ["name", "kind"], "additionalProperties": False}},
        "summary": {"type": "string"},
        "confidence": {"type": "number"},
        "classification_status": {"type": "string", "enum": ["classified", "insufficient_evidence"]},
    },
    "required": ["subject", "knowledge_area", "topic", "subtopics", "concepts", "keywords", "definitions",
                 "formulas", "names", "summary", "confidence", "classification_status"],
    "additionalProperties": False,
}

CORRECTION_SCHEMA = {
    "type": "object",
    "properties": {"corrections": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "text": {"type": "string"}, "confidence": {"type": "number"},
                       "uncertain": _STR_LIST},
        "required": ["id", "text", "confidence", "uncertain"], "additionalProperties": False}}},
    "required": ["corrections"],
    "additionalProperties": False,
}

_CLASSIFY_SYSTEM = f"""Você é o classificador pedagógico do TATU'AI para aulas do Ensino Médio brasileiro.
Recebe a transcrição automática (pode conter erros de reconhecimento) de uma aula em andamento e, quando houver,
a classificação anterior da mesma aula. Atualize a classificação considerando TODO o contexto acumulado.

Regras:
- Use somente evidências presentes na transcrição. Não invente conteúdos, definições, fórmulas ou nomes.
- "subject" deve ser exatamente uma de: {", ".join(SUBJECTS)}.
- Se a evidência for insuficiente, use subject "{UNKNOWN}", classification_status "insufficient_evidence",
  confidence <= 0.4 e listas vazias quando nada tiver sido dito.
- "definitions": apenas definições efetivamente explicadas na aula (texto curto, fiel ao que foi dito).
- "formulas": apenas fórmulas efetivamente ditas, em notação textual simples (ex.: "f(x) = ax + b").
- "names": pessoas, lugares e termos históricos/científicos/geográficos citados.
- "summary": resumo pedagógico fiel, em português, de 2 a 5 frases, sem acrescentar conteúdo.
- Listas com no máximo 10 itens; textos curtos. confidence entre 0 e 1.
Responda somente com o JSON pedido."""

_LEVELS = {
    1: "NÍVEL 1 — correção leve: corrija apenas pontuação, capitalização, espaçamento e erros ortográficos "
       "evidentes. Não troque palavras por outras.",
    2: "NÍVEL 2 — correção contextual: além do nível 1, corrija palavras reconhecidas incorretamente quando o "
       "contexto da disciplina deixar a palavra correta evidente (terminologia acadêmica, nomes próprios, "
       "termos científicos, matemáticos, históricos e geográficos).",
    3: "NÍVEL 3 — correção avançada: além do nível 2, reconstrua frases fragmentadas pelo reconhecimento e "
       "recupere palavras pelo contexto quando houver alta confiança, mantendo um texto por id.",
}
# Guards per level: (min similarity to the original, max length growth, min length ratio)
GUARDS = {1: (0.80, 1.20, 0.80), 2: (0.65, 1.30, 0.70), 3: (0.50, 1.40, 0.60)}
MIN_CONFIDENCE = 0.7


def _context_line(classification: dict | None) -> str:
    if not classification or classification.get("classification_status") != "classified":
        return "Disciplina ainda não identificada."
    c = classification
    return (f"Disciplina: {c.get('subject')}. Assunto: {c.get('topic')}. "
            f"Termos da aula: {', '.join((c.get('keywords') or []) + (c.get('concepts') or []))[:400]}.")


def classify_messages(text: str, previous: dict | None) -> list[dict]:
    prev = json.dumps(previous, ensure_ascii=False) if previous else "nenhuma"
    return [{"role": "system", "content": _CLASSIFY_SYSTEM},
            {"role": "user", "content": f"Classificação anterior: {prev}\n\nTranscrição (trecho mais recente):\n{text}"}]


def correction_messages(batch: list[dict], context_before: str, classification: dict | None, level: int) -> list[dict]:
    system = (
        "Você revisa legendas automáticas (Whisper) de uma aula. " + _LEVELS[level] + "\n"
        "Proibido: inventar frases, completar explicações não pronunciadas, alterar o sentido do professor, "
        "remover informações, resumir ou juntar/dividir ids. Na dúvida, mantenha a palavra original e "
        "liste-a em \"uncertain\".\n"
        "Devolva em \"corrections\" SOMENTE os segmentos que você alterou ou nos quais encontrou trechos incertos; "
        "cada um com o texto completo revisado do segmento, \"confidence\" (0 a 1) e \"uncertain\" (trechos "
        "duvidosos do texto). Segmentos corretos não devem aparecer. " + _context_line(classification))
    payload = json.dumps([{"id": s["id"], "text": s["text"]} for s in batch], ensure_ascii=False)
    user = f"Contexto anterior (somente leitura): {context_before or '—'}\n\nSegmentos: {payload}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def judge_correction(original: str, proposal: str, confidence: float, level: int) -> tuple[str, str, list[dict]]:
    """Return (review_state, applied_text, changes). States: corrected | unchanged | uncertain."""
    proposal = " ".join(proposal.split())
    if not proposal or proposal == original:
        return "unchanged", original, []
    min_sim, max_growth, min_ratio = GUARDS[level]
    ratio = len(proposal) / max(1, len(original))
    if (confidence < MIN_CONFIDENCE or similarity(original, proposal) < min_sim
            or len(proposal) > len(original) * max_growth + 12 or ratio < min_ratio):
        return "uncertain", original, word_changes(original, proposal)
    return "corrected", proposal, word_changes(original, proposal)


def clean_classification(data: dict) -> dict:
    """Bound list sizes and normalize values coming from the model."""
    out = dict(data)
    if out.get("subject") not in SUBJECTS:
        out["subject"] = UNKNOWN
    for key in ("subtopics", "concepts", "keywords", "formulas", "definitions", "names"):
        out[key] = [x for x in (out.get(key) or []) if x][:10]
    try:
        out["confidence"] = max(0.0, min(1.0, float(out.get("confidence") or 0)))
    except (TypeError, ValueError):
        out["confidence"] = 0.0
    if out["subject"] == UNKNOWN:
        out["classification_status"] = "insufficient_evidence"
    return out
