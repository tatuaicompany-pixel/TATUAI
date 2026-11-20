"""Ponto de entrada do executável: janela com câmera ao vivo e um botão Ligar/Desligar.

Ligar sobe o FastAPI em :8000 e a câmera. Quando o quadro fica legível e o
detector acha texto, a captura dispara sozinha; o selo de status mostra cada
etapa (procurando, texto detectado, lendo, texto extraído) e a prévia do texto
extraído aparece ao lado do vídeo. Desligar (ou fechar a janela) encerra tudo.
"""

from __future__ import annotations

import os
import queue
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

# Precisa vir antes do import do cv2: as transformações de hardware do Media
# Foundation fazem algumas webcams abrirem sem entregar frames.
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")

HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}/#nova"

PREVIEW_W, PREVIEW_H = 640, 360
TEXT_PREVIEW_CHARS = 600
# Captura automática: texto identificado num quadro legível e parado por este tempo.
STABLE_SECONDS = 0.6
MIN_INTERVAL_S = 2.0
# Quanto tempo o selo "TEXTO EXTRAÍDO" e a borda verde ficam visíveis.
RESULT_FLASH_S = 4.0
CAMERA_RETRY_S = 3.0
CAMERA_LOST_S = 2.0

# Tema claro: branco e azul, cantos arredondados (mesma paleta da interface web).
BG = "#f2f7ff"
PANEL = "#ffffff"
SOFT = "#e8f1ff"
MUTED = "#52677f"
FG = "#0f2a4a"
BLUE = "#1a73e8"
BLUE_DARK = "#1557b0"
GREEN = "#16a34a"
AMBER = "#f59e0b"
RED = "#e5484d"
GRAY = "#8aa4c8"  # estado neutro (desligado, procurando): azul acinzentado
WARN_TEXT = "#b45309"
ERROR_TEXT = "#c62828"
FONT = "Segoe UI"


GRAD_END = "#4f9cf9"  # fim do gradiente azul (faixa do topo, botões selecionados)
SHADOW = "#1a3d7a"  # cor-base das sombras (azul muito escuro, aplicado bem transparente)


def round_rect(canvas, x1, y1, x2, y2, r, **kw):
    """Retângulo de cantos arredondados num Canvas (polígono suavizado; sem antisserrilhado)."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)


def _rgb(color: str) -> tuple:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _shade(color: str, factor: float) -> str:
    """Escurece (factor < 1) ou clareia (factor > 1) uma cor #rrggbb, para o hover."""
    rgb = list(_rgb(color))
    if factor >= 1:
        rgb = [int(c + (255 - c) * (factor - 1)) for c in rgb]
    else:
        rgb = [int(c * factor) for c in rgb]
    return "#" + "".join(f"{max(0, min(255, c)):02x}" for c in rgb)


def _mix(a: str, b: str, t: float) -> str:
    """Cor entre a (t=0) e b (t=1)."""
    ra, rb = _rgb(a), _rgb(b)
    return "#" + "".join(f"{int(x + (y - x) * t):02x}" for x, y in zip(ra, rb))


SS = 3  # supersampling: desenha 3x maior e reduz, para bordas lisas


def _aa_mask(size, box, radius, ellipse=False):
    """Máscara 'L' antisserrilhada de um retângulo arredondado (ou elipse) dentro de size."""
    from PIL import Image, ImageDraw

    w, h = size
    big = Image.new("L", (w * SS, h * SS), 0)
    draw = ImageDraw.Draw(big)
    sbox = tuple(int(v * SS) for v in box)
    if ellipse:
        draw.ellipse(sbox, fill=255)
    else:
        draw.rounded_rectangle(sbox, radius=int(radius * SS), fill=255)
    return big.resize((w, h), Image.LANCZOS)


def _fill_image(size, fill, gradient=None, horizontal=False):
    from PIL import Image

    if not gradient:
        return Image.new("RGB", size, _rgb(fill))
    ramp = Image.linear_gradient("L")  # 256x256, de cima (0) para baixo (255)
    if horizontal:
        ramp = ramp.rotate(90, expand=True)  # topo (0) vira a esquerda: gradient[0] à esquerda
    ramp = ramp.resize(size)
    return Image.composite(Image.new("RGB", size, _rgb(gradient[1])), Image.new("RGB", size, _rgb(gradient[0])), ramp)


