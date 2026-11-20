"""Reconstrução documental inicial (layout-lines/1).

1. Linhas na mesma faixa vertical formam uma fileira; fileiras de cima para baixo, linhas da esquerda
   para a direita — ou da direita para a esquerda quando a maioria das linhas da fileira é RTL (árabe…).
2. Parágrafos: nova quebra quando o espaço vertical entre fileiras excede 0,9 × altura mediana.

Limitação declarada (lição do legado): documentos em várias colunas podem sair intercalados; tabelas,
títulos e cabeçalhos não são reconstruídos nesta versão.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median

from ..contracts import Block, Line
from ..recognition import RawLine

LAYOUT_VERSION = "layout-lines/1"
LAYOUT_LIMITATION = (
    "Layout inicial: ordem de leitura por fileiras (coluna única). Colunas múltiplas, tabelas e títulos "
    "ainda não são reconstruídos."
)


@dataclass
class OrderedPage:
    lines: list[Line]
    rows: list[list[Line]]
    blocks: list[Block]
    origins: list[RawLine] = field(default_factory=list)
    """`origins[i]` é a linha crua que deu origem a `lines[i]`.

    Permite devolver cada linha ordenada ao motor que a produziu sem duplicar identificadores
    quando vários motores atuam na mesma página.
    """


def _bbox(polygon: tuple[tuple[float, float], ...]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    return (min(xs), min(ys), max(xs), max(ys))


def _union(boxes: list[tuple[float, float, float, float]]) -> tuple[float, float, float, float]:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def order_page(raw_lines: list[RawLine], page_index: int, uncertainty_threshold: float) -> OrderedPage:
    items = []
    for raw in raw_lines:
        if not raw.polygon:
            continue
        items.append((raw, _bbox(raw.polygon)))
    items.sort(key=lambda item: (item[1][1], item[1][0]))

    rows_raw: list[list[tuple[RawLine, tuple[float, float, float, float]]]] = []
    for raw, box in items:
        center = (box[1] + box[3]) / 2
        placed = False
        if rows_raw:
            row = rows_raw[-1]
            top = min(b[1] for _, b in row)
            bottom = max(b[3] for _, b in row)
            if top <= center <= bottom:
                row.append((raw, box))
                placed = True
        if not placed:
            rows_raw.append([(raw, box)])

    lines: list[Line] = []
    origins: list[RawLine] = []
    rows: list[list[Line]] = []
    counter = 0
    for row in rows_raw:
        rtl = sum(1 for raw, _ in row if raw.direction == "rtl") * 2 > len(row)
        row.sort(key=(lambda item: -item[1][2]) if rtl else (lambda item: item[1][0]))
        row_lines = []
        for raw, box in row:
            counter += 1
            line = Line(
                id=f"p{page_index + 1}-l{counter}",
                text=raw.text,
                confidence=None if raw.confidence is None else round(raw.confidence, 4),
                bbox=tuple(round(v, 1) for v in box),
                polygon=[(round(x, 1), round(y, 1)) for x, y in raw.polygon],
                uncertain=raw.confidence is not None and raw.confidence < uncertainty_threshold,
                script=raw.script,
                recognizer_id=raw.recognizer_id,
                direction="rtl" if raw.direction == "rtl" else "ltr",
            )
            lines.append(line)
            origins.append(raw)
            row_lines.append(line)
        rows.append(row_lines)

    blocks: list[Block] = []
    if rows:
        heights = [line.bbox[3] - line.bbox[1] for line in lines]
        median_height = median(heights) if heights else 0.0
        current: list[list[Line]] = [rows[0]]
        previous_bottom = max(line.bbox[3] for line in rows[0])
        for row in rows[1:]:
            top = min(line.bbox[1] for line in row)
            if median_height and top - previous_bottom > 0.9 * median_height:
                blocks.append(_make_block(current, page_index, len(blocks) + 1))
                current = []
            current.append(row)
            previous_bottom = max(line.bbox[3] for line in row)
        blocks.append(_make_block(current, page_index, len(blocks) + 1))
    return OrderedPage(lines=lines, rows=rows, blocks=blocks, origins=origins)


def _make_block(rows: list[list[Line]], page_index: int, number: int) -> Block:
    row_texts = [" ".join(line.text for line in row) for row in rows]
    block_lines = [line for row in rows for line in row]
    return Block(
        id=f"p{page_index + 1}-b{number}",
        kind="paragraph",
        line_ids=[line.id for line in block_lines],
        bbox=tuple(round(v, 1) for v in _union([line.bbox for line in block_lines])),
        text="\n".join(row_texts),
    )
