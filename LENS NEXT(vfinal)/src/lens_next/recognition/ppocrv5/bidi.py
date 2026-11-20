"""Conversão da saída CTC (ordem visual, esquerda→direita) para a ordem lógica Unicode em linhas RTL.

O reconhecedor CTC emite os caracteres na ordem em que aparecem da esquerda para a direita na imagem. Para
escritas da direita para a esquerda (árabe, persa, urdu…), a ordem lógica — a que o Unicode armazena e que
copiar, exportar e ler em voz alta exigem — é a inversa, exceto dentro de trechos esquerda→direita (números,
palavras latinas), que mantêm a ordem interna. Parênteses e similares são espelhados.

Método (bidi-visual-to-logical/1): equivalente ao `pred_reverse` do PaddleOCR 2.x, ampliado para tratar
algarismos arábico-índicos (classe AN) como trecho esquerda→direita e espelhar pares de pontuação.
"""

from __future__ import annotations

import unicodedata

BIDI_METHOD = "bidi-visual-to-logical/1"
_LTR_CLASSES = {"L", "EN", "AN"}
_JOINERS = {"ES", "ET", "CS"}  # separadores que ficam dentro de um trecho LTR quando entre dois caracteres LTR
_MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{", "<": ">", ">": "<", "«": "»", "»": "«"}


def _is_ltr(char: str) -> bool:
    return unicodedata.bidirectional(char) in _LTR_CLASSES


def visual_to_logical(text: str) -> str:
    runs: list[str] = []
    current = ""
    for index, char in enumerate(text):
        if _is_ltr(char):
            current += char
            continue
        joins = (
            current
            and unicodedata.bidirectional(char) in _JOINERS
            and index + 1 < len(text)
            and _is_ltr(text[index + 1])
        )
        if joins:
            current += char
            continue
        if current:
            runs.append(current)
            current = ""
        runs.append(_MIRROR.get(char, char))
    if current:
        runs.append(current)
    return "".join(reversed(runs))