def render_card(w, h, radius, fill, bg, shadow=0, gradient=None, ring=None):
    """Imagem PIL de um cartão arredondado sobre a cor bg, com sombra suave opcional.

    Com shadow > 0 o cartão fica recuado `shadow` px dos lados e embaixo (espaço da sombra);
    card_box() devolve a área útil.
    """
    from PIL import Image, ImageFilter

    w, h = max(2, int(w)), max(2, int(h))
    base = Image.new("RGB", (w, h), _rgb(bg))
    box = card_box(w, h, shadow)
    if box[2] - box[0] < 4 or box[3] - box[1] < 4:
        return base  # ainda sem tamanho (antes do primeiro layout)
    radius = min(radius, (box[2] - box[0]) / 2, (box[3] - box[1]) / 2)
    if shadow:
        drop = Image.new("L", (w, h), 0)
        sbox = (box[0], box[1] + shadow // 3, box[2], box[3] + shadow // 3)
        from PIL import ImageDraw

        ImageDraw.Draw(drop).rounded_rectangle(sbox, radius=radius, fill=46)
        drop = drop.filter(ImageFilter.GaussianBlur(shadow / 2))
        base = Image.composite(Image.new("RGB", (w, h), _rgb(SHADOW)), base, drop)
    if ring:
        outer = (box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2)
        base = Image.composite(Image.new("RGB", (w, h), _rgb(ring)), base, _aa_mask((w, h), outer, radius + 2))
    mask = _aa_mask((w, h), box, radius)
    return Image.composite(_fill_image((w, h), fill, gradient), base, mask)


def card_box(w, h, shadow=0):
    if not shadow:
        return (0, 0, w - 1, h - 1)
    return (shadow, max(1, shadow // 3), w - 1 - shadow, h - 1 - shadow)


def draw_icon(img, center, size, kind, color):
    """Ícone simples desenhado com antisserrilhado: 'eye' (olho) ou 'waves' (ondas de som / legenda)."""
    from PIL import Image, ImageDraw

    w, h = img.size
    big = Image.new("L", (w * SS, h * SS), 0)
    draw = ImageDraw.Draw(big)
    cx, cy, s = center[0] * SS, center[1] * SS, size * SS
    if kind == "eye":
        draw.ellipse((cx - s, cy - s * 0.6, cx + s, cy + s * 0.6), outline=255, width=max(2, int(s * 0.17)))
        draw.ellipse((cx - s * 0.32, cy - s * 0.32, cx + s * 0.32, cy + s * 0.32), fill=255)
    else:
        bar, step = s * 0.2, s * 0.42
        for i, frac in enumerate((0.35, 0.7, 1.0, 0.7, 0.35)):
            x = cx + (i - 2) * step
            draw.rounded_rectangle((x - bar / 2, cy - s * frac, x + bar / 2, cy + s * frac), radius=bar / 2, fill=255)
    mask = big.resize((w, h), Image.LANCZOS)
    return Image.composite(Image.new("RGB", (w, h), _rgb(color)), img, mask)


_FONT_CACHE: dict = {}


def _pil_font(size: int, bold: bool = False):
    """Segoe UI do Windows para o texto desenhado em imagens (cartão de métricas sobre o vídeo)."""
    from PIL import ImageFont

    key = (size, bold)
    if key not in _FONT_CACHE:
        fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        for name in (("seguisb.ttf", "segoeuib.ttf") if bold else ("segoeui.ttf",)):
            try:
                _FONT_CACHE[key] = ImageFont.truetype(str(fonts / name), size)
                break
            except OSError:
                continue
        else:
            _FONT_CACHE[key] = ImageFont.load_default()
    return _FONT_CACHE[key]


def fmt_seconds(ms) -> str:
    """1234.5 -> '1,2 s' (vírgula decimal, como no resto da interface)."""
    if ms is None:
        return "—"
    return f"{ms / 1000:.1f} s".replace(".", ",") if ms >= 100 else f"{ms:.0f} ms"


def fmt_percent(value) -> str:
    """0.97 ou 97 -> '97%'."""
    if value is None:
        return "—"
    value = float(value)
    return f"{value * 100 if value <= 1 else value:.0f}%"


def draw_metrics_chip(img, title: str, rows: list, margin: int = 14):
    """Cartão branco translúcido no canto superior direito de uma imagem PIL: título + linhas (rótulo, valor)."""
    from PIL import Image, ImageDraw

    title_font, label_font, value_font = _pil_font(15, True), _pil_font(14), _pil_font(15, True)
    line = 25
    probe = ImageDraw.Draw(img)
    label_w = max((probe.textlength(label, font=label_font) for label, _ in rows), default=0)
    value_w = max((probe.textlength(value, font=value_font) for _, value in rows), default=0)
    width = int(max(label_w + 18 + value_w, probe.textlength(title, font=title_font)) + 32)
    height = 40 + line * len(rows) + 8
    x1 = img.width - margin - width
    y1 = margin
    base = img.convert("RGBA")
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.rounded_rectangle((x1, y1, x1 + width, y1 + height), radius=14, fill=(255, 255, 255, 226),
                           outline=(*_rgb(BLUE), 70), width=1)
    draw.text((x1 + 16, y1 + 10), title, font=title_font, fill=(*_rgb(BLUE_DARK), 255))
    for index, (label, value) in enumerate(rows):
        y = y1 + 40 + line * index
        draw.text((x1 + 16, y), label, font=label_font, fill=(*_rgb(MUTED), 255))
        vw = draw.textlength(value, font=value_font)
        draw.text((x1 + width - 16 - vw, y - 1), value, font=value_font, fill=(*_rgb(FG), 255))
    return Image.alpha_composite(base, layer).convert("RGB")


def paint_circle(img, center, radius, fill):
    """Círculo antisserrilhado pintado por cima de img (PIL)."""
    from PIL import Image

    cx, cy = center
    mask = _aa_mask(img.size, (cx - radius, cy - radius, cx + radius, cy + radius), 0, ellipse=True)
    return Image.composite(Image.new("RGB", img.size, _rgb(fill)), img, mask)


def _widgets():
    """Widgets arredondados e antisserrilhados (o Tk só desenha cantos retos e serrilhados).
    Cada um é um Canvas que mostra uma imagem PIL; criados sob demanda, depois da janela."""
    import tkinter as tk
    import tkinter.font as tkfont

    from PIL import ImageTk

    class _ImageCanvas(tk.Canvas):
        def __init__(self, master, **kw):
            bg = kw.pop("outer_bg", None) or master["bg"]
            super().__init__(master, bg=bg, highlightthickness=0, bd=0, **kw)
            self._photo = None

        def _show(self, img):
            self._photo = ImageTk.PhotoImage(img)  # referência viva, senão o Tk mostra vazio
            self.create_image(0, 0, anchor="nw", image=self._photo)

        def _size(self):
            return max(self.winfo_width(), int(self["width"])), max(self.winfo_height(), int(self["height"]))

    class Rounded(_ImageCanvas):
        """Pílula/retângulo arredondado com texto; vira botão quando recebe command."""

        def __init__(self, master, text="", command=None, fill=BLUE, fg="white", font=None, radius=None,
                     height=38, width=None, padx=22, shadow=0, gradient=False, outer_bg=None):
            super().__init__(master, height=height, outer_bg=outer_bg)
            self._text, self._fill, self._fg = text, fill, fg
            self._font = font or (FONT, 11, "bold")
            self._radius, self._shadow, self._gradient = radius, shadow, gradient
            self._command, self._enabled, self._hover = command, True, False
            self._padx, self._fixed_width = padx, width
            self._fit()
            self.bind("<Configure>", lambda _e: self._draw())
            if command is not None:
                self.configure(cursor="hand2")
                self.bind("<Enter>", lambda _e: self._set_hover(True))
                self.bind("<Leave>", lambda _e: self._set_hover(False))
                self.bind("<ButtonRelease-1>", self._click)

        def _fit(self):
            if self._fixed_width is not None:
                self.configure(width=self._fixed_width)
            elif self._padx is not None:
                text_w = max(tkfont.Font(font=self._font).measure(line) for line in self._text.split("\n"))
                self.configure(width=text_w + 2 * self._padx + 2 * self._shadow)
            else:
                self.configure(width=1)  # largura vem do pack(fill="x")

        def set(self, text=None, fill=None, fg=None, enabled=None):
            if text is not None and text != self._text:
                self._text = text
                self._fit()
            if fill is not None:
                self._fill = fill
            if fg is not None:
                self._fg = fg
            if enabled is not None:
                self._enabled = enabled
                if self._command is not None:
                    self.configure(cursor="hand2" if enabled else "")
            self._draw()

        def _set_hover(self, on):
            self._hover = on
            self._draw()

        def _click(self, _event):
            if self._enabled and self._command is not None:
                self._command()

        def _draw(self):
            self.delete("all")
            w, h = self._size()
            fill = self._fill
            if self._hover and self._enabled:
                fill = SOFT if fill.lower() == PANEL else _shade(fill, 0.9)
            box = card_box(w, h, self._shadow)
            bh = box[3] - box[1]
            radius = bh / 2 if self._radius is None else min(self._radius, bh / 2)
            gradient = (fill, _mix(fill, GRAD_END, 0.55) if fill.lower() == BLUE else _shade(fill, 1.12)) \
                if self._gradient and fill.lower() != PANEL else None
            self._show(render_card(w, h, radius, fill, self["bg"], self._shadow, gradient))
            self.create_text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, text=self._text, fill=self._fg,
                             font=self._font, justify="center")

    class Tile(_ImageCanvas):
        """Bloco grande clicável: ícone num círculo, título e subtítulo (pastas e vozes)."""

        def __init__(self, master, title, subtitle="", icon="", command=None, width=200, height=68,
                     selected=False, shadow=8, dim=False, compact=False):
            super().__init__(master, width=width, height=height)
            self._title, self._subtitle, self._icon = title, subtitle, icon
            self._command, self._selected, self._hover, self._shadow = command, selected, False, shadow
            # dim: pasta vazia (tons apagados); compact: ícone e letras menores para caber em 4 colunas.
            self._dim, self._compact = dim, compact
            self.bind("<Configure>", lambda _e: self._draw())
            if command is not None:
                self.configure(cursor="hand2")
                self.bind("<Enter>", lambda _e: self._set_hover(True))
                self.bind("<Leave>", lambda _e: self._set_hover(False))
                self.bind("<ButtonRelease-1>", lambda _e: self._command())

        def set(self, title=None, subtitle=None, selected=None):
            if title is not None:
                self._title = title
            if subtitle is not None:
                self._subtitle = subtitle
            if selected is not None:
                self._selected = selected
            self._draw()

        def _set_hover(self, on):
            self._hover = on
            self._draw()

        def _draw(self):
            self.delete("all")
            w, h = self._size()
            box = card_box(w, h, self._shadow)
            if self._selected:
                start = _shade(BLUE, 0.92) if self._hover else BLUE
                img = render_card(w, h, 20, start, self["bg"], self._shadow, (start, GRAD_END))
                icon_bg, icon_fg, title_fg, sub_fg = _mix(BLUE, "#ffffff", 0.22), "white", "white", "#dbe9ff"
            elif self._dim:
                fill = "#f7faff" if self._hover else "#fafcff"
                img = render_card(w, h, 18, fill, self["bg"], self._shadow, ring=BLUE if self._hover else None)
                icon_bg, icon_fg, title_fg, sub_fg = "#eef3fb", GRAY, MUTED, GRAY
            else:
                fill = "#f7faff" if self._hover else PANEL
                img = render_card(w, h, 20, fill, self["bg"], self._shadow, ring=BLUE if self._hover else None)
                icon_bg, icon_fg, title_fg, sub_fg = SOFT, BLUE, FG, MUTED
            cy = (box[1] + box[3]) / 2
            r = min(13 if self._compact else 18, (box[3] - box[1]) / 2 - 8)
            cx = box[0] + (10 if self._compact else 14) + r
            img = paint_circle(img, (cx, cy), r, icon_bg)
            self._show(img)
            icon_size = (11 if self._compact else 13) - (2 if len(self._icon) > 1 else 0)
            self.create_text(cx, cy, text=self._icon, fill=icon_fg, font=(FONT, icon_size, "bold"))
            tx = cx + r + (8 if self._compact else 12)
            # O título encolhe até caber ("Educação Física" num bloco estreito).
            room = box[2] - tx - 6
            size = 10 if self._compact else 11
            while size > 8 and tkfont.Font(family=FONT, size=size, weight="bold").measure(self._title) > room:
                size -= 1
            title_font = (FONT, size, "bold")
            if self._subtitle:
                gap = 8 if self._compact else 9
                self.create_text(tx, cy - gap, text=self._title, anchor="w", fill=title_fg, font=title_font)
                self.create_text(tx, cy + gap + 2, text=self._subtitle, anchor="w", fill=sub_fg,
                                 font=(FONT, 8 if self._compact else 9))
            else:
                self.create_text(tx, cy, text=self._title, anchor="w", fill=title_fg, font=title_font)

    class RoundPanel(_ImageCanvas):
        """Cartão arredondado (com sombra opcional); os widgets vão em .inner."""

        def __init__(self, master, fill=PANEL, radius=22, pad=14, shadow=0, **kw):
            super().__init__(master, **kw)
            self._fill, self._radius, self._pad, self._shadow = fill, radius, pad, shadow
            self.inner = tk.Frame(self, bg=fill)
            box = card_box(10, 10, shadow)
            self._win = self.create_window(box[0] + pad, box[1] + pad, window=self.inner, anchor="nw")
            self.bind("<Configure>", self._layout)

        def _layout(self, event):
            self.delete("bg")
            self._photo = ImageTk.PhotoImage(
                render_card(event.width, event.height, self._radius, self._fill, self["bg"], self._shadow)
            )
            self.create_image(0, 0, anchor="nw", image=self._photo, tags="bg")
            self.tag_lower("bg")
            box = card_box(event.width, event.height, self._shadow)
            self.coords(self._win, box[0] + self._pad, box[1] + self._pad)
            self.itemconfigure(self._win, width=max(1, box[2] - box[0] - 2 * self._pad),
                               height=max(1, box[3] - box[1] - 2 * self._pad))

    class Header(tk.Canvas):
        """Faixa do topo em gradiente azul: marca, título, estado e um botão à direita."""

        HEIGHT = 76

        def __init__(self, master):
            super().__init__(master, height=self.HEIGHT, bg=GRAD_END, highlightthickness=0, bd=0)
            self._photo = None
            self.status = self._StatusText(self)
            self.button = None  # botão principal (Ligar/Desligar), à direita
            self.mode_button = None  # "Trocar modo", à esquerda do principal
            self.subtitle = "Câmera · leitura · matérias · voz"
            self.bind("<Configure>", self._layout)

        def set_buttons(self, button=None, mode_button=None, subtitle=None):
            """Troca os botões do topo (cada tela mostra os seus) e redesenha."""
            for old in (self.button, self.mode_button):
                if old is not None and old not in (button, mode_button):
                    old.place_forget()
            self.button, self.mode_button = button, mode_button
            if subtitle is not None:
                self.subtitle = subtitle
            if self.winfo_width() > 1:
                self._draw(self.winfo_width(), self.winfo_height())

        class _StatusText:
            """Imita Label.configure(text=, fg=) para o texto de estado desenhado no Canvas."""

            def __init__(self, canvas):
                self.canvas, self.item = canvas, None
                self.text, self.fg = "", "#dbe9ff"

            def configure(self, text=None, fg=None):
                if text is not None:
                    self.text = text
                if fg is not None:
                    self.fg = fg
                if self.item is not None:
                    self.canvas.itemconfigure(self.item, text=self.text, fill=self.fg)

        def _layout(self, event):
            self._draw(event.width, event.height)

        def _draw(self, w, h):
            from PIL import Image

            self.delete("all")
            # Gradiente nos primeiros 60% e cor sólida depois: o botão fica sobre GRAD_END exato.
            ramp_w = max(2, int(w * 0.6))
            img = Image.new("RGB", (w, h), _rgb(GRAD_END))
            img.paste(_fill_image((ramp_w, h), BLUE, (BLUE, GRAD_END), horizontal=True), (0, 0))
            # Marca: quadrado branco arredondado com "T".
            mark = 40
            mx, my = 22, (h - mark) // 2
            mask = _aa_mask((w, h), (mx, my, mx + mark, my + mark), 12)
            img = Image.composite(Image.new("RGB", (w, h), (255, 255, 255)), img, mask)
            self._photo = ImageTk.PhotoImage(img)
            self.create_image(0, 0, anchor="nw", image=self._photo)
            self.create_text(mx + mark / 2, h / 2, text="T", fill=BLUE, font=(FONT, 18, "bold"))
            self.create_text(mx + mark + 14, h / 2 - 9, text="TATUAI OCR", anchor="w", fill="white",
                             font=(FONT, 16, "bold"))
            self.create_text(mx + mark + 14, h / 2 + 13, text=self.subtitle, anchor="w",
                             fill="#dbe9ff", font=(FONT, 9))
            # Da direita para a esquerda: botão principal, "Trocar modo", texto de estado.
            x = w - 22
            self.status.item = None
            for btn in (self.button, self.mode_button):
                if btn is not None:
                    self.create_window(x, h / 2, window=btn, anchor="e")
                    x -= int(btn["width"]) + 12
            if self.button is not None:
                self.status.item = self.create_text(x - 2, h / 2, text=self.status.text, anchor="e",
                                                    fill=self.status.fg, font=(FONT, 10, "bold"))

    class Choice(_ImageCanvas):
        """Cartão grande da tela inicial: ícone num círculo azul, título, descrição e 'Entrar'."""

        def __init__(self, master, title, description, kind, command, width=430, height=340):
            super().__init__(master, width=width, height=height)
            self._title, self._description, self._kind, self._command = title, description, kind, command
            self._hover = False
            self.configure(cursor="hand2")
            self.bind("<Configure>", lambda _e: self._draw())
            self.bind("<Enter>", lambda _e: self._set_hover(True))
            self.bind("<Leave>", lambda _e: self._set_hover(False))
            self.bind("<ButtonRelease-1>", lambda _e: self._command())

        def _set_hover(self, on):
            self._hover = on
            self._draw()

        def _draw(self):
            self.delete("all")
            w, h = self._size()
            shadow = 14
            box = card_box(w, h, shadow)
            img = render_card(w, h, 30, "#f7faff" if self._hover else PANEL, self["bg"], shadow,
                              ring=BLUE if self._hover else None)
            cx, cy, r = (box[0] + box[2]) / 2, box[1] + 92, 56
            img = paint_circle(img, (cx, cy), r + 12, SOFT)
            img = paint_circle(img, (cx, cy), r, BLUE_DARK if self._hover else BLUE)
            img = draw_icon(img, (cx, cy), r * 0.6, self._kind, "#ffffff")
            self._show(img)
            self.create_text(cx, cy + r + 40, text=self._title, fill=FG, font=(FONT, 20, "bold"))
            self.create_text(cx, cy + r + 82, text=self._description, fill=MUTED, font=(FONT, 11),
                             width=w - 2 * shadow - 70, justify="center")
            self.create_text(cx, box[3] - 28, text="Entrar  →", fill=BLUE_DARK if self._hover else BLUE,
                             font=(FONT, 12, "bold"))

    return Rounded, RoundPanel, Tile, Header, Choice


def app_dir() -> Path:
    # No executável, os dados ficam ao lado do .exe (e não dentro do bundle).
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def bundle_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


DATA_DIR = app_dir() / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Sem console, stdout/stderr são None e o logging do uvicorn quebra: vai tudo para arquivo.
if sys.stdout is None or sys.stderr is None:
    _log = open(DATA_DIR / "tatuai.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _log
    sys.stderr = sys.stderr or _log

# Modelos do EasyOCR embutidos no bundle: funciona offline, sem download no primeiro uso.
_models = bundle_dir() / "easyocr_models"
if (_models / "model").is_dir():
    os.environ.setdefault("EASYOCR_MODULE_PATH", str(_models))


def port_in_use() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        return sock.connect_ex((HOST, PORT)) == 0


def server_ready() -> bool:
    try:
        urllib.request.urlopen(f"http://{HOST}:{PORT}/api/health", timeout=2)
        return True
    except Exception:
        return False


COMPARISON_LABELS = {
    "PRIMEIRA": "Primeira leitura.",
    "IGUAL": "Mesmo texto da leitura anterior.",
    "PARECIDO": "Parecido com a leitura anterior.",
    "DIFERENTE": "Texto novo.",
}


def display_verdict(evaluation: dict) -> str:
    # Aqui o motor roda com orçamento de latência de propósito (resposta rápida),
    # então variantes cortadas por tempo não são uma leitura interrompida.
    verdict = evaluation["verdict"]
    codes = {item["code"] for item in evaluation.get("interruptions") or []}
    if verdict == "INTERROMPIDO" and codes <= {"LATENCY_BUDGET_EXCEEDED"}:
        score = evaluation["score"]
        verdict = "LEGIVEL" if score >= 70 else "DUVIDOSO" if score >= 45 else "ILEGIVEL"
    return {"LEGIVEL": "LEGÍVEL", "ILEGIVEL": "ILEGÍVEL", "SEM_TEXTO": "SEM TEXTO"}.get(verdict, verdict)


def beep() -> None:
    try:
        import winsound

        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        pass


KNOWN_CAMERA_APPS = {
    "Microsoft.WindowsCamera": "app Câmera do Windows",
    "MSTeams": "Microsoft Teams",
    "ms-teams": "Microsoft Teams",
    "chrome": "Google Chrome",
    "msedge": "Microsoft Edge",
    "firefox": "Firefox",
    "Zoom": "Zoom",
}


def camera_users() -> list:
    """Apps que o Windows registra como usando a webcam agora (LastUsedTimeStop == 0)."""
    try:
        import winreg
    except ImportError:
        return []
    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"
    names = []

    def scan(path: str) -> None:
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            return
        with key:
            index = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, index)
                except OSError:
                    break
                index += 1
                if sub == "NonPackaged":
                    continue
                try:
                    with winreg.OpenKey(key, sub) as app:
                        stop, _ = winreg.QueryValueEx(app, "LastUsedTimeStop")
                except OSError:
                    continue
                if stop == 0:
                    # Desktop: "C:#Pasta#app.exe"; Store: "Fabricante.App_hash".
                    if "#" in sub:
                        raw = sub.split("#")[-1].removesuffix(".exe")
                    else:
                        raw = sub.split("_")[0]
                    label = next((v for k, v in KNOWN_CAMERA_APPS.items() if raw.startswith(k)), raw)
                    if "tatuai" not in raw.lower() and label not in names:
                        names.append(label)

    scan(base)
    scan(base + r"\NonPackaged")
    return names


def open_any_camera():
    """Primeira câmera que realmente entrega frame (não só abre), em 1280x720."""
    import cv2

    backends = [cv2.CAP_MSMF, cv2.CAP_DSHOW] if sys.platform.startswith("win") else [cv2.CAP_ANY]
    for index in range(3):
        for backend in backends:
            cap = cv2.VideoCapture(index, backend)
            if not cap.isOpened():
                cap.release()
                continue
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            for _ in range(15):
                ok, frame = cap.read()
                if ok and frame is not None:
                    return cap
                time.sleep(0.1)
            cap.release()
    return None


class CameraLoop:
    """Lê a câmera numa thread, decide quando capturar e publica o estado para a UI."""

    def __init__(self, engine, speaker=None) -> None:
        from camera.camera_ocr import CameraOCR
        from camera.legibility import LegibilityGate
        from camera.text_presence import TextPresence

        self.worker = CameraOCR(engine, DATA_DIR / "captures", save_history=True, speaker=speaker)
        self.gate = LegibilityGate()
        detect_fn, detector_name = engine.text_presence_detector()
        self.presence = TextPresence(
            engine.recognizer.backend._get_reader if detect_fn is None else None,
            self.worker.reader_lock,
            pause=self.worker.busy,
            detect_fn=detect_fn,
            detector_name=detector_name,
        )
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        # Estado lido pela UI; trocado por inteiro a cada frame (sem lock).
        self.view = None
        self.phase = ("PROCURANDO CÂMERA...", GRAY)
        self.detail = ""
        self.results: queue.Queue = queue.Queue()
        self.result_at = 0.0

    def start(self) -> None:
        self.presence.start()
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.presence.stop()
        self.thread.join(timeout=5)

    def _loop(self) -> None:
        import cv2

        cap = None
        last_frame_at = 0.0
        next_try = 0.0
        last_capture = 0.0
        captured_streak = None
        was_busy = False
        last_eval = None
        while not self.stop_event.is_set():
            now = time.time()
            if cap is None:
                if now < next_try:
                    time.sleep(0.1)
                    continue
                # Câmera presa em outro app: avisa já, antes da tentativa (que pode demorar).
                users = camera_users()
                if users:
                    self.phase = ("SEM CÂMERA", RED)
                    self.detail = (
                        f"A câmera está sendo usada por: {', '.join(users)}. "
                        "Feche esse programa; o TATUAI conecta sozinho."
                    )
                elif self.phase[1] != RED:
                    # Nas novas tentativas o selo continua em "SEM CÂMERA" em vez de piscar.
                    self.phase = ("PROCURANDO CÂMERA...", GRAY)
                cap = open_any_camera()
                if cap is None:
                    self.view = None
                    self.phase = ("SEM CÂMERA", RED)
                    if not users:
                        self.detail = (
                            "Nenhuma câmera entregou imagem. Conecte a webcam; o TATUAI tenta "
                            "de novo sozinho a cada poucos segundos."
                        )
                    next_try = time.time() + CAMERA_RETRY_S
                    continue
                last_frame_at = time.time()

            ok, frame = cap.read()
            if not ok or frame is None:
                if time.time() - last_frame_at > CAMERA_LOST_S:
                    cap.release()
                    cap = None
                    self.view = None
                    self.phase = ("CÂMERA INTERROMPIDA", RED)
                    self.detail = "A câmera parou de enviar imagem. Tentando reconectar..."
                    next_try = time.time() + 1.0
                else:
                    time.sleep(0.03)
                continue
            last_frame_at = now

            busy = self.worker.busy.is_set()
            if was_busy and not busy:
                evaluation = self.worker.last_evaluation
                if evaluation is not None and evaluation is not last_eval:
                    last_eval = evaluation
                    self.results.put((self.worker.last_text or "", evaluation, self.worker.status))
                else:
                    self.results.put((None, None, self.worker.status))
                self.result_at = time.time()
            was_busy = busy

            check = self.gate.check(frame)
            if check.ok:
                self.presence.feed(frame)
            text_found = check.ok and self.presence.found(self.gate.ok_since)

            # Uma captura por cena: só volta a capturar depois que a cena mudou
            # (o trecho estável atual não é o mesmo da última captura).
            if (
                not busy
                and text_found
                and check.stable_for >= STABLE_SECONDS
                and self.gate.ok_since != captured_streak
                and now - last_capture >= MIN_INTERVAL_S
                and self.worker.submit(frame, check, text_info=self.presence.info(self.gate.ok_since))
            ):
                last_capture = now
                captured_streak = self.gate.ok_since
                busy = True

            flashing = now - self.result_at < RESULT_FLASH_S
            boxes = self.presence.last.boxes if text_found else []
            if busy:
                self.phase = ("LENDO TEXTO...", BLUE)
                self.detail = "Extraindo o texto do quadro capturado."
            elif flashing:
                pass  # a UI mantém o selo do resultado definido em _show_result
            elif text_found:
                self.phase = (f"TEXTO DETECTADO ({self.presence.last.count})", AMBER)
                self.detail = "Segure parado para capturar."
            elif not check.ok:
                self.phase = ("AJUSTE O ENQUADRAMENTO", GRAY)
                self.detail = "Aguardando: " + ", ".join(check.reasons)
            else:
                self.phase = ("PROCURANDO TEXTO...", GRAY)
                self.detail = "Aponte a câmera para um texto."

            view = frame.copy()
            if boxes:
                cv2.polylines(view, boxes, True, (0, 220, 0), max(2, view.shape[1] // 400))
            border = None
            if busy:
                border = (235, 99, 37)
            elif flashing:
                border = (74, 222, 128)
            elif not check.ok:
                border = (38, 38, 220)
            if border:
                h, w = view.shape[:2]
                cv2.rectangle(view, (0, 0), (w - 1, h - 1), border, max(4, w // 160))
            self.view = cv2.cvtColor(cv2.resize(view, (PREVIEW_W, PREVIEW_H)), cv2.COLOR_BGR2RGB)

        if cap is not None:
            cap.release()


class Launcher:
    def __init__(self) -> None:
        import tkinter as tk

        # Sem isso o Windows estica a janela em telas com escala (125%, 150%) e tudo fica borrado.
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

        self.tk = tk
        self.server = None
        self.thread: threading.Thread | None = None
        self.engine = None
        self.camera: CameraLoop | None = None
        self._photo = None
        # Tkinter não é thread-safe: as threads só enfileiram, a UI aplica em _drain.
        self.ui_calls: queue.Queue = queue.Queue()

        self.root = tk.Tk()
        self.root.title("TATUAI OCR")
        self.root.configure(bg=BG)
        self.root.minsize(1060, 600)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        # Fonte do Windows 11 quando existir (mais moderna); senão, a Segoe UI de sempre.
        global FONT
        import tkinter.font as tkfont

        families = set(tkfont.families(self.root))
        FONT = next((f for f in ("Segoe UI Variable Text", "Segoe UI Variable Display", "Segoe UI") if f in families),
                    "Segoe UI")
        Rounded, RoundPanel, Tile, Header, Choice = _widgets()
        self._Tile, self._Rounded = Tile, Rounded

        # Faixa do topo em gradiente azul: marca, nome, estado e o botão Ligar/Desligar (pílula branca).
        header = Header(self.root)
        self.header = header
        self.button = Rounded(header, text="LIGAR", command=self.toggle, fill=PANEL, fg=BLUE,
                              font=(FONT, 12, "bold"), height=44, width=160, outer_bg=GRAD_END)
        # "Trocar modo": volta para a tela de seleção (desliga o modo atual antes).
        self.mode_button = Rounded(header, text="⇄  Trocar modo", command=self.back_to_selection,
                                   fill=_mix(GRAD_END, "#ffffff", 0.18), fg="white", font=(FONT, 10, "bold"),
                                   height=38, padx=16, outer_bg=GRAD_END)
        header.pack(fill="x")
        self.status = header.status
        self.mode = "select"
        self._whisper_dir = None
        self._whisper_started = False  # as legendas foram iniciadas por esta janela (encerrar ao sair)

        # Três telas no mesmo lugar: seleção, visual (câmera) e auditivo (legendas). Só uma aparece por vez.
        self.select_frame = tk.Frame(self.root, bg=BG)
        self.visual = tk.Frame(self.root, bg=BG)
        self.hearing_frame = tk.Frame(self.root, bg=BG)
        self._build_selection(Choice)
        self._build_hearing(RoundPanel, Rounded)

        body = tk.Frame(self.visual, bg=BG)
        body.pack(fill="both", expand=True, padx=22, pady=(20, 0))
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", anchor="n", fill="y")
        # Vídeo num Canvas de tamanho fixo: o quadro chega com os cantos já arredondados (_rounded_frame).
        self.video = tk.Canvas(left, width=PREVIEW_W, height=PREVIEW_H, bg=BG, highlightthickness=0, bd=0)
        self.video.pack(anchor="n")
        self._video_text = None
        self._frame_mask = None
        # Métricas do canto do vídeo (modo visual): últimas 50 leituras desta sessão.
        from collections import deque

        self._lat_hist: deque = deque(maxlen=50)
        self._conf_hist: deque = deque(maxlen=50)
        self._placeholder_base = None

        # Pastas por matéria (captures\Biologia, captures\Química...): blocos grandes que abrem no Explorer.
        folder_head = tk.Frame(left, bg=BG)
        folder_head.pack(fill="x", pady=(18, 4), padx=4)
        tk.Label(folder_head, text="Pastas por matéria", font=(FONT, 12, "bold"), fg=FG, bg=BG).pack(side="left")
        tk.Label(folder_head, text="clique para abrir no Explorer", font=(FONT, 9), fg=MUTED, bg=BG).pack(
            side="left", padx=10, pady=(3, 0)
        )
        self.folder_grid = tk.Frame(left, bg=BG)
        self.folder_grid.pack(fill="x")
        self._folder_state = None

        side = tk.Frame(body, bg=BG)
        side.pack(side="left", fill="both", expand=True, padx=(16, 0))
        self.badge = Rounded(side, text="DESLIGADO", fill=GRAY, fg="white", font=(FONT, 13, "bold"),
                             height=62, radius=22, padx=None, shadow=8, gradient=True)
        self.badge.pack(fill="x")
        self.badge_detail = tk.Label(
            side, font=(FONT, 9), fg=MUTED, bg=BG, wraplength=330, justify="left", anchor="w"
        )
        self.badge_detail.pack(fill="x", pady=(2, 8), padx=12)

        # Canvas não cresce com o conteúdo: o cartão pede altura própria e a caixa de texto ocupa o resto.
        card = RoundPanel(side, fill=PANEL, radius=26, pad=18, shadow=10, width=412, height=470)
        card.pack(fill="both", expand=True)
        inner = card.inner
        tk.Label(inner, text="Último texto extraído", font=(FONT, 12, "bold"), fg=FG, bg=PANEL, anchor="w").pack(fill="x")
        self.result_meta = tk.Label(inner, font=(FONT, 9), fg=MUTED, bg=PANEL, anchor="w", justify="left",
                                    wraplength=330)
        self.result_meta.pack(fill="x")
        text_box = RoundPanel(inner, fill=SOFT, radius=18, pad=12, height=60)
        text_box.pack(fill="both", expand=True, pady=(8, 0))
        self.result_text = tk.Text(
            text_box.inner, font=(FONT, 11), fg=FG, bg=SOFT, relief="flat", wrap="word",
            width=30, height=8, padx=4, pady=2, bd=0, highlightthickness=0,
        )
        self.result_text.pack(fill="both", expand=True)
        self.result_text.configure(state="disabled")

        # Leitura em voz alta com as vozes do Windows (offline): Maria (feminina) / Daniel (masculino).
        from ocr_engine.tts import VOICES, Speaker

        self.speaker = Speaker()
        tk.Label(inner, text="Voz da leitura", font=(FONT, 12, "bold"), fg=FG, bg=PANEL, anchor="w").pack(
            fill="x", pady=(14, 0)
        )
        voice_row = tk.Frame(inner, bg=PANEL)
        voice_row.pack(fill="x", pady=(4, 0))
        voices = {"Maria": ("♀", "Feminina"), "Daniel": ("♂", "Masculino")}
        self.voice_buttons = {}
        for index, name in enumerate(VOICES):
            # Blocos grandes, metade do cartão cada; o escolhido fica em gradiente azul.
            icon, kind = voices[name]
            btn = Tile(voice_row, title=name, subtitle=kind, icon=icon,
                       command=lambda n=name: self._voice_changed(n), width=172, height=76, shadow=6)
            btn.pack(side="left", padx=(0 if index == 0 else 12, 0))
            self.voice_buttons[name] = btn
        self._paint_voices()
        self.voice_status = tk.Label(
            inner, font=(FONT, 9), fg=MUTED, bg=PANEL, anchor="w", justify="left", wraplength=330
        )
        self.voice_status.pack(fill="x", pady=(4, 0))

        footer = tk.Frame(self.visual, bg=BG)
        footer.pack(fill="x", padx=26, pady=(10, 14))

        def footer_link(text, action, side_, padx=(0, 0)):
            label = tk.Label(footer, text=text, font=(FONT, 9, "bold"), fg=BLUE, bg=BG, cursor="hand2")
            label.pack(side=side_, padx=padx)
            label.bind("<Button-1>", lambda _e: action())
            label.bind("<Enter>", lambda _e: label.configure(fg=BLUE_DARK, font=(FONT, 9, "bold", "underline")))
            label.bind("<Leave>", lambda _e: label.configure(fg=BLUE, font=(FONT, 9, "bold")))

        footer_link("↗  Interface web e histórico", lambda: webbrowser.open(URL), "left")
        footer_link("Abrir pasta de capturas", self.open_captures, "right")

        self.paint(False)
        self.show_off()
        self.set_result_text("Nenhuma leitura ainda.")

    # ---------- telas: seleção de modo e modo auditivo ----------

    def _build_selection(self, Choice) -> None:
        tk = self.tk
        frame = self.select_frame
        tk.Label(frame, text="Como você quer usar o TATUAI?", font=(FONT, 24, "bold"), fg=FG, bg=BG).pack(
            pady=(54, 4)
        )
        tk.Label(frame, text="Escolha o modo de acessibilidade. Dá para trocar depois pelo botão “Trocar modo”.",
                 font=(FONT, 11), fg=MUTED, bg=BG).pack()
        row = tk.Frame(frame, bg=BG)
        row.pack(pady=(34, 0))
        Choice(row, "Deficiente visual",
               "A câmera lê o texto, separa por matéria e lê em voz alta (Maria ou Daniel).",
               "eye", lambda: self.choose("visual")).pack(side="left", padx=14)
        Choice(row, "Deficiente auditivo",
               "Legendas das aulas em tempo real, com o Tatu_Whisper dentro do EduTrack.",
               "waves", lambda: self.choose("hearing")).pack(side="left", padx=14)

    def _build_hearing(self, RoundPanel, Rounded) -> None:
        tk = self.tk
        card = RoundPanel(self.hearing_frame, fill=PANEL, radius=28, pad=26, shadow=12, width=900, height=640)
        card.pack(pady=(30, 0))
        inner = card.inner
        tk.Label(inner, text="Legendas ao vivo", font=(FONT, 22, "bold"), fg=FG, bg=PANEL, anchor="w").pack(fill="x")
        tk.Label(inner, text="O Tatu_Whisper transcreve a aula pelo microfone e mostra as legendas numa barra lateral "
                             "do EduTrack, no navegador. Fechar o TATUAI encerra as legendas.",
                 font=(FONT, 10), fg=MUTED, bg=PANEL, anchor="w", justify="left", wraplength=500).pack(fill="x")
        self.hearing_status = tk.Label(inner, font=(FONT, 13, "bold"), fg=BLUE_DARK, bg=PANEL, anchor="w",
                                       justify="left", wraplength=500)
        # Canto superior direito: métricas das legendas (do /api/v1/whisper/metrics, a cada 2 s).
        panel = RoundPanel(inner, fill=SOFT, radius=18, pad=14, width=300, height=200)
        panel.place(relx=1.0, x=0, y=0, anchor="ne")
        tk.Label(panel.inner, text="Métricas das legendas", font=(FONT, 10, "bold"), fg=BLUE_DARK, bg=SOFT,
                 anchor="w").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        self.hearing_metric_values = {}
        for row, name in enumerate(("Latência (última)", "Latência mediana", "Confiança da revisão", "Trechos",
                                    "Trechos incertos"), 1):
            tk.Label(panel.inner, text=name, font=(FONT, 9), fg=MUTED, bg=SOFT, anchor="w").grid(
                row=row, column=0, sticky="w")
            value = tk.Label(panel.inner, text="—", font=(FONT, 10, "bold"), fg=FG, bg=SOFT, anchor="e")
            value.grid(row=row, column=1, sticky="e", padx=(12, 0))
            self.hearing_metric_values[name] = value
        panel.inner.grid_columnconfigure(1, weight=1)
        self._metrics_busy = False
        self.hearing_status.pack(fill="x", pady=(18, 8))
        self.hearing_checks = tk.Frame(inner, bg=PANEL)
        self.hearing_checks.pack(fill="x")
        buttons = tk.Frame(inner, bg=PANEL)
        buttons.pack(side="bottom", fill="x")
        self.hearing_open = Rounded(buttons, text="Abrir legendas no navegador", command=self._open_captions,
                                    font=(FONT, 11, "bold"), height=46, padx=22, shadow=6, gradient=True)
        self.hearing_retry = Rounded(buttons, text="Verificar de novo", command=self._hearing_flow, fill=SOFT,
                                     fg=BLUE_DARK, font=(FONT, 11, "bold"), height=46, padx=22)
        self.hearing_stop = Rounded(buttons, text="Encerrar legendas", command=self._stop_captions, fill=SOFT,
                                    fg=RED, font=(FONT, 11, "bold"), height=46, padx=22)
        self._hearing_buttons(())

    def _refresh_hearing_metrics(self) -> None:
        """No modo auditivo, busca as métricas do Tatu_Whisper a cada 2 s (numa thread: a UI não espera a rede)."""
        if self.mode == "hearing" and not self._metrics_busy:
            self._metrics_busy = True

            def fetch():
                import json

                data = None
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8000/api/v1/whisper/metrics", timeout=1.5) as r:
                        data = json.loads(r.read().decode("utf-8"))
                except Exception:
                    pass
                self.ui_calls.put(lambda: self._apply_hearing_metrics(data))

            threading.Thread(target=fetch, daemon=True).start()
        self.root.after(2000, self._refresh_hearing_metrics)

    def _apply_hearing_metrics(self, data) -> None:
        self._metrics_busy = False
        values = self.hearing_metric_values
        if not data:
            for label in values.values():
                label.configure(text="—")
            return
        segments, uncertain = int(data.get("segments") or 0), int(data.get("uncertain") or 0)
        values["Latência (última)"].configure(text=fmt_seconds(data.get("last_stt_ms")))
        values["Latência mediana"].configure(text=fmt_seconds((data.get("stt_ms") or {}).get("p50")))
        values["Confiança da revisão"].configure(text=fmt_percent(data.get("confidence_mean")))
        values["Trechos"].configure(text=str(segments))
        values["Trechos incertos"].configure(text=f"{round(100 * uncertain / segments)}%" if segments else "—")

    def _hearing_buttons(self, names) -> None:
        for name in ("open", "retry", "stop"):
            getattr(self, f"hearing_{name}").pack_forget()
        for name in names:
            getattr(self, f"hearing_{name}").pack(side="left", padx=(0, 12))

    def _show_checks(self, checks) -> None:
        tk = self.tk
        for child in self.hearing_checks.winfo_children():
            child.destroy()
        for check in checks:
            row = tk.Frame(self.hearing_checks, bg=PANEL)
            row.pack(fill="x", pady=3)
            mark, color = ("✓", GREEN) if check.ok else (("!", AMBER) if not check.blocker else ("✕", RED))
            tk.Label(row, text=mark, font=(FONT, 13, "bold"), fg=color, bg=PANEL, width=2).pack(side="left", anchor="n")
            text = tk.Frame(row, bg=PANEL)
            text.pack(side="left", fill="x", expand=True)
            tk.Label(text, text=check.name, font=(FONT, 10, "bold"), fg=FG, bg=PANEL, anchor="w").pack(fill="x")
            tk.Label(text, text=check.detail, font=(FONT, 9), fg=MUTED, bg=PANEL, anchor="w", justify="left",
                     wraplength=780).pack(fill="x")

    def show_mode(self, mode: str) -> None:
        self.mode = mode
        for frame in (self.select_frame, self.visual, self.hearing_frame):
            frame.pack_forget()
        if mode == "visual":
            self.visual.pack(fill="both", expand=True)
            self.header.set_buttons(self.button, self.mode_button, "Modo visual · câmera · matérias · voz")
        elif mode == "hearing":
            self.hearing_frame.pack(fill="both", expand=True)
            self.header.set_buttons(None, self.mode_button, "Modo auditivo · legendas ao vivo")
        else:
            self.select_frame.pack(fill="both", expand=True)
            self.header.set_buttons(None, None, "Câmera · leitura · matérias · voz · legendas")

    def choose(self, mode: str) -> None:
        if mode == "visual":
            import hearing_mode

            # Mesma porta 8000: com as legendas ligadas, o modo visual não sobe.
            if hearing_mode.whisper_running() or hearing_mode.edutrack_running():
                from tkinter import messagebox

                if not messagebox.askyesno(
                    "TATUAI OCR",
                    "As legendas (modo auditivo) estão ligadas e usam a mesma porta do modo visual.\n\n"
                    "Encerrar as legendas e abrir a câmera?",
                    parent=self.root,
                ):
                    return
                self.show_mode("visual")
                self.badge.set(text="ENCERRANDO LEGENDAS...", fill=BLUE)
                self.badge_detail.configure(text="Liberando a porta 8000 para a câmera.")

                def stop_then_start():
                    whisper = self._whisper_dir or hearing_mode.find_whisper_dir()
                    if whisper:
                        hearing_mode.stop(whisper)
                    self._whisper_started = False
                    for _ in range(40):
                        if not port_in_use():
                            break
                        time.sleep(0.25)
                    self.ui_calls.put(self.start)

                threading.Thread(target=stop_then_start, daemon=True).start()
                return
            self.show_mode("visual")
            self.start()
        else:
            self.show_mode("hearing")
            self._hearing_flow()

    def back_to_selection(self) -> None:
        if self.mode == "visual" and self.server is not None:
            self.paint(True, busy="Desligando...")

            def stop_then_select():
                self._shutdown()
                self.ui_calls.put(lambda: (self.paint(False), self.show_off(), self.show_mode("select")))

            threading.Thread(target=stop_then_select, daemon=True).start()
            return
        self.show_mode("select")

    def _hearing_flow(self) -> None:
        """Confere o que falta; se nada bloquear, inicia o Tatu_Whisper (desligando a câmera antes)."""
        self.hearing_status.configure(text="Verificando o que é preciso neste computador...", fg=BLUE_DARK)
        self.hearing_retry.set(text="Verificar de novo")
        self._hearing_buttons(())
        self._show_checks([])

        def work():
            import hearing_mode

            if self.server is not None:  # modo visual ligado: libera a porta 8000
                self._shutdown()
                self.ui_calls.put(lambda: (self.paint(False), self.show_off()))
            checks = hearing_mode.check_requirements()
            self._whisper_dir = hearing_mode.find_whisper_dir()
            missing = hearing_mode.blockers(checks)
            self.ui_calls.put(lambda: self._show_checks(checks))
            if missing:
                self.ui_calls.put(lambda: (
                    self.hearing_status.configure(
                        text=f"Falta preparar {len(missing)} item(ns) neste computador antes de abrir as legendas:",
                        fg=RED),
                    self._hearing_buttons(("retry",)),
                ))
                return
            if hearing_mode.whisper_running():
                self.ui_calls.put(self._hearing_ready)
                return
            if port_in_use():
                self.ui_calls.put(lambda: (
                    self.hearing_status.configure(
                        text=f"A porta {PORT} está ocupada por outro programa. Feche-o e verifique de novo.", fg=RED),
                    self._hearing_buttons(("retry",)),
                ))
                return
            self.ui_calls.put(lambda: self.hearing_status.configure(
                text="Iniciando o EduTrack e as legendas... Na primeira vez pode levar alguns minutos.", fg=BLUE_DARK))
            ok, message = hearing_mode.start(self._whisper_dir)
            if ok:
                self._whisper_started = True
                self.ui_calls.put(self._hearing_ready)
            else:
                self.ui_calls.put(lambda: (
                    self.hearing_status.configure(text=f"Não foi possível abrir as legendas: {message}", fg=RED),
                    self._hearing_buttons(("retry",)),
                ))

        threading.Thread(target=work, daemon=True).start()

    def _hearing_ready(self) -> None:
        self.hearing_status.configure(text="✓ Legendas abertas no navegador (barra lateral do EduTrack).", fg=GREEN)
        self._hearing_buttons(("open", "stop"))

    def _open_captions(self) -> None:
        import hearing_mode

        webbrowser.open(hearing_mode.CAPTIONS_URL)

    def _stop_captions(self) -> None:
        import hearing_mode

        self.hearing_status.configure(text="Encerrando as legendas...", fg=BLUE_DARK)
        self._hearing_buttons(())

        def work():
            whisper = self._whisper_dir or hearing_mode.find_whisper_dir()
            if whisper:
                hearing_mode.stop(whisper)
            self._whisper_started = False
            self.ui_calls.put(lambda: (
                self.hearing_status.configure(text="Legendas encerradas.", fg=MUTED),
                self.hearing_retry.set(text="Abrir as legendas de novo"),
                self._hearing_buttons(("retry",)),
            ))

        threading.Thread(target=work, daemon=True).start()

    def open_captures(self, subject: str | None = None) -> None:
        folder = DATA_DIR / "captures"
        if subject:
            folder = folder / subject
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    # Sigla no círculo de cada pasta (Física e Filosofia não podem ficar as duas com "F").
    SUBJECT_ICONS = {
        "Biologia": "Bi", "Química": "Qu", "Física": "Fí", "Matemática": "Ma", "História": "Hi",
        "Geografia": "Ge", "Português": "Po", "Filosofia": "Fi", "Sociologia": "So", "Artes": "Ar",
        "Educação Física": "EF", "Inglês": "In", "Outros": "•••",
    }

    def _subject_folders(self) -> tuple:
        """(total, [(matéria, nº de leituras)]) de TODAS as matérias, mesmo as ainda vazias."""
        from ocr_engine.subjects import SUBJECTS

        root = DATA_DIR / "captures"
        counts = []
        for name in SUBJECTS:
            folder = root / name
            counts.append((name, sum(1 for _ in folder.glob("*.txt")) if folder.is_dir() else 0))
        # "Todas" também conta as capturas antigas, soltas na raiz (de antes da separação por matéria).
        loose = sum(1 for _ in root.glob("*.txt")) if root.is_dir() else 0
        return loose + sum(n for _, n in counts), tuple(counts)

    def _refresh_folders(self) -> None:
        # Reconta a cada 3 s; só redesenha quando um número muda.
        self._render_folders()
        self.root.after(3000, self._refresh_folders)

    def _render_folders(self) -> None:
        try:
            state = self._subject_folders()
        except OSError:
            state = self._folder_state
        if state != self._folder_state and state is not None:
            self._folder_state = state
            for child in self.folder_grid.winfo_children():
                child.destroy()
            total, counts = state
            columns = 4
            gap = 2  # a sombra de cada bloco já dá o espaçamento
            width = (PREVIEW_W - (columns - 1) * gap) // columns
            tiles = [("Todas", f"{total} leitura{'s' if total != 1 else ''}", "▦", None, True, False)] + [
                (name, f"{n} leitura{'s' if n != 1 else ''}" if n else "vazia", self.SUBJECT_ICONS.get(name, name[0]),
                 name, False, n == 0)
                for name, n in counts
            ]
            for index, (title, subtitle, icon, subject, selected, dim) in enumerate(tiles):
                tile = self._Tile(self.folder_grid, title=title, subtitle=subtitle, icon=icon, selected=selected,
                                  dim=dim, compact=True, shadow=6,
                                  command=lambda s=subject: self.open_captures(s), width=width, height=58)
                tile.grid(row=index // columns, column=index % columns, padx=(0 if index % columns == 0 else gap, 0),
                          pady=(0, 1), sticky="w")

    def _voice_changed(self, name: str) -> None:
        self.speaker.voice = name
        self._paint_voices()

    def _paint_voices(self) -> None:
        for name, btn in self.voice_buttons.items():
            btn.set(selected=name == self.speaker.voice)

    def _refresh_voice(self) -> None:
        # Vozes do Windows: nada de chave; só avisa enquanto confere e se a voz escolhida faltar.
        speaker = self.speaker
        status = speaker.status
        if speaker.installed is None:
            text, color = "Verificando as vozes do Windows...", MUTED
        elif not speaker.available():
            text, color = status or f"A voz {speaker.voice} não está instalada neste Windows.", WARN_TEXT
        else:
            text = status or "Leitura em voz alta pronta (voz do Windows, offline)."
            color = MUTED if text.startswith(("Leitura", "Gerando", "Falando")) else ERROR_TEXT
        self.voice_status.configure(text=text, fg=color)
        self.root.after(300, self._refresh_voice)

    # ---------- aparência ----------

    def paint(self, on: bool, busy: str = "") -> None:
        if busy:
            self.button.set(text=busy, fill="#cfe0fb", fg=BLUE_DARK, enabled=False)
            return
        self.button.set(text="DESLIGAR" if on else "LIGAR", fill=PANEL, fg=RED if on else BLUE, enabled=True)
        self.status.configure(text="● Ligado" if on else "Desligado", fg="white" if on else "#dbe9ff")

    def _video_message(self, text: str) -> None:
        """Placeholder arredondado no lugar do vídeo (câmera desligada ou sem imagem)."""
        from PIL import ImageTk

        self.video.delete("all")
        if self._placeholder_base is None:
            # Fundo em degradê azul-claro → branco, com um círculo de "lente" no centro.
            img = render_card(PREVIEW_W, PREVIEW_H, 26, SOFT, BG, 0, (SOFT, "#f8fbff"))
            img = paint_circle(img, (PREVIEW_W // 2, PREVIEW_H // 2 - 18), 34, "#d6e6fd")
            img = paint_circle(img, (PREVIEW_W // 2, PREVIEW_H // 2 - 18), 22, PANEL)
            img = paint_circle(img, (PREVIEW_W // 2, PREVIEW_H // 2 - 18), 11, BLUE)
            self._placeholder_base = img
        self._placeholder_img = ImageTk.PhotoImage(self._with_metrics(self._placeholder_base))
        self.video.create_image(0, 0, anchor="nw", image=self._placeholder_img)
        self.video.create_text(PREVIEW_W / 2, PREVIEW_H / 2 + 38, text=text, font=(FONT, 12, "bold"), fill=MUTED)
        self._video_text = text

    def _rounded_frame(self, frame):
        """Quadro RGB da câmera com cantos arredondados (máscara suavizada, calculada uma vez)."""
        from PIL import Image, ImageDraw

        if self._frame_mask is None:
            scale = 4  # desenha grande e reduz: borda sem serrilhado
            big = Image.new("L", (PREVIEW_W * scale, PREVIEW_H * scale), 0)
            ImageDraw.Draw(big).rounded_rectangle(
                (0, 0, PREVIEW_W * scale - 1, PREVIEW_H * scale - 1), radius=24 * scale, fill=255
            )
            self._frame_mask = big.resize((PREVIEW_W, PREVIEW_H), Image.LANCZOS)
            self._frame_bg = Image.new("RGB", (PREVIEW_W, PREVIEW_H), BG)
        return Image.composite(Image.fromarray(frame), self._frame_bg, self._frame_mask)

    def _visual_metrics_rows(self) -> list:
        lat, conf = self._lat_hist, self._conf_hist
        return [
            ("Latência (última)", fmt_seconds(lat[-1] if lat else None)),
            ("Latência média", fmt_seconds(sum(lat) / len(lat) if lat else None)),
            ("Precisão estimada", fmt_percent(conf[-1] if conf else None)),
            ("Leituras", str(len(lat))),
        ]

    def _with_metrics(self, img):
        """Cartão de métricas no canto superior direito do vídeo (ou do quadro de câmera desligada)."""
        return draw_metrics_chip(img, "Métricas da leitura", self._visual_metrics_rows())

    def _record_metrics(self, evaluation: dict, has_text: bool) -> None:
        latency = evaluation.get("latency_ms")
        if latency is not None:
            self._lat_hist.append(float(latency))
        # Confiança do motor de OCR (0-100): estimativa de acerto; só faz sentido quando algo foi lido.
        confidence = (evaluation.get("text") or {}).get("engine_confidence")
        if has_text and confidence is not None:
            self._conf_hist.append(float(confidence))

    def show_off(self) -> None:
        self._photo = None
        self._video_message("Câmera desligada")
        self.badge.set(text="DESLIGADO", fill=GRAY)
        self.badge_detail.configure(text="Pressione LIGAR para iniciar.")

    def set_result_text(self, text: str) -> None:
        self.result_text.configure(state="normal")
        self.result_text.delete("1.0", "end")
        self.result_text.insert("1.0", text)
        self.result_text.configure(state="disabled")

    def _show_result(self, text, evaluation, status) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        if evaluation is None:
            self.badge.set(text="FALHA NA LEITURA", fill=RED)
            self.badge_detail.configure(text=status)
            return
        self._record_metrics(evaluation, bool(text.strip()))
        if not text.strip():
            self.badge.set(text="NENHUM TEXTO LIDO", fill=AMBER)
            self.badge_detail.configure(text="O quadro tinha texto, mas nada foi reconhecido. Aproxime ou melhore a luz.")
            self.result_meta.configure(text=f"{stamp} · {display_verdict(evaluation)}")
            self.set_result_text("(nenhum texto reconhecido)")
            return
        beep()
        chars = len(text)
        comparison = COMPARISON_LABELS.get(evaluation["comparison"]["status"], "")
        warnings = " ".join(evaluation.get("reasons") or [])
        self.badge.set(text="✓ TEXTO EXTRAÍDO", fill=GREEN)
        self.badge_detail.configure(text=f"{comparison} {warnings}".strip())
        subject = (evaluation.get("subject") or {}).get("subject", "Outros")
        self.result_meta.configure(
            text=f"{stamp} · Matéria: {subject} · {display_verdict(evaluation)} · nota {evaluation['score']:.0f} · {chars} caracteres"
        )
        preview = text if chars <= TEXT_PREVIEW_CHARS else text[:TEXT_PREVIEW_CHARS].rstrip() + "…"
        self.set_result_text(preview)

    def _refresh(self) -> None:
        cam = self.camera
        if cam is not None:
            frame = cam.view
            if frame is not None:
                from PIL import ImageTk

                photo = ImageTk.PhotoImage(self._with_metrics(self._rounded_frame(frame)))
                if self._video_text is not None or self._photo is None:
                    self.video.delete("all")
                    self._video_text = None
                    self._video_item = self.video.create_image(0, 0, anchor="nw", image=photo)
                else:
                    self.video.itemconfigure(self._video_item, image=photo)
                self._photo = photo  # referência viva, senão o Tk mostra imagem vazia
            elif self._video_text != "Sem imagem da câmera":
                self._photo = None
                self._video_message("Sem imagem da câmera")
            while not cam.results.empty():
                self._show_result(*cam.results.get_nowait())
            if time.time() - cam.result_at >= RESULT_FLASH_S or cam.worker.busy.is_set():
                label, color = cam.phase
                self.badge.set(text=label, fill=color)
                self.badge_detail.configure(text=cam.detail)
        self.root.after(40, self._refresh)

    # ---------- ligar / desligar ----------

    def toggle(self) -> None:
        if self.server is None:
            self.start()
        else:
            self.stop()

    def start(self) -> None:
        if port_in_use():
            # Já existe outra janela ligada: não sobe um segundo servidor.
            self.status.configure(text=f"Porta {PORT} já em uso — o TATUAI já está aberto?", fg="#ffe08a")
            return
        self.paint(False, busy="Ligando...")
        self.status.configure(text="Carregando o motor OCR...", fg="white")
        self.badge.set(text="CARREGANDO...", fill=BLUE)
        self.badge_detail.configure(text="Preparando o motor OCR e a câmera.")
        threading.Thread(target=self._start_worker, daemon=True).start()

    def _start_worker(self) -> None:
        try:
            import ocr_engine.history as history

            history.HISTORY_PATH = DATA_DIR / "history.jsonl"

            import uvicorn
            from web.api import app

            config = uvicorn.Config(app, host=HOST, port=PORT, log_level="info")
            self.server = uvicorn.Server(config)
            self.thread = threading.Thread(target=self.server.run, daemon=True)
            self.thread.start()

            if self.engine is None:
                from ocr_engine.core.config import EngineConfig
                from ocr_engine.engine import OCREngine

                self.engine = OCREngine(EngineConfig(strategy_mode="balanced", enable_cache=False))
                loaded = self.engine.warmup()  # carrega o motor principal agora (LENS NEXT ou EasyOCR)
                print(f"Motor principal carregado: {loaded}", file=sys.stderr)

            for _ in range(240):
                if server_ready():
                    break
                if not self.thread.is_alive():
                    raise RuntimeError("o servidor encerrou ao iniciar")
                time.sleep(0.25)
            else:
                raise RuntimeError("tempo esgotado ao iniciar o servidor")

            self.camera = CameraLoop(self.engine, self.speaker)
            self.camera.start()
        except Exception as exc:
            print(f"Falha ao ligar: {exc!r}", file=sys.stderr)
            if self.server is not None:
                self.server.should_exit = True
            self.server = None
            self.ui_calls.put(self._failed)
            return
        self.ui_calls.put(lambda: self.paint(True))

    def _failed(self) -> None:
        self.paint(False)
        self.show_off()
        self.status.configure(text="Falha ao ligar — veja data\\tatuai.log", fg="#ffd1d1")

    def stop(self) -> None:
        self.paint(True, busy="Desligando...")
        threading.Thread(target=self._stop_worker, daemon=True).start()

    def _stop_worker(self) -> None:
        self._shutdown()
        self.ui_calls.put(lambda: (self.paint(False), self.show_off()))

    def _shutdown(self) -> None:
        camera, self.camera = self.camera, None
        if camera is not None:
            camera.stop()
        if self.server is not None:
            self.server.should_exit = True
        if self.thread is not None:
            self.thread.join(timeout=15)
        self.server = None
        self.thread = None

    def _drain(self) -> None:
        while not self.ui_calls.empty():
            self.ui_calls.get_nowait()()
        self.root.after(100, self._drain)

    def quit(self) -> None:
        self._shutdown()
        self.speaker.close()
        if self._whisper_started and self._whisper_dir is not None:
            import hearing_mode

            hearing_mode.stop(self._whisper_dir, timeout=20)  # só o que esta janela iniciou
        self.root.destroy()

    def _fit_window(self) -> None:
        """Todas as telas com o tamanho da maior (a do modo visual): trocar de modo não faz a janela pular."""
        self._render_folders()  # as pastas ocupam altura: precisam existir antes de medir
        self.visual.pack(fill="both", expand=True)
        self.root.update_idletasks()
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        self.visual.pack_forget()
        self.root.minsize(w, h)
        self.root.geometry(f"{w}x{h}")

    def run(self, mode: str | None = None) -> None:
        # Abre na tela de seleção de modo; o modo visual liga a câmera sozinho quando escolhido.
        # --modo visual|auditivo pula a seleção (atalhos e teste automático).
        self._fit_window()
        self.show_mode("select")
        if mode in ("visual", "hearing"):
            self.root.after(300, lambda: self.choose(mode))
        self.root.after(100, self._drain)
        self.root.after(40, self._refresh)
        self.root.after(50, self._refresh_voice)
        self.root.after(60, self._refresh_folders)
        self.root.after(500, self._refresh_hearing_metrics)
        self.root.mainloop()


def requested_mode(argv: list) -> str | None:
    """`--modo visual` / `--modo auditivo` (também `--modo=...`)."""
    names = {"visual": "visual", "auditivo": "hearing", "hearing": "hearing"}
    for index, arg in enumerate(argv):
        if arg.startswith("--modo="):
            return names.get(arg.split("=", 1)[1].lower())
        if arg == "--modo" and index + 1 < len(argv):
            return names.get(argv[index + 1].lower())
    return None


if __name__ == "__main__":
    Launcher().run(requested_mode(sys.argv[1:]))
