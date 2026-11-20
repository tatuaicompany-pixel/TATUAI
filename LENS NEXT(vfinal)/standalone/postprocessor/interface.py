"""Interface gráfica (tkinter) do TATUAI LENS PostProcessor.

Usa o MESMO módulo do LENS NEXT (`lens_next.postprocess.llm`): não há segundo motor de OCR nem lógica duplicada.
O texto colado ou carregado é tratado como transcrição de OCR; o original nunca é alterado na tela da esquerda.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

from lens_next.postprocess.llm import (
    PREFERRED_MODELS,
    RULE_LABELS,
    ConfigError,
    GroqClient,
    GroqConfig,
    GroqError,
    GroqTextPostProcessor,
    PostProcessResult,
)
from lens_next.postprocess.llm.secret_store import (
    SecretStoreError,
    default_secret_path,
    delete_api_key,
    dpapi_available,
    save_api_key,
)

from . import APP_TITLE, APP_VERSION

# Identidade visual do TATU'AI (tokens de frontend/assets/css/app.css)
C = {
    "bg": "#F6F8FB", "surface": "#FFFFFF", "surface2": "#FAFBFD", "primary": "#1677E8", "primary_hover": "#0F68D2",
    "primary_soft": "#EAF3FF", "text": "#152238", "text2": "#65758B", "border": "#E1E8F0",
    "success": "#15966A", "success_soft": "#E7F5EF", "success_ink": "#0D7552",
    "warning": "#D99A28", "warning_soft": "#FDF4E2", "warning_ink": "#8A5A00",
    "danger": "#D94A4A", "danger_soft": "#FCEDED", "danger_ink": "#B23434", "muted": "#A7B3C2",
}
FONT = "Segoe UI"
MAX_FILE_BYTES = 5 * 1024 * 1024
LANGUAGES = [("pt", "Português"), ("en", "Inglês"), ("es", "Espanhol"), ("fr", "Francês"), ("de", "Alemão"),
             ("it", "Italiano")]
MODES = [("auto", "Automático (recomendado)"), ("selective", "Seletivo — só trechos suspeitos"),
         ("contextual", "Contextual — texto completo")]
STATUS_TEXT = {
    "applied": ("Correções aplicadas", "success"), "no_changes": ("Revisado: nenhum erro encontrado", "success"),
    "all_rejected": ("Propostas rejeitadas pelo validador — original mantido", "warning"),
    "partial": ("Revisão parcial", "warning"), "unavailable": ("Groq indisponível — original mantido", "danger"),
    "not_needed": ("Nada a revisar (análise local)", "success"), "disabled": ("Correção inteligente desativada", "muted"),
    "not_configured": ("Chave não configurada — original mantido", "warning"),
}
EDIT_CLASSES = {"visual_confusion": "confusão visual", "diacritic_only": "acentuação", "whitespace_only": "espaçamento",
                "minor_edit": "edição mínima", "case_only": "maiúsculas"}


def asset_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2] / "frontend" / "assets" / "brand"))
    candidate = base / "assets" / name
    return candidate if candidate.exists() else base / name


def char_index(offset: int) -> str:
    return f"1.0 + {offset} chars"


class PostProcessorWindow:
    def __init__(self, root: tk.Tk, *, config_loader: Callable[[], GroqConfig] = GroqConfig.from_env,
                 transport: Any = None):
        self.root = root
        self._loader = config_loader
        self._transport = transport
        self.config: GroqConfig | None = None
        self.result: PostProcessResult | None = None
        self.busy = False
        self.lang_var = tk.StringVar(value="Português")
        self.mode_var = tk.StringVar(value=MODES[0][1])
        self.model_var = tk.StringVar(value=PREFERRED_MODELS[0])
        self.enabled_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="Cole ou abra o texto produzido pelo OCR.")
        self.api_var = tk.StringVar()
        self._style()
        self._build()
        self.refresh_config()
        self._bind_keys()

    # ------------------------------------------------------------------------------- aparência
    def _style(self) -> None:
        root = self.root
        root.title(APP_TITLE)
        scale = max(1.0, root.winfo_fpixels("1i") / 96.0)  # tamanho inicial proporcional à escala da tela
        width = min(int(1280 * scale), int(root.winfo_screenwidth() * 0.94))
        height = min(int(860 * scale), int(root.winfo_screenheight() * 0.88))
        root.geometry(f"{width}x{height}+{max(0, (root.winfo_screenwidth() - width) // 2)}+10")
        root.minsize(min(width, int(900 * scale)), min(height, int(600 * scale)))
        root.configure(bg=C["bg"])
        try:
            icon = asset_path("tatuai-symbol-64.png")
            self._icon = tk.PhotoImage(file=str(icon))
            root.iconphoto(True, self._icon)
        except (tk.TclError, OSError):
            self._icon = None
        style = ttk.Style(root)
        style.theme_use("clam")
        base = (FONT, 10)
        style.configure(".", background=C["bg"], foreground=C["text"], font=base, bordercolor=C["border"],
                        focuscolor=C["primary"])
        style.configure("TFrame", background=C["bg"])
        style.configure("Card.TFrame", background=C["surface"], relief="solid", borderwidth=1)
        style.configure("Header.TFrame", background=C["surface"])
        style.configure("TLabel", background=C["bg"], foreground=C["text"])
        style.configure("Card.TLabel", background=C["surface"])
        style.configure("Title.TLabel", background=C["surface"], font=(FONT, 16, "bold"))
        style.configure("Sub.TLabel", background=C["surface"], foreground=C["text2"], font=(FONT, 10))
        style.configure("Section.TLabel", background=C["surface"], foreground=C["text2"], font=(FONT, 9, "bold"))
        style.configure("Muted.TLabel", background=C["bg"], foreground=C["text2"])
        style.configure("TButton", padding=(12, 6), background=C["surface"], foreground=C["text"],
                        bordercolor=C["border"], lightcolor=C["surface"], darkcolor=C["surface"])
        style.map("TButton", background=[("active", C["primary_soft"]), ("disabled", C["bg"])],
                  foreground=[("disabled", C["muted"])])
        style.configure("Primary.TButton", background=C["primary"], foreground="#FFFFFF", bordercolor=C["primary"],
                        lightcolor=C["primary"], darkcolor=C["primary"], font=(FONT, 10, "bold"))
        style.map("Primary.TButton", background=[("active", C["primary_hover"]), ("disabled", C["muted"])],
                  foreground=[("disabled", "#FFFFFF")])
        style.configure("TCheckbutton", background=C["bg"])
        style.configure("Card.TCheckbutton", background=C["surface"])
        style.configure("TCombobox", padding=4)
        style.configure("Treeview", rowheight=26, background=C["surface"], fieldbackground=C["surface"])
        style.configure("Treeview.Heading", font=(FONT, 9, "bold"), background=C["surface2"])
        style.configure("TNotebook", background=C["bg"], borderwidth=0)
        style.configure("TNotebook.Tab", padding=(14, 6), font=(FONT, 10))
        style.map("TNotebook.Tab", background=[("selected", C["surface"])], foreground=[("selected", C["primary"])])
        style.configure("Horizontal.TProgressbar", background=C["primary"], troughcolor=C["border"])

    def _text(self, parent: tk.Widget, *, label: str) -> tk.Text:
        widget = tk.Text(parent, wrap="word", height=10, font=(FONT, 11), bg=C["surface2"], fg=C["text"], relief="flat",
                         padx=12, pady=10, undo=True, highlightthickness=1, highlightbackground=C["border"],
                         highlightcolor=C["primary"], insertbackground=C["text"], spacing1=2, spacing3=2)
        widget.tag_configure("suspect", background=C["warning_soft"], underline=True)
        widget.tag_configure("orig", background=C["danger_soft"], foreground=C["danger_ink"], overstrike=True)
        widget.tag_configure("ins", background=C["success_soft"], foreground=C["success_ink"], underline=True,
                             font=(FONT, 11, "bold"))
        widget.accessible_name = label  # type: ignore[attr-defined]
        return widget

    # ------------------------------------------------------------------------------- layout
    def _build(self) -> None:
        root = self.root
        header = ttk.Frame(root, style="Header.TFrame", padding=(18, 12))
        header.pack(fill="x")
        if self._icon is not None:
            ttk.Label(header, image=self._icon, style="Card.TLabel").pack(side="left", padx=(0, 12))
        titles = ttk.Frame(header, style="Header.TFrame")
        titles.pack(side="left")
        ttk.Label(titles, text="TATU'AI LENS", style="Title.TLabel").pack(anchor="w")
        ttk.Label(titles, text="Intelligent Text Post-Processor · revisão pós-OCR com Groq, validada localmente",
                  style="Sub.TLabel").pack(anchor="w")
        right = ttk.Frame(header, style="Header.TFrame")
        right.pack(side="right")
        self.dot = tk.Canvas(right, width=14, height=14, bg=C["surface"], highlightthickness=0)
        self.dot.pack(side="left", padx=(0, 6))
        ttk.Label(right, textvariable=self.api_var, style="Card.TLabel").pack(side="left", padx=(0, 12))
        self.btn_key = ttk.Button(right, text="Configurar chave…", command=self.configure_key)
        self.btn_key.pack(side="left", padx=4)
        self.btn_test = ttk.Button(right, text="Testar conexão", command=self.test_connection)
        self.btn_test.pack(side="left", padx=4)
        tk.Frame(root, height=1, bg=C["border"]).pack(fill="x")

        bar = ttk.Frame(root, padding=(18, 10, 18, 4))
        bar.pack(fill="x")
        ttk.Button(bar, text="Abrir TXT…", command=self.open_txt).pack(side="left")
        ttk.Label(bar, text="Idioma").pack(side="left", padx=(16, 4))
        ttk.Combobox(bar, textvariable=self.lang_var, values=[n for _, n in LANGUAGES], width=11,
                     state="readonly").pack(side="left")
        ttk.Label(bar, text="Modo").pack(side="left", padx=(12, 4))
        ttk.Combobox(bar, textvariable=self.mode_var, values=[n for _, n in MODES], width=28,
                     state="readonly").pack(side="left")
        ttk.Label(bar, text="Modelo").pack(side="left", padx=(12, 4))
        self.model_box = ttk.Combobox(bar, textvariable=self.model_var, values=list(PREFERRED_MODELS), width=24)
        self.model_box.pack(side="left")
        ttk.Checkbutton(bar, text="Correção inteligente ativada", variable=self.enabled_var).pack(side="left", padx=12)

        run = ttk.Frame(root, padding=(18, 4, 18, 6))
        run.pack(fill="x")
        self.btn_analyze = ttk.Button(run, text="Analisar  (F5)", command=self.analyze)
        self.btn_analyze.pack(side="left")
        self.btn_correct = ttk.Button(run, text="Corrigir com Groq  (Ctrl+Enter)", style="Primary.TButton",
                                      command=self.correct)
        self.btn_correct.pack(side="left", padx=8)
        self.progress = ttk.Progressbar(run, mode="indeterminate", length=140)  # só aparece durante a revisão
        self.status_label = tk.Label(run, textvariable=self.status_var, anchor="w", bg=C["bg"], fg=C["text2"],
                                     font=(FONT, 10))
        self.status_label.pack(side="left", fill="x", expand=True, padx=(8, 0))

        # rodapé antes do painel central: garante espaço para correções e botões em janelas baixas
        actions = ttk.Frame(root, padding=(18, 0, 18, 12))
        actions.pack(side="bottom", fill="x")
        ttk.Button(actions, text="Copiar texto corrigido", command=self.copy_result).pack(side="left")
        ttk.Button(actions, text="Exportar TXT…", command=self.export_txt).pack(side="left", padx=8)
        ttk.Button(actions, text="Exportar auditoria JSON…", command=self.export_json).pack(side="left")
        ttk.Button(actions, text="Limpar", command=self.clear_all).pack(side="left", padx=8)
        ttk.Label(actions, text=f"v{APP_VERSION} · a chave nunca é gravada em texto puro nem enviada a outro destino",
                  style="Muted.TLabel").pack(side="right")
        bottom = ttk.Notebook(root, height=170)
        bottom.pack(side="bottom", fill="x", padx=18, pady=(0, 8))

        panes = ttk.PanedWindow(root, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=18, pady=(4, 8))
        left = ttk.Frame(panes, style="Card.TFrame", padding=10)
        right_pane = ttk.Frame(panes, style="Card.TFrame", padding=10)
        panes.add(left, weight=1)
        panes.add(right_pane, weight=1)
        ttk.Label(left, text="TEXTO ORIGINAL DO OCR  ·  preservado", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
        self.input = self._text(left, label="Texto original do OCR")
        self.input.pack(fill="both", expand=True)
        ttk.Label(right_pane, text="TEXTO CORRIGIDO  ·  correções validadas em verde", style="Section.TLabel").pack(
            anchor="w", pady=(0, 6))
        self.output = self._text(right_pane, label="Texto corrigido")
        self.output.pack(fill="both", expand=True)
        self.output.configure(state="disabled")

        tab_corr = ttk.Frame(bottom, padding=6)
        bottom.add(tab_corr, text="Correções")
        columns = ("status", "original", "corrected", "type", "detail")
        self.tree = ttk.Treeview(tab_corr, columns=columns, show="headings", height=6)
        for col, title, width in (("status", "Situação", 110), ("original", "OCR", 160), ("corrected", "Corrigido", 160),
                                  ("type", "Tipo", 190), ("detail", "Evidência / motivo", 540)):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor="w", stretch=col == "detail")
        self.tree.tag_configure("accepted", foreground=C["success_ink"])
        self.tree.tag_configure("rejected", foreground=C["danger_ink"])
        scroll = ttk.Scrollbar(tab_corr, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        tab_an = ttk.Frame(bottom, padding=6)
        bottom.add(tab_an, text="Análise local")
        self.analysis_text = tk.Text(tab_an, wrap="word", height=7, font=(FONT, 10), bg=C["surface"], relief="flat",
                                     padx=8, pady=6)
        self.analysis_text.pack(fill="both", expand=True)
        tab_use = ttk.Frame(bottom, padding=6)
        bottom.add(tab_use, text="Uso e auditoria")
        self.usage_text = tk.Text(tab_use, wrap="word", height=7, font=(FONT, 10), bg=C["surface"], relief="flat",
                                  padx=8, pady=6)
        self.usage_text.pack(fill="both", expand=True)

    def _bind_keys(self) -> None:
        self.root.bind("<F5>", lambda e: self.analyze())
        self.root.bind("<Control-Return>", lambda e: (self.correct(), "break")[1])
        self.root.bind("<Control-o>", lambda e: self.open_txt())
        self.root.bind("<Control-s>", lambda e: self.export_txt())
        self.root.bind("<Control-Shift-C>", lambda e: self.copy_result())
        self.input.focus_set()

    # ------------------------------------------------------------------------------- estado
    def _set_status(self, text: str, tone: str = "muted") -> None:
        colors = {"success": C["success_ink"], "warning": C["warning_ink"], "danger": C["danger_ink"],
                  "muted": C["text2"], "info": C["primary"]}
        self.status_var.set(text)
        self.status_label.configure(fg=colors.get(tone, C["text2"]))

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self.busy = busy
        for button in (self.btn_correct, self.btn_analyze, self.btn_test, self.btn_key):
            button.configure(state="disabled" if busy else "normal")
        if busy:
            self.progress.pack(side="right", before=self.status_label)
            self.progress.start(12)
            self._set_status(message, "info")
        else:
            self.progress.stop()
            self.progress.pack_forget()

    def refresh_config(self) -> None:
        try:
            self.config = self._loader()
        except ConfigError as exc:
            self.config = None
            self._api_state("danger", f"Configuração inválida: {exc}")
            return
        cfg = self.config
        if cfg.model and cfg.model not in self.model_box["values"]:
            self.model_box["values"] = (cfg.model, *self.model_box["values"])
        self.model_var.set(cfg.model)
        if not cfg.enabled:
            self._api_state("muted", "Groq desativada (GROQ_ENABLED=false)")
        elif not cfg.key_configured:
            self._api_state("warning", "Groq: chave não configurada")
        else:
            source = "variável de ambiente" if cfg.key_source == "env" else "cofre local"
            self._api_state("success", f"Groq: chave configurada ({source})")

    def _api_state(self, tone: str, text: str) -> None:
        color = {"success": C["success"], "warning": C["warning"], "danger": C["danger"]}.get(tone, C["muted"])
        self.dot.delete("all")
        self.dot.create_oval(2, 2, 12, 12, fill=color, outline=color)
        self.api_var.set(text)

    def _language(self) -> str:
        return next((code for code, name in LANGUAGES if name == self.lang_var.get()), "pt")

    def _mode(self) -> str:
        return next((code for code, name in MODES if name == self.mode_var.get()), "auto")

    def _config_for_run(self) -> GroqConfig | None:
        if self.config is None:
            messagebox.showerror(APP_TITLE, "A configuração da Groq é inválida. Corrija as variáveis GROQ_* e reabra.")
            return None
        model = self.model_var.get().strip() or self.config.model
        return replace(self.config, model=model, enabled=self.config.enabled and self.enabled_var.get())

    def _processor(self, config: GroqConfig) -> GroqTextPostProcessor:
        return GroqTextPostProcessor(config, transport=self._transport)

    def _input_text(self) -> str:
        return self.input.get("1.0", "end-1c")

    # ------------------------------------------------------------------------------- ações
    def open_txt(self) -> None:
        path = filedialog.askopenfilename(title="Abrir texto do OCR",
                                          filetypes=[("Texto", "*.txt"), ("Todos os arquivos", "*.*")])
        if not path:
            return
        file = Path(path)
        if file.stat().st_size > MAX_FILE_BYTES:
            messagebox.showwarning(APP_TITLE, "Arquivo maior que 5 MB. Divida o texto em partes menores.")
            return
        raw = file.read_bytes()
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        self.clear_all()
        self.input.insert("1.0", text.replace("\r\n", "\n"))
        self._set_status(f"Arquivo carregado: {file.name} ({len(text)} caracteres).", "muted")

    def clear_all(self) -> None:
        self.result = None
        self.input.delete("1.0", "end")
        self._write(self.output, "")
        self.tree.delete(*self.tree.get_children())
        self._write(self.analysis_text, "")
        self._write(self.usage_text, "")
        self._set_status("Cole ou abra o texto produzido pelo OCR.")

    @staticmethod
    def _write(widget: tk.Text, text: str) -> None:
        state = widget.cget("state")
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state=state)

    def analyze(self) -> None:
        text = self._input_text()
        config = self._config_for_run()
        if config is None:
            return
        if not text.strip():
            self._set_status("Nada para analisar: cole ou abra um texto.", "warning")
            return
        analysis = self._processor(config).analyze(text, language=self._language(), mode=self._mode())  # type: ignore[arg-type]
        self.input.tag_remove("suspect", "1.0", "end")
        self.input.tag_remove("orig", "1.0", "end")
        for item in analysis.report.suspicious:
            self.input.tag_add("suspect", char_index(item.start), char_index(item.end))
        report = analysis.report
        lines = [f"Decisão: {report.decision} — {report.decision_reason}",
                 f"Palavras: {report.word_tokens} · suspeitas: {report.suspicious_count} "
                 f"({report.suspicious_ratio:.1%}) · trechos de baixa confiança: {report.low_confidence_segments}",
                 f"Conteúdo protegido (nunca alterado sem evidência): {report.protected_by_kind or '—'}", ""]
        for item in report.suspicious[:200]:
            rules = ", ".join(RULE_LABELS.get(rule, rule) for rule in item.rules)
            lines.append(f"• {item.text}: {rules}")
        self._write(self.analysis_text, "\n".join(lines))
        self._set_status(f"Análise local (sem rede): {report.decision_reason}", "muted")

    def correct(self) -> None:
        if self.busy:
            return
        text = self._input_text()
        config = self._config_for_run()
        if config is None:
            return
        if not text.strip():
            self._set_status("Nada para corrigir: cole ou abra um texto.", "warning")
            return
        if config.enabled and not config.key_configured:
            messagebox.showinfo(APP_TITLE, "Configure a chave da API Groq (botão “Configurar chave…” ou variável "
                                           "GROQ_API_KEY). Sem a chave, o texto original é mantido.")
        self.analyze()
        language, mode = self._language(), self._mode()
        self._set_busy(True, "Revisando com a Groq… (só o texto é enviado)")

        def work() -> None:
            try:
                outcome: Any = self._processor(config).process(text, language=language, mode=mode)  # type: ignore[arg-type]
            except Exception as exc:  # noqa: BLE001 - mostrado ao usuário sem detalhes sensíveis
                outcome = exc
            self.root.after(0, lambda: self._finish(outcome))

        threading.Thread(target=work, name="groq-review", daemon=True).start()

    def _finish(self, outcome: Any) -> None:
        self._set_busy(False)
        if isinstance(outcome, Exception):
            message = outcome.message if isinstance(outcome, GroqError) else f"{type(outcome).__name__}"
            self._set_status(f"Falha: {message}. O texto original foi mantido.", "danger")
            return
        self.show_result(outcome)

    def show_result(self, result: PostProcessResult) -> None:
        self.result = result
        label, tone = STATUS_TEXT.get(result.correction_status, (result.correction_status, "muted"))
        self._set_status(f"{label}. {result.status_detail}", tone)
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", result.final_text)
        edits = sorted(((a, b, r.corrected) for r in result.correction_details if r.status == "accepted"
                        for a, b in (r.spans or ([(r.start, r.end)] if r.start is not None else []))),
                       key=lambda e: e[0])
        delta = 0
        for a, b, replacement in edits:
            start = a + delta
            self.output.tag_add("ins", char_index(start), char_index(start + len(replacement)))
            self.input.tag_add("orig", char_index(a), char_index(b))
            delta += len(replacement) - (b - a)
        self.output.configure(state="disabled")
        self.tree.delete(*self.tree.get_children())
        for record in result.correction_details:
            accepted = record.status == "accepted"
            detail = (f"{EDIT_CLASSES.get(record.edit_class or '', record.edit_class or '')} · "
                      f"{', '.join(record.evidence)} · LLM: {record.reason}") if accepted else \
                (record.rejection_reason or record.rejection_code or "")
            self.tree.insert("", "end", values=("✔ aceita" if accepted else "✖ rejeitada", record.original,
                                                record.corrected, record.type, detail),
                             tags=("accepted" if accepted else "rejected",))
        usage = result.usage
        lines = [f"Situação: {result.correction_status} — {result.status_detail}",
                 f"Mecanismo: {result.correction_engine} · modo {result.mode_requested} → {result.mode_applied}",
                 f"Requisições: {usage.requests} (tentativas: {usage.attempts}) · tokens: {usage.prompt_tokens} entrada + "
                 f"{usage.completion_tokens} saída = {usage.total_tokens} · latência: {usage.latency_ms_total:.0f} ms",
                 f"Custo estimado: {'US$ %.6f' % usage.estimated_cost_usd if usage.estimated_cost_usd is not None else usage.cost_basis}",
                 f"Trechos enviados: {len(result.windows_sent)} · não revisados: {len(result.windows_skipped)}",
                 f"SHA-256 original: {result.raw_sha256[:16]}… · final: {result.final_sha256[:16]}…",
                 f"Versões: {result.versions}"]
        if result.errors:
            lines.append("Ocorrências: " + " | ".join(result.errors))
        self._write(self.usage_text, "\n".join(lines))

    def _final_text(self) -> str | None:
        if self.result is None:
            messagebox.showinfo(APP_TITLE, "Execute a correção primeiro.")
            return None
        return self.result.final_text

    def copy_result(self) -> None:
        text = self._final_text()
        if text is None:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._set_status("Texto corrigido copiado para a área de transferência.", "success")

    def export_txt(self) -> None:
        text = self._final_text()
        if text is None:
            return
        path = filedialog.asksaveasfilename(title="Exportar texto corrigido", defaultextension=".txt",
                                            initialfile="texto-revisado.txt", filetypes=[("Texto", "*.txt")])
        if path:
            Path(path).write_text("﻿" + text, encoding="utf-8")
            self._set_status(f"Exportado: {Path(path).name}", "success")

    def export_json(self) -> None:
        if self.result is None:
            messagebox.showinfo(APP_TITLE, "Execute a correção primeiro.")
            return
        path = filedialog.asksaveasfilename(title="Exportar auditoria", defaultextension=".json",
                                            initialfile="auditoria-revisao.json", filetypes=[("JSON", "*.json")])
        if path:
            audit = {"app": {"name": APP_TITLE, "version": APP_VERSION}, **self.result.audit(include_texts=True)}
            Path(path).write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
            self._set_status(f"Auditoria exportada: {Path(path).name}", "success")

    # ------------------------------------------------------------------------------- chave e conexão
    def configure_key(self) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Chave da API Groq")
        dialog.configure(bg=C["surface"], padx=18, pady=16)
        dialog.transient(self.root)
        dialog.resizable(False, False)
        value = tk.StringVar()
        tk.Label(dialog, text="Chave da API Groq", font=(FONT, 12, "bold"), bg=C["surface"], fg=C["text"]).pack(anchor="w")
        info = ("A chave é cifrada com a proteção de dados do Windows (DPAPI) e só esta conta de usuário consegue lê-la.\n"
                f"Local: {default_secret_path()}\nNunca é gravada em texto puro, registrada em log ou embutida no executável.")
        if os.environ.get("GROQ_API_KEY"):
            info += "\n\nAtenção: a variável de ambiente GROQ_API_KEY está definida e tem precedência sobre o cofre."
        tk.Label(dialog, text=info, justify="left", wraplength=460, bg=C["surface"], fg=C["text2"]).pack(anchor="w", pady=8)
        entry = ttk.Entry(dialog, textvariable=value, show="•", width=56)
        entry.pack(fill="x", pady=(0, 10))
        entry.focus_set()
        row = tk.Frame(dialog, bg=C["surface"])
        row.pack(fill="x")

        def save() -> None:
            try:
                save_api_key(value.get())
            except SecretStoreError as exc:
                messagebox.showerror(APP_TITLE, str(exc), parent=dialog)
                return
            finally:
                value.set("")
            dialog.destroy()
            self.refresh_config()
            self._set_status("Chave salva no cofre local protegido.", "success")

        def remove() -> None:
            removed = delete_api_key()
            dialog.destroy()
            self.refresh_config()
            self._set_status("Chave removida do cofre local." if removed else "Não havia chave no cofre local.", "muted")

        ttk.Button(row, text="Salvar", style="Primary.TButton", command=save,
                   state="normal" if dpapi_available() else "disabled").pack(side="right")
        ttk.Button(row, text="Cancelar", command=dialog.destroy).pack(side="right", padx=8)
        ttk.Button(row, text="Remover chave salva", command=remove).pack(side="left")
        dialog.bind("<Return>", lambda e: save())
        dialog.bind("<Escape>", lambda e: dialog.destroy())
        dialog.grab_set()

    def test_connection(self) -> None:
        config = self._config_for_run()
        if config is None or self.busy:
            return
        if not config.key_configured:
            messagebox.showinfo(APP_TITLE, "Configure a chave da API Groq primeiro.")
            return
        self._set_busy(True, "Consultando os modelos disponíveis na Groq…")

        def work() -> None:
            try:
                models: Any = GroqClient(config, transport=self._transport).list_models()
            except GroqError as exc:
                models = exc
            self.root.after(0, lambda: self._connection_done(models, config.model))

        threading.Thread(target=work, name="groq-models", daemon=True).start()

    def _connection_done(self, models: Any, model: str) -> None:
        self._set_busy(False)
        if isinstance(models, GroqError):
            self._api_state("danger", f"Groq: {models.code}")
            self._set_status(f"Falha ao conectar: {models.message}", "danger")
            return
        preferred = [m for m in PREFERRED_MODELS if m in models]
        self.model_box["values"] = preferred + [m for m in models if m not in preferred]
        available = model in models
        if not available and preferred:
            self.model_var.set(preferred[0])
        self._api_state("success", f"Groq conectada · {len(models)} modelo(s)")
        self._set_status(f"Conexão OK. Modelo {model} {'disponível' if available else 'INDISPONÍVEL — usando ' + self.model_var.get()}.",
                         "success" if available else "warning")


def enable_dpi_awareness() -> None:
    """Texto nítido em telas com escala > 100% (sem isso o Windows amplia a janela como bitmap, borrando o texto)."""

    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def run_gui() -> int:
    enable_dpi_awareness()
    root = tk.Tk()
    PostProcessorWindow(root)
    root.mainloop()
    return 0


__all__ = ["PostProcessorWindow", "run_gui"]
