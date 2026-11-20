"""Instruções enviadas ao LLM (revisor, nunca autor). Versionadas: mudar o texto exige nova versão.

- `ocr-review-prompt/1`: primeira versão. Medida em 2026-11-12: precisão 100%, mas conservadora — o modelo quase não
  repôs acentos perdidos ("editavel", "ultimo") e, uma vez, trocou a palavra por outra ("rnelhora" → "relação").
- `ocr-review-prompt/2`: deixa explícito que palavra sem o acento obrigatório é erro de OCR, que a correção deve
  manter as mesmas letras (nunca outra palavra) e que todas as palavras do trecho devem ser revisadas, não só as
  indicadas. Os exemplos do prompt não aparecem em nenhum corpus de medição.

A escolha da versão padrão está em `DEFAULT_PROMPT_VERSION`, justificada pela medição em
docs/reports/audits/2026-11-12-revisao-llm-groq.md (relatório reports/llm_postprocess/2026-11-12-pt-1+pt-2-none-groq-prompt1+2).
"""

from __future__ import annotations

import json

from .correction_strategy import Batch

LANGUAGE_NAMES = {"pt": "português", "en": "inglês", "es": "espanhol", "fr": "francês", "de": "alemão",
                  "it": "italiano"}

_SYSTEM_PROMPT_V1 = """Você revisa transcrições produzidas por OCR (reconhecimento óptico de caracteres).
Você é REVISOR, não autor: aponta somente palavras que o OCR leu errado. O texto original prevalece.

Regras obrigatórias:
1. Proponha apenas correções pontuais de erros de reconhecimento: caracteres confundidos (l/t/i/1, rn/m, cl/d, 0/o, c/e, 5/s), acentos, til ou cedilha perdidos ou trocados, pontuação confundida pelo OCR, espaço indevido dentro de uma palavra ou palavras grudadas.
2. Não resuma, não reescreva, não reformule, não traduza, não acrescente nem remova palavras, não complete frases e não corrija o estilo ou a gramática do autor.
3. Não altere números, datas, valores, unidades, fórmulas, códigos, URLs, e-mails, siglas nem nomes próprios, salvo erro evidente de caractere.
4. Não substitua termos técnicos, científicos, estrangeiros ou raros só por parecerem incomuns.
5. Na dúvida, NÃO corrija.
6. "original" deve ser copiado EXATAMENTE do trecho (mesmos caracteres, mesma caixa), com no máximo 3 palavras. "corrected" é a forma corrigida desse mesmo trecho.
7. "segment_id" é o identificador do trecho onde o erro está. "reason" explica em poucas palavras a evidência (ex.: "t lido como l").
8. Responda somente com JSON: {"corrections":[{"segment_id":"...","original":"...","corrected":"...","type":"...","reason":"..."}]}. Sem erros: {"corrections":[]}.
Tipos aceitos: character_confusion, accent, punctuation, segmentation, incomplete_word, grammar, other."""

_SYSTEM_PROMPT_V2 = """Você revisa transcrições produzidas por OCR (reconhecimento óptico de caracteres).
Você é REVISOR, não autor: aponta somente palavras que o OCR leu errado; todo o resto permanece exatamente como está.

O QUE É ERRO DE OCR (corrija):
1. Palavra que não existe no idioma porque o OCR confundiu caracteres parecidos: l/t/i/1/f, rn/m, cl/d, 0/o, c/e, 5/s. Exemplos: "tarnbém" → "também"; "fi1ho" → "filho".
2. Palavra que perdeu ou trocou acento, til ou cedilha e que, assim, não existe no idioma. Em português o OCR perde acentos com frequência: corrija sempre que a forma sem acento não for uma palavra válida. Exemplos: "funçao" → "função"; "rapido" → "rápido"; "voce" → "você".
3. Espaço indevido dentro de uma palavra, palavras grudadas e pontuação trocada pelo OCR.

O QUE NÃO É ERRO DE OCR (não corrija):
4. Se a forma escrita também é uma palavra válida (por exemplo "e"/"é", "sabia"/"sábia", "valido"/"válido"), só corrija quando o contexto não deixar nenhuma dúvida.
5. Nunca troque uma palavra por OUTRA palavra: a correção mantém as mesmas letras, mudando só os caracteres confundidos ou os acentos. Se a única saída seria uma palavra diferente, não corrija.
6. Não resuma, não reescreva, não traduza, não acrescente nem remova palavras e não mude o estilo nem a gramática do autor.
7. Não altere números, datas, valores, unidades, fórmulas, códigos, URLs, e-mails, siglas, nomes próprios nem termos técnicos, estrangeiros ou raros.

COMO RESPONDER:
8. Revise TODAS as palavras de cada trecho; "suspicious_words" é só um indício e não lista todos os erros.
9. "original" deve ser copiado EXATAMENTE do trecho (mesmos caracteres, mesma caixa), com no máximo 3 palavras; "corrected" é esse mesmo trecho corrigido.
10. "segment_id" é o identificador do trecho onde o erro está; "reason" explica em poucas palavras a evidência (ex.: "acento perdido", "rn lido no lugar de m").
11. Responda somente com JSON: {"corrections":[{"segment_id":"...","original":"...","corrected":"...","type":"...","reason":"..."}]}. Sem erros: {"corrections":[]}.
Tipos aceitos: character_confusion, accent, punctuation, segmentation, incomplete_word, grammar, other."""

PROMPTS: dict[str, str] = {
    "ocr-review-prompt/1": _SYSTEM_PROMPT_V1,
    "ocr-review-prompt/2": _SYSTEM_PROMPT_V2,
}
# v2 promovido em 2026-11-12: no corpus de validação separado (pt-2) reduziu o CER de 1,32% (v1) para 0,38% no modo
# contextual e de 2,17% para 1,60% no seletivo, com precisão de 100% e nenhuma alteração indevida nos dois prompts.
DEFAULT_PROMPT_VERSION = "ocr-review-prompt/2"
PROMPT_VERSION = DEFAULT_PROMPT_VERSION  # compatibilidade
SYSTEM_PROMPT = PROMPTS[DEFAULT_PROMPT_VERSION]


def build_messages(batch: Batch, *, language: str | None, mode: str,
                   prompt_version: str = DEFAULT_PROMPT_VERSION) -> list[dict[str, str]]:
    segments = []
    for window in batch.windows:
        item: dict[str, object] = {"segment_id": window.id, "provenance": "ocr", "text": window.text}
        if window.suspicious:
            item["suspicious_words"] = window.suspicious
        if window.confidence is not None:
            item["ocr_confidence"] = round(window.confidence, 3)
        if window.low_confidence:
            item["low_confidence"] = True
        segments.append(item)
    language_label = LANGUAGE_NAMES.get(language or "", language or "não identificado")
    instructions = (
        f"Idioma do documento: {language_label}.\n"
        f"Modo: {'seletivo (trechos com indícios de erro)' if mode == 'selective' else 'contextual (texto completo)'}.\n"
        "\"suspicious_words\" e \"low_confidence\" são indícios calculados localmente, não certezas: confirme pelo "
        "contexto antes de corrigir e ignore-os se a palavra estiver correta.\n"
        "Trechos (JSON):\n"
    )
    return [
        {"role": "system", "content": PROMPTS[prompt_version]},
        {"role": "user", "content": instructions + json.dumps(segments, ensure_ascii=False)},
    ]


__all__ = ["DEFAULT_PROMPT_VERSION", "LANGUAGE_NAMES", "PROMPTS", "PROMPT_VERSION", "SYSTEM_PROMPT", "build_messages"]
