// Painel "Resultado": estado real da tarefa, métricas com definição técnica, roteamento e ações.
// Só exibe o que o backend fornece; nunca mostra CER/WER (exigem ground truth).

import { api } from "../api.js";
import { button, h, icon } from "../dom.js";
import {
  fmtBytes, fmtDuration, fmtNumber, fmtPercent, languageLabel, QUALITY_LABELS, RECOGNIZER_LABELS, scriptsLabel,
  LANGUAGE_NAMES, VISUAL_STATUS,
} from "../format.js";

let defCounter = 0;

function metric(label, value, definition) {
  const id = `def-${++defCounter}`;
  const toggle = h("button", { class: "metric-label", type: "button", "aria-expanded": "false", "aria-controls": id },
    label, icon("info"));
  const def = h("dd", { class: "metric-def", id, hidden: true, text: definition });
  toggle.addEventListener("click", () => {
    def.hidden = !def.hidden;
    toggle.setAttribute("aria-expanded", String(!def.hidden));
  });
  return h("div", { class: "metric" }, h("dt", {}, toggle), h("dd", { class: "metric-value", text: value }), def);
}

function statusBlock(tone, eyebrow, title, detail, { spinner = false } = {}) {
  return h("div", { class: "status-block", role: "status" },
    h("p", { class: "eyebrow", dataset: { tone } }, spinner ? h("span", { class: "spinner", "aria-hidden": "true" }) : null, eyebrow),
    h("p", { class: "status-title", text: title }),
    detail ? h("p", { class: "status-detail", text: detail }) : null);
}

function recognizersUsed(result) {
  const used = new Map();
  for (const page of result.pages) {
    for (const run of page.engine_runs) {
      for (const line of run.lines) {
        if (line.recognizer_id) used.set(line.recognizer_id, (used.get(line.recognizer_id) || 0) + 1);
      }
    }
  }
  return used;
}

function visualLabel(scripts) {
  if (!scripts || scripts.visual_identification === "unavailable") return "Indisponível";
  const names = (scripts.visual_scripts || []).map((k) => RECOGNIZER_LABELS[k] || k);
  const status = VISUAL_STATUS[scripts.visual_identification] || scripts.visual_identification;
  return names.length ? `${names.join(" + ")} (${status})` : status[0].toUpperCase() + status.slice(1);
}

function orientationLabel(result) {
  const applied = result.pages.filter((p) => p.preprocessing?.orientation_status === "applied");
  if (applied.length) return applied.map((p) => `${result.pages.length > 1 ? `p. ${p.index + 1}: ` : ""}corrigida ${p.preprocessing.rotation_degrees}°`).join(" · ");
  if (result.pages.some((p) => p.preprocessing && p.preprocessing.orientation_status !== "unavailable")) return "Em pé (sem correção)";
  return "Não verificada";
}

