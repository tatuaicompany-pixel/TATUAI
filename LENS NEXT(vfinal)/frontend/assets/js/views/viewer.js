// Visualizador documental: original, comparação, texto bruto, texto processado e estrutura.
// O texto bruto é sempre exibido como saiu do motor; linhas incertas são marcadas, nunca ocultadas.

import { api } from "../api.js";
import { button, clear, h, icon, svgEl } from "../dom.js";
import { fmtNumber, fmtPercent, QUALITY_LABELS, RECOGNIZER_LABELS } from "../format.js";

function pageLines(page) {
  const run = page.engine_runs.find((r) => r.engine_id === page.selected_engine_id) || page.engine_runs[0];
  return run ? run.lines : [];
}

function confidenceTitle(line, threshold) {
  if (line.confidence === null) return "Confiança não informada pelo motor";
  const base = `Confiança do motor: ${fmtPercent(line.confidence)}`;
  return line.uncertain ? `${base} — abaixo do limiar de ${fmtPercent(threshold)} (incerta)` : base;
}

function coords(line) {
  const [x0, y0, x1, y1] = line.bbox;
  return `x ${Math.round(x0)}, y ${Math.round(y0)} · ${Math.round(x1 - x0)} × ${Math.round(y1 - y0)} px`;
}

function lineDetail(line, threshold) {
  const parts = [confidenceTitle(line, threshold), `Região: ${coords(line)}`];
  if (line.recognizer_id) parts.push(`Reconhecedor: ${line.recognizer_id}${line.direction === "rtl" ? " (direita→esquerda, convertido para a ordem lógica)" : ""}`);
  return parts.join("\n");
}

const LLM_MODES = [["auto", "Automático (recomendado)"], ["selective", "Seletivo — só trechos suspeitos"], ["contextual", "Contextual — texto completo"]];
const LLM_STATUS = {
  applied: "Correções aplicadas", no_changes: "Sem correções necessárias", all_rejected: "Propostas rejeitadas",
  partial: "Revisão parcial", unavailable: "Groq indisponível — texto mantido", not_needed: "Nada a revisar",
};
const EDIT_CLASSES = {
  visual_confusion: "confusão visual de caracteres", diacritic_only: "acentuação", whitespace_only: "espaçamento",
  minor_edit: "edição mínima com evidência", case_only: "maiúsculas/minúsculas",
};

