"""Transformações determinísticas com proveniência (texto processado).

O texto bruto nunca é alterado. Cada transformação registra versão, descrição, quantidade de
alterações e hashes de entrada e saída.

Escolhas deliberadas:
- NFC (e não NFKC): compõe acentos sem converter caracteres de compatibilidade nem aproximar
  caracteres de alfabetos diferentes.
- Sem dehifenização, correção ortográfica ou substituição de caracteres nesta versão.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

from ..contracts import Block, Transformation


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _record(step_id: str, step: str, version: str, description: str, before: str, after: str, changes: int) -> Transformation:
    return Transformation(
        id=step_id,
        step=step,
        version=version,
        description=description,
        deterministic=True,
        applied_to="processed",
        changes=changes,
        input_sha256=sha256_text(before),
        output_sha256=sha256_text(after),
    )


_SPACES = re.compile(r"[ \t ]{2,}")


def compose_processed_text(raw_text: str, pages_blocks: list[list[Block]]) -> tuple[str, list[Transformation]]:
    transformations: list[Transformation] = []

    composed = "\n\n".join("\n\n".join(block.text for block in blocks) for blocks in pages_blocks if blocks)
    transformations.append(_record(
        "t1", "reading-layout", "1",
        "Organiza as linhas em fileiras e parágrafos conforme a ordem de leitura (layout-lines/1).",
        raw_text, composed, sum(len(blocks) for blocks in pages_blocks),
    ))

    nfc = unicodedata.normalize("NFC", composed)
    nfc_changes = sum(1 for a, b in zip(composed, nfc) if a != b) + abs(len(composed) - len(nfc))
    transformations.append(_record(
        "t2", "unicode-nfc", "1",
        "Normalização Unicode NFC (compõe acentos; não aplica NFKC nem conversões entre alfabetos).",
        composed, nfc, nfc_changes,
    ))

    cleaned_lines = []
    whitespace_changes = 0
    for line in nfc.split("\n"):
        new = _SPACES.sub(" ", line).rstrip()
        if new != line:
            whitespace_changes += 1
        cleaned_lines.append(new)
    cleaned = "\n".join(cleaned_lines).strip("\n")
    transformations.append(_record(
        "t3", "whitespace", "1",
        "Reduz sequências de espaços a um espaço e remove espaços no fim das linhas.",
        nfc, cleaned, whitespace_changes,
    ))
    return cleaned, transformations