function metricsSection(result) {
  const m = result.metrics;
  const engine = result.engines_run[0];
  const cache = m.cache.result === "hit"
    ? "Resultado reutilizado"
    : { warm: "Modelo já carregado", cold: "Modelo carregado nesta leitura", mixed: "Misto", not_used: "Não utilizado" }[m.cache.model];
  const lang = result.language;
  const langValue = lang.status === "identified" ? `${languageLabel(lang)} (${fmtPercent(lang.confidence)})` : languageLabel(lang);
  return h("section", { class: "result-section", "aria-labelledby": "metrics-title" },
    h("h3", { class: "section-title", id: "metrics-title", text: "Métricas" }),
    h("dl", { class: "metrics" },
      metric("Caracteres", fmtNumber(m.char_count),
        "Quantidade de caracteres do texto processado, incluindo espaços e excluindo quebras de linha."),
      metric("Status", result.status === "completed" ? "Concluído" : "Concluído parcialmente",
        "Concluído: todas as etapas planejadas foram executadas. Parcial: alguma página falhou ou uma capacidade necessária não tinha motor instalado."),
      metric("Idioma detectado", langValue,
        `${lang.detail} Método: ${lang.method}. Confiança: ${lang.confidence_kind}. Base: ${fmtNumber(lang.basis_tokens)} palavra(s).`),
      metric("Escrita (análise visual)", visualLabel(result.scripts),
        result.scripts.visual_detail
          ? `${result.scripts.visual_detail} Método: ${result.scripts.visual_method}: cada reconhecedor candidato lê uma amostra das linhas detectadas; vence a escrita com maior confiança e mais letras na própria escrita. O escore não é uma probabilidade calibrada.`
          : "O motor utilizado não identifica a escrita pela imagem; a escrita é inferida do texto reconhecido."),
      metric("Escritas no texto", scriptsLabel(result.scripts),
        `${result.scripts.detail} Método: ${result.scripts.method} (faixas Unicode do texto reconhecido).`),
      metric("Qualidade visual", result.quality_level ? QUALITY_LABELS[result.quality_level] : "—",
        "Pior classificação entre as páginas, obtida por heurística (nitidez, contraste, brilho e resolução) com limiares não calibrados. Não prevê a taxa de acerto."),
      metric("Confiança do motor", fmtPercent(m.engine_confidence),
        "Média das probabilidades atribuídas pelo próprio reconhecedor a cada linha, ponderada pelo número de caracteres. Não é a qualidade real do reconhecimento."),
      metric("Tipo de confiança", "Probabilidade do modelo (não calibrada)", m.confidence_kind),
      metric("Linhas incertas", `${fmtNumber(m.uncertain_lines)} de ${fmtNumber(m.line_count)}`,
        `Linhas com confiança do motor abaixo de ${fmtPercent(m.uncertainty_threshold)}. São exibidas e destacadas, nunca ocultadas.`),
      metric("Motor utilizado", engine ? engine.name : "—",
        engine ? `${engine.version}. Estado: ${engine.maturity === "approved" ? "aprovado" : "provisório — não promovido; benchmark e auditoria pendentes"}.` : "Nenhum motor executado."),
      metric("Reconhecedores", (() => { const used = recognizersUsed(result); return used.size ? fmtNumber(used.size) : "—"; })(),
        (() => {
          const used = recognizersUsed(result);
          return used.size ? `Modelos que leram as linhas: ${[...used].map(([id, n]) => `${id} (${n} linha(s))`).join("; ")}.`
            : "Nenhuma linha reconhecida.";
        })()),
      metric("Orientação da página", orientationLabel(result),
        result.pages.map((p) => p.preprocessing ? `${result.pages.length > 1 ? `Página ${p.index + 1}: ` : ""}${p.preprocessing.detail}${p.preprocessing.steps.length ? ` Ajustes: ${p.preprocessing.steps.join("; ")}.` : ""}` : "").filter(Boolean).join(" ") || "Preparo de página não executado."),
      metric("Motores executados", fmtNumber(result.engines_run.length),
        result.engines_run.map((e) => `${e.name} (${e.capability}, ${e.pages} página(s), ${fmtDuration(e.latency_ms)})`).join("; ") || "Nenhum."),
      metric("Dispositivo", result.routing.device.toUpperCase(), result.routing.device_reason),
      metric("Páginas", m.pages_ok === m.page_count ? fmtNumber(m.page_count) : `${m.pages_ok} de ${m.page_count}`,
        "Páginas reconhecidas com sucesso em relação ao total do documento."),
      metric("Latência", fmtDuration(m.latency_ms_total),
        `Tempo total do processamento no backend, da validação ao registro do resultado. Por etapa: ${Object.entries(m.latency_ms_by_stage).map(([k, v]) => `${k} ${fmtDuration(v)}`).join(", ")}.`),
      metric("Cache", cache,
        m.cache.result === "hit"
          ? `O mesmo arquivo já havia sido processado com a mesma configuração (tarefa ${m.cache.result_source_job}); o resultado foi reutilizado sem novo reconhecimento.`
          : "Indica se o resultado foi reutilizado e se o modelo já estava carregado na memória (quente) ou foi carregado nesta leitura (frio)."),
    ));
}

function routingSection(result) {
  const plan = result.routing;
  return h("section", { class: "result-section", "aria-labelledby": "routing-title" },
    h("h3", { class: "section-title", id: "routing-title", text: "Roteamento automático" }),
    plan.decisions.map((d) => h("div", { class: `route-item ${d.status === "selected" ? "ok" : "missing"}` },
      icon(d.status === "selected" ? "check-circle" : "alert", "icon icon-sm"),
      h("div", {}, h("p", { class: "route-name", text: d.capability_name }), h("p", { class: "route-detail", text: d.detail })))),
    plan.limitations.length
      ? h("details", { class: "disclosure" }, h("summary", { text: `${plan.limitations.length} verificação(ões) não realizada(s)` }),
        h("ul", { class: "limitations" }, plan.limitations.map((item) => h("li", { text: item }))))
      : null,
    result.warnings.length ? h("ul", { class: "limitations" }, result.warnings.map((w) => h("li", { text: w }))) : null);
}