export function createViewer(result, { layoutDetail, llm = null, initialTab = "compare" } = {}) {
  const jobId = result.job_id;
  const threshold = result.metrics.uncertainty_threshold;
  const pages = result.pages;
  const firstOk = Math.max(0, pages.findIndex((p) => p.status === "ok"));
  const view = { tab: initialTab, page: firstOk, line: null, boxes: true, readingBlock: null };

  const TABS = [
    { id: "compare", label: "Comparar" },
    { id: "original", label: "Original" },
    { id: "raw", label: "Texto bruto" },
    { id: "processed", label: "Texto processado" },
    { id: "structure", label: "Estrutura" },
    // revisão opcional por LLM (Groq): a aba sempre abre, para explicar o estado e oferecer a revisão sob demanda
    { id: "llm", label: "Correção por LLM" },
    { id: "translation", label: "Tradução", disabled: result.text.translated === null, reason: result.text.translation_status },
  ];

  const tablist = h("div", { class: "tabs", role: "tablist", "aria-label": "Visualização do resultado" });
  const panel = h("div", { class: "tab-panel", role: "tabpanel", tabindex: "0" });
  const root = h("section", { class: "viewer", "aria-label": "Visualização do documento" }, tablist, panel);
  const tabButtons = new Map();

  for (const tab of TABS) {
    const el = h("button", {
      class: "tab", role: "tab", id: `tab-${tab.id}`, type: "button", "aria-controls": "viewer-panel",
      "aria-selected": "false", tabindex: "-1", "aria-disabled": tab.disabled ? "true" : undefined,
      title: tab.disabled ? tab.reason : undefined,
    }, tab.label, tab.disabled ? h("span", { class: "tag", text: "indisponível" }) : null);
    el.addEventListener("click", () => { if (!tab.disabled) select(tab.id, true); });
    tabButtons.set(tab.id, el);
    tablist.append(el);
  }
  panel.id = "viewer-panel";
  tablist.addEventListener("keydown", (event) => {
    const enabled = TABS.filter((t) => !t.disabled).map((t) => t.id);
    const index = enabled.indexOf(view.tab);
    let next = null;
    if (event.key === "ArrowRight") next = enabled[(index + 1) % enabled.length];
    if (event.key === "ArrowLeft") next = enabled[(index - 1 + enabled.length) % enabled.length];
    if (event.key === "Home") next = enabled[0];
    if (event.key === "End") next = enabled[enabled.length - 1];
    if (next) { event.preventDefault(); select(next, true); }
  });

  function select(tabId, focus = false) {
    view.tab = tabId;
    for (const [id, el] of tabButtons) {
      el.setAttribute("aria-selected", String(id === tabId));
      el.tabIndex = id === tabId ? 0 : -1;
    }
    panel.setAttribute("aria-labelledby", `tab-${tabId}`);
    if (focus) tabButtons.get(tabId).focus();
    renderPanel();
  }

  function pager() {
    if (pages.length < 2) return null;
    return h("div", { class: "pager" },
      button("", { icon: "chevron-left", size: "sm", title: "Página anterior", disabled: view.page === 0,
        onClick: () => { view.page -= 1; view.line = null; renderPanel(); } }),
      h("span", { text: `Página ${view.page + 1} de ${pages.length}` }),
      button("", { icon: "chevron-right", size: "sm", title: "Próxima página", disabled: view.page >= pages.length - 1,
        onClick: () => { view.page += 1; view.line = null; renderPanel(); } }));
  }

  function pageFigure(page, { interactive }) {
    if (!page.image_available) {
      return h("div", { class: "page-frame" }, h("p", { class: "page-missing",
        text: "Imagem da página indisponível: removida pela política de retenção ou não gerada." }));
    }
    const img = h("img", { src: api.pageImageUrl(jobId, page.index + 1), alt: `Página ${page.index + 1} do documento original`, loading: "lazy" });
    const frame = h("div", { class: "page-frame" }, img);
    img.addEventListener("error", () => {
      clear(frame);
      frame.append(h("p", { class: "page-missing", text: "Imagem da página indisponível (removida pela política de retenção)." }));
    });
    if (interactive && view.boxes) {
      const svg = svgEl("svg", { class: "overlay", viewBox: `0 0 ${page.width_px} ${page.height_px}`, preserveAspectRatio: "none", role: "presentation" });
      for (const line of pageLines(page)) {
        const [x0, y0, x1, y1] = line.bbox;
        const rect = svgEl("rect", { x: x0, y: y0, width: Math.max(1, x1 - x0), height: Math.max(1, y1 - y0), rx: 3 });
        rect.dataset.line = line.id;
        rect.classList.toggle("uncertain", line.uncertain);
        rect.classList.toggle("active", line.id === view.line);
        const title = svgEl("title");
        title.textContent = `${line.text}\n${lineDetail(line, threshold)}`;
        rect.append(title);
        rect.addEventListener("click", () => activate(line.id, "image"));
        svg.append(rect);
      }
      frame.append(svg);
    }
    return frame;
  }

  function activate(lineId, from) {
    view.line = lineId;
    for (const rect of panel.querySelectorAll("rect[data-line]")) rect.classList.toggle("active", rect.dataset.line === lineId);
    for (const btn of panel.querySelectorAll(".line-btn")) {
      const on = btn.dataset.line === lineId;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", String(on));
      if (on && from === "image") btn.scrollIntoView({ block: "nearest" });
    }
  }

  function linesList(page) {
    const lines = pageLines(page);
    if (page.status !== "ok") return h("p", { class: "page-missing", text: page.error || "Página não reconhecida." });
    if (!lines.length) return h("p", { class: "page-missing", text: "Nenhum texto reconhecido nesta página." });
    return h("ol", { class: "lines", "aria-label": `Linhas reconhecidas da página ${page.index + 1}` },
      lines.map((line, i) => {
        const btn = h("button", {
          class: `line-btn${line.uncertain ? " uncertain" : ""}${line.id === view.line ? " active" : ""}`, type: "button",
          dataset: { line: line.id }, "aria-pressed": String(line.id === view.line), title: lineDetail(line, threshold),
        }, h("span", { class: "ln", text: String(i + 1) }),
        h("span", { class: "line-main" },
          h("span", { class: "txt", dir: "auto", text: line.text }),
          h("span", { class: "line-meta", text: `${line.script ? `${RECOGNIZER_LABELS[line.script] || line.script} · ` : ""}${coords(line)}` })),
        h("span", { class: "conf", text: line.confidence === null ? "—" : fmtPercent(line.confidence) }),
        line.uncertain ? h("span", { class: "sr-only", text: "linha incerta" }) : null);
        btn.addEventListener("click", () => activate(line.id, "text"));
        return h("li", {}, btn);
      }));
  }

  function legend() {
    return h("div", { class: "legend" },
      h("span", {}, h("span", { class: "legend-sw box" }), "Região reconhecida"),
      h("span", {}, h("span", { class: "legend-sw uncertain" }), `Incerta (confiança abaixo de ${fmtPercent(threshold)})`));
  }

  function renderCompare() {
    const page = pages[view.page];
    const boxes = h("label", { class: "toggle" }, h("input", { type: "checkbox", checked: view.boxes }), "Mostrar regiões");
    boxes.querySelector("input").addEventListener("change", (e) => { view.boxes = e.target.checked; renderPanel(); });
    panel.append(
      h("div", { class: "viewer-toolbar" }, pager() || h("span", { class: "pager", text: "Página 1" }), boxes),
      h("div", { class: "compare" }, pageFigure(page, { interactive: true }), linesList(page)),
      h("div", { class: "viewer-toolbar" }, legend()),
    );
  }

  function renderOriginal() {
    panel.append(h("div", { class: "viewer-toolbar" }, pager() || h("span", { class: "pager", text: "Página 1" })),
      pageFigure(pages[view.page], { interactive: false }));
  }

  function renderRaw() {
    const block = h("div", { class: "text-block", tabindex: "0", dir: "auto", "aria-label": "Texto bruto reconhecido" });
    pages.forEach((page, index) => {
      if (pages.length > 1) block.append(h("span", { class: "page-sep", text: `Página ${index + 1}` }));
      if (page.status !== "ok") { block.append(h("em", { text: page.error || "Página não reconhecida." }), "\n"); return; }
      for (const line of pageLines(page)) {
        block.append(line.uncertain ? h("span", { class: "uncertain", title: confidenceTitle(line, threshold), text: line.text }) : line.text, "\n");
      }
    });
    panel.append(
      h("div", { class: "viewer-toolbar" }, h("p", { class: "pager", text: "Saída do motor, linha a linha, sem nenhuma transformação." }), legend()),
      block);
  }

  function renderProcessed() {
    const block = h("div", { class: "text-block", tabindex: "0", dir: "auto", "aria-label": "Texto processado" });
    const okPages = pages.filter((p) => p.status === "ok");
    okPages.forEach((page, pageIndex) => {
      page.blocks.forEach((b, blockIndex) => {
        block.append(h("span", { dataset: { block: b.id }, class: b.id === view.readingBlock ? "reading" : undefined, text: b.text }));
        if (blockIndex < page.blocks.length - 1 || pageIndex < okPages.length - 1) block.append("\n\n");
      });
    });
    const steps = h("dl", { class: "kv" }, result.transformations.flatMap((t) => [
      h("dt", { text: `${t.step} · v${t.version}` }),
      h("dd", { text: `${t.description} Alterações: ${fmtNumber(t.changes)}.` }),
    ]));
    panel.append(
      h("div", { class: "viewer-toolbar" }, h("p", { class: "pager", text: "Texto organizado por transformações determinísticas registradas. O texto bruto é preservado." })),
      block,
      h("details", { class: "disclosure" }, h("summary", { text: "Transformações aplicadas (proveniência)" }), steps));
  }

  function renderStructure() {
    pages.forEach((page) => {
      const q = page.quality;
      const section = h("section", { class: "list-plain" },
        h("h3", { class: "section-title", text: pages.length > 1 ? `Página ${page.index + 1}` : "Página" }));
      if (q) {
        section.append(h("dl", { class: "kv" },
          h("dt", { text: "Dimensões" }), h("dd", { text: `${q.width_px} × ${q.height_px} px (${q.megapixels.toLocaleString("pt-BR")} MP)` }),
          h("dt", { text: "Qualidade (heurística)" }), h("dd", { text: `${QUALITY_LABELS[q.level]} — ${q.level_method}` }),
          h("dt", { text: "Nitidez (variância do Laplaciano)" }), h("dd", { text: q.sharpness_laplacian_var.toLocaleString("pt-BR") }),
          h("dt", { text: "Contraste (desvio-padrão)" }), h("dd", { text: q.contrast_std.toLocaleString("pt-BR") }),
          h("dt", { text: "Brilho médio" }), h("dd", { text: q.brightness_mean.toLocaleString("pt-BR") }),
          q.notes.length ? [h("dt", { text: "Observações" }), h("dd", { text: q.notes.join(" ") })] : null));
      }
      if (page.status !== "ok") section.append(h("p", { class: "inline-msg warn", text: page.error || "Página não reconhecida." }));
      page.blocks.forEach((b, i) => {
        const [x0, y0, x1, y1] = b.bbox;
        section.append(h("article", { class: "struct-block" },
          h("header", {}, h("span", { text: `Bloco ${i + 1} · parágrafo · ${b.line_ids.length} linha(s)` }),
            h("span", { text: `x ${Math.round(x0)}, y ${Math.round(y0)}, ${Math.round(x1 - x0)} × ${Math.round(y1 - y0)} px` })),
          h("p", { text: b.text })));
      });
      panel.append(section);
    });
    panel.append(h("p", { class: "inline-msg info" }, icon("info", "icon icon-sm"),
      h("span", { text: layoutDetail || `Método de layout: ${result.provenance.layout}.` })));
  }

  function llmDiff(audit) {
    // texto processado com as correções aceitas destacadas: <del> leitura do OCR, <ins> correção validada
    const text = result.text.processed;
    const edits = [];
    for (const c of audit.correction_details) {
      if (c.status !== "accepted") continue;
      const spans = c.spans && c.spans.length ? c.spans : [[c.start, c.end]];
      for (const [a, b] of spans) edits.push({ a, b, c });
    }
    edits.sort((x, y) => x.a - y.a);
    const block = h("div", { class: "text-block", tabindex: "0", dir: "auto", "aria-label": "Texto revisado com as correções destacadas" });
    let cursor = 0;
    for (const { a, b, c } of edits) {
      if (a < cursor) continue;
      block.append(text.slice(cursor, a),
        h("del", { class: "llm-del", title: `Leitura do OCR: ${c.original}`, text: text.slice(a, b) }),
        h("ins", { class: "llm-ins", title: `${c.reason} — evidência: ${c.evidence.join(", ")}`, text: c.corrected }));
      cursor = b;
    }
    block.append(text.slice(cursor));
    return block;
  }

  function correctionItem(c) {
    const detail = c.status === "accepted"
      ? `${c.type} · ${EDIT_CLASSES[c.edit_class] || c.edit_class || "—"} · evidência: ${c.evidence.join(", ") || "—"}${c.occurrences > 1 ? ` · ${c.occurrences} ocorrências` : ""}`
      : `${c.rejection_reason || c.rejection_code}`;
    return h("li", {}, h("strong", { text: `${c.original} → ${c.corrected}` }), h("span", { class: "status-detail", text: ` — ${detail}` }),
      c.reason ? h("span", { class: "status-detail", text: ` (LLM: ${c.reason})` }) : null);
  }

  function renderLlm() {
    const audit = result.llm_correction;
    const status = llm && llm.status;
    panel.append(h("div", { class: "viewer-toolbar" }, h("p", { class: "pager", text: result.text.llm_status })));
    if (!status) {
      panel.append(h("p", { class: "inline-msg info" }, icon("info", "icon icon-sm"), h("span", { text: "Estado da revisão por LLM indisponível no momento." })));
    } else if (!status.available) {
      panel.append(h("div", { class: "inline-msg info" }, icon("cloud-off", "icon icon-sm"),
        h("span", {}, status.reason, " ", h("a", { href: "#/configuracoes/remotos", text: "Abrir Serviços remotos" }))));
    } else {
      const select = h("select", { class: "select", id: "llm-mode", "aria-label": "Modo de revisão" },
        LLM_MODES.map(([value, label]) => h("option", { value, text: label, selected: value === (llm.mode || status.mode) })));
      const go = button(audit ? "Revisar novamente com Groq" : "Revisar com Groq", {
        icon: "refresh", variant: "primary", size: "sm", disabled: llm.busy, onClick: () => llm.onReview(select.value) });
      panel.append(h("div", { class: "llm-actions" }, select, go,
        llm.busy ? h("span", { class: "status-detail" }, h("span", { class: "spinner", "aria-hidden": "true" }), " Revisando…") : null),
      h("p", { class: "status-detail", text: `${status.privacy} Modelo: ${status.model}.` }));
    }
    if (!audit) {
      panel.append(h("p", { class: "status-detail", text: "A revisão é posterior ao OCR: o motor local continua responsável pela leitura da imagem. O LLM só aponta erros de reconhecimento e cada correção é validada localmente; o texto bruto e o processado nunca mudam." }));
      return;
    }
    const accepted = audit.correction_details.filter((c) => c.status === "accepted");
    const rejected = audit.correction_details.filter((c) => c.status === "rejected");
    panel.append(h("dl", { class: "kv" },
      h("dt", { text: "Situação" }), h("dd", { text: `${LLM_STATUS[audit.correction_status] || audit.correction_status} — ${audit.status_detail}` }),
      h("dt", { text: "Decisão local" }), h("dd", { text: audit.analysis.decision_reason }),
      h("dt", { text: "Motor" }), h("dd", { text: `${audit.correction_engine} · modo ${audit.mode_applied}` }),
      h("dt", { text: "Uso" }), h("dd", { text: `${fmtNumber(audit.usage.requests)} requisição(ões) · ${fmtNumber(audit.usage.total_tokens)} tokens · ${fmtNumber(Math.round(audit.usage.latency_ms_total))} ms` })));
    if (result.text.llm_corrected !== null) panel.append(llmDiff(audit));
    if (accepted.length) {
      panel.append(h("details", { class: "disclosure", open: true }, h("summary", { text: `Correções aceitas (${accepted.length})` }),
        h("ul", { class: "limitations" }, accepted.map(correctionItem))));
    }
    if (rejected.length) {
      panel.append(h("details", { class: "disclosure" }, h("summary", { text: `Propostas rejeitadas pelo validador (${rejected.length})` }),
        h("ul", { class: "limitations" }, rejected.map(correctionItem))));
    }
  }

  function renderPanel() {
    clear(panel);
    if (view.tab === "compare") renderCompare();
    else if (view.tab === "original") renderOriginal();
    else if (view.tab === "raw") renderRaw();
    else if (view.tab === "processed") renderProcessed();
    else if (view.tab === "llm") renderLlm();
    else renderStructure();
  }

  select(TABS.some((t) => t.id === initialTab && !t.disabled) ? initialTab : "compare");

  return {
    root,
    activeVariant: () => (view.tab === "raw" ? "raw" : view.tab === "llm" && result.text.llm_corrected !== null ? "llm" : "processed"),
    highlightBlock(blockId) {
      view.readingBlock = blockId;
      for (const span of panel.querySelectorAll("[data-block]")) span.classList.toggle("reading", span.dataset.block === blockId);
    },
    showProcessed() { if (view.tab !== "processed") select("processed"); },
  };
}