function scriptSection(result, { scriptSelect, onReprocess }) {
  const pages = result.pages.filter((p) => p.script_detection);
  const noText = result.metrics.line_count === 0;
  const doubtful = pages.filter((p) => ["ambiguous", "undetermined"].includes(p.script_detection.status));
  const section = h("section", { class: "result-section", "aria-labelledby": "script-title" },
    h("h3", { class: "section-title", id: "script-title", text: "Escrita do documento" }));
  if (noText) {
    section.append(h("div", { class: "inline-msg info", role: "status" }, icon("info", "icon icon-sm"),
      h("span", { text: "Nenhum texto foi detectado. Verifique se o documento está visível, nítido, bem iluminado e preenchendo a imagem." })));
  }
  for (const page of pages) {
    const d = page.script_detection;
    if (d.status === "no_text") continue;
    const prefix = result.pages.length > 1 ? `Página ${page.index + 1}: ` : "";
    const name = d.script_label || "—";
    const extra = d.secondary.length ? ` + ${d.secondary.map((k) => RECOGNIZER_LABELS[k] || k).join(", ")}` : "";
    section.append(h("p", { class: "route-detail" }, h("strong", { text: `${prefix}${name}${extra}` }),
      ` — ${VISUAL_STATUS[d.status] || d.status}`));
    if (d.candidates.length > 1) {
      section.append(h("details", { class: "disclosure" }, h("summary", { text: "Escores da identificação" }),
        h("ul", { class: "limitations" }, d.candidates.slice(0, 6).map((c) =>
          h("li", { text: `${c.label}: ${c.score.toLocaleString("pt-BR", { maximumFractionDigits: 2 })} (${c.lines_won} linha(s) da amostra)` })))));
    }
  }
  if (doubtful.length) {
    section.append(h("div", { class: "inline-msg warn", role: "status" }, icon("alert", "icon icon-sm"),
      h("span", { text: `${doubtful.map((p) => p.script_detection.detail).join(" ")} Se o texto estiver incorreto, escolha a escrita e reprocesse.` })));
  }
  if (onReprocess && scriptSelect) {
    let chosen = null;
    const select = scriptSelect({ id: "reprocess-script", value: "", includeAuto: false, onChange: (v) => { chosen = v; } });
    select.prepend(h("option", { value: "", text: "Escolha a escrita…", selected: true, disabled: true }));
    const go = button("Reprocessar", { icon: "refresh", size: "sm", onClick: () => { if (chosen) onReprocess(chosen); } });
    const box = h("div", { class: "reprocess" }, h("label", { class: "sr-only", for: "reprocess-script", text: "Escrita para reprocessar" }), select, go);
    section.append(doubtful.length || noText ? box
      : h("details", { class: "disclosure" }, h("summary", { text: "Reprocessar com outra escrita" }), box));
  }
  return section;
}

function actionsSection(result, { onCopy }) {
  const id = result.job_id;
  const link = (label, iconName, fmt, variant) => {
    const a = h("a", { class: "btn", href: api.exportUrl(id, fmt, variant), download: "" }, icon(iconName, "icon icon-sm"), h("span", { text: label }));
    return a;
  };
  return h("section", { class: "result-section", "aria-labelledby": "actions-title" },
    h("h3", { class: "section-title", id: "actions-title", text: "Ações" }),
    h("div", { class: "actions-grid" },
      button("Copiar texto", { icon: "copy", onClick: onCopy }),
      link("Baixar TXT", "download", "txt"),
      result.text.llm_corrected !== null ? link("TXT revisado (LLM)", "download", "txt", "llm") : null,
      link("Exportar DOCX", "doc", "docx"),
      link("Exportar JSON", "download", "json")));
}

function ttsSection(reader, { supported, hasVoice, language }) {
  const section = h("section", { class: "result-section", "aria-labelledby": "tts-title" },
    h("h3", { class: "section-title", id: "tts-title", text: "Leitura em voz alta" }));
  if (!supported || !hasVoice) {
    section.append(h("p", { class: "status-detail", text: supported
      ? "Nenhuma voz local instalada no sistema. Vozes de rede não são usadas para preservar a privacidade."
      : "Este navegador não oferece síntese de voz." }));
    return section;
  }
  const s = reader.state;
  const row = h("div", { class: "tts-row" },
    s === "idle"
      ? button("Ler em voz alta", { icon: "volume", variant: "primary", size: "sm", onClick: () => reader.play() })
      : null,
    s === "speaking" ? button("Pausar", { icon: "pause", size: "sm", onClick: () => reader.pause() }) : null,
    s === "paused" ? button("Retomar", { icon: "play", size: "sm", variant: "primary", onClick: () => reader.resume() }) : null,
    s !== "idle" ? button("Interromper", { icon: "stop", size: "sm", onClick: () => reader.stop() }) : null,
    button("", { icon: "prev", size: "sm", title: "Bloco anterior", disabled: !reader.blocks.length || reader.index === 0, onClick: () => reader.prev() }),
    button("", { icon: "next", size: "sm", title: "Próximo bloco", disabled: !reader.blocks.length || reader.index >= reader.blocks.length - 1, onClick: () => reader.next() }));
  const status = s === "idle"
    ? `${reader.blocks.length} bloco(s) · voz local${language ? ` · ${LANGUAGE_NAMES[language] || language}` : ""}`
    : `${s === "paused" ? "Pausado" : "Lendo"} bloco ${reader.index + 1} de ${reader.blocks.length}`;
  section.append(row, h("p", { class: "tts-status", "aria-live": "polite", text: status }),
    h("div", { class: "tts-row" }, button("Exportar áudio", { icon: "download", size: "sm", disabled: true,
      title: "Em desenvolvimento: exportação de áudio ainda não implementada" }), h("span", { class: "status-detail", text: "Exportação de áudio em desenvolvimento" })));
  return section;
}

export function renderResultPanel(state, { reader, tts, onCancel, onCopy, onRetry, onNew, onStart, onReprocess, scriptSelect }) {
  const job = state.job;
  const count = state.result ? `${fmtNumber(state.result.metrics.char_count)} caracteres` : null;
  const panel = h("aside", { class: "card result", "aria-label": "Resultado" },
    h("div", { class: "result-head" }, h("h2", { class: "result-title", text: "Resultado" }),
      count ? h("span", { class: "badge badge-muted", text: count }) : null));

  if (state.phase === "empty" || state.phase === "camera") {
    panel.append(statusBlock("muted", "Aguardando", "Nenhum documento processado"),
      h("div", { class: "status-block" }, h("p", { class: "empty-note",
        text: "Envie, capture ou cole um documento. O orquestrador seleciona automaticamente os recursos necessários e as métricas aparecem aqui ao final." })));
    return panel;
  }
  if (state.phase === "ready") {
    panel.append(statusBlock("muted", "Pronto", "Documento pronto para reconhecimento",
      "Confira a pré-visualização. A escrita é identificada automaticamente, salvo escolha manual."),
      h("div", { class: "status-block" }, button("Reconhecer texto", { icon: "scan", variant: "primary", onClick: onStart })));
    return panel;
  }
  if (state.phase === "uploading") {
    const p = state.uploadProgress;
    const detail = p && p.total ? `${fmtBytes(p.loaded)} de ${fmtBytes(p.total)} (${fmtPercent(p.loaded / p.total)})` : "Preparando envio…";
    panel.append(statusBlock("active", "Enviando", "Enviando documento ao backend local", detail, { spinner: true }));
    return panel;
  }
  if (state.phase === "processing" && job) {
    let detail = null;
    if (job.state === "queued") detail = job.queue_position ? `Na fila (posição ${job.queue_position})` : "Na fila";
    else if (job.progress) detail = `Página ${job.progress.pages_done} de ${job.progress.pages_total}`;
    if (state.connectionLost) detail = "Conexão com o backend perdida — tentando novamente…";
    panel.append(statusBlock("active", "Processando", job.stage_label, detail, { spinner: true }),
      h("div", { class: "status-block" }, h("div", { class: "tts-row" }, button("Cancelar processamento", { icon: "x", size: "sm", onClick: onCancel }))));
    return panel;
  }
  if (state.phase === "failed") {
    const message = state.error?.message || job?.error?.message || "O processamento falhou.";
    panel.append(statusBlock("danger", "Falha no processamento", message, state.error?.code ? `Código: ${state.error.code}` : null),
      h("div", { class: "status-block" }, h("div", { class: "tts-row" },
        state.retryFile ? button("Tentar novamente", { icon: "refresh", size: "sm", onClick: onRetry }) : null,
        button("Enviar outro documento", { icon: "upload", size: "sm", variant: "primary", onClick: onNew }))));
    return panel;
  }
  if (state.phase === "cancelled") {
    panel.append(statusBlock("muted", "Cancelado", "Processamento cancelado", "Nenhum resultado foi registrado para esta tarefa."),
      h("div", { class: "status-block" }, button("Enviar outro documento", { icon: "upload", size: "sm", variant: "primary", onClick: onNew })));
    return panel;
  }
  if (state.phase === "done" && state.result) {
    const r = state.result;
    const partial = r.status === "partial";
    panel.append(
      statusBlock(partial ? "warning" : "success", partial ? "Concluído parcialmente" : "Concluído", r.document.name,
        `${fmtNumber(r.metrics.page_count)} página(s) · ${fmtDuration(r.metrics.latency_ms_total)}`),
      scriptSection(r, { scriptSelect, onReprocess }), metricsSection(r), routingSection(r), actionsSection(r, { onCopy }),
      ttsSection(reader, { ...tts, language: r.language.language }));
  }
  return panel;
}
