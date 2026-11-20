// Tela "Nova leitura". Qualquer entrada (arquivo, arrastar, colar, câmera) é validada e fica em pré-visualização,
// com a escrita do documento (padrão: identificação automática) e o botão "Reconhecer texto". Quem preferir o fluxo
// anterior (reconhecer ao receber) ativa "Iniciar automaticamente" em Configurações › Acessibilidade.
// O orquestrador decide capacidades e motores; a escolha manual de escrita é opcional.

import { api, uploadDocument } from "../api.js";
import { createCamera } from "../camera.js";
import { announce, button, clear, confirmDialog, h, icon, toast } from "../dom.js";
import { fmtBytes, fmtDuration, fmtNumber, STATE_INFO, TERMINAL, VALIDATION_LABELS } from "../format.js";
import { getPrefs } from "../prefs.js";
import { refreshSummary } from "../sidebar.js";
import { localVoices, Reader, speechSupported, whenVoicesReady } from "../tts.js";
import { renderResultPanel } from "./result-panel.js";
import { createViewer } from "./viewer.js";

const PREVIEWABLE = new Set(["image/png", "image/jpeg", "image/webp", "image/bmp", "image/gif"]);
const STEPS = [
  ["validating", "Validação"], ["analyzing_quality", "Qualidade"], ["identifying_script", "Escrita"],
  ["selecting_engines", "Motores"], ["recognizing", "Reconhecimento"], ["reconstructing", "Reconstrução"], ["finalizing", "Finalização"],
];

const state = {
  phase: "empty", // empty | camera | ready | uploading | processing | done | failed | cancelled
  file: null, pending: null, retryFile: null, uploadProgress: null, job: null, result: null, error: null,
  connectionLost: false, limits: null, layoutDetail: null, scripts: null, scriptHint: "auto", notice: null,
  llm: null, llmBusy: false, viewerTab: "compare", // revisão opcional por LLM (Groq), sob demanda
};
let pollTimer = null;
let upload = null;
let camera = null;
let viewer = null;
let dom = null; // elementos montados
let pasteBound = false;
let tts = { supported: speechSupported(), hasVoice: false };

const reader = new Reader((r) => {
  if (viewer && r.blocks[r.index] && r.state !== "idle") viewer.highlightBlock(r.blocks[r.index].id);
  if (viewer && r.state === "idle") viewer.highlightBlock(null);
  renderPanel();
});

whenVoicesReady().then((voices) => { tts = { supported: speechSupported(), hasVoice: voices.length > 0 }; renderPanel(); });

function busy() {
  return state.phase === "uploading" || state.phase === "processing";
}

function revokePreview() {
  if (state.file?.previewUrl) URL.revokeObjectURL(state.file.previewUrl);
}

function resetState() {
  window.clearTimeout(pollTimer);
  reader.stop();
  revokePreview();
  Object.assign(state, { phase: "empty", file: null, pending: null, retryFile: null, uploadProgress: null, job: null, result: null, error: null, connectionLost: false, notice: null, llmBusy: false, viewerTab: "compare" });
  viewer = null;
}

// ---------- recepção, pré-visualização e envio ----------

function validateLocally(file) {
  const limits = state.limits;
  if (!file || !file.size) return "O arquivo está vazio.";
  if (!limits) return null; // o backend valida de qualquer forma
  if (file.size > limits.max_upload_mb * 1024 * 1024) return `O arquivo excede o limite de ${limits.max_upload_mb} MB.`;
  const name = (file.name || "").toLowerCase();
  const extOk = limits.formats.some((f) => name.endsWith(`.${f.extension}`)) || /\.(jpe?g|tiff?)$/.test(name);
  const typeOk = file.type && limits.formats.some((f) => f.media_type === file.type);
  if (!extOk && !typeOk) return `Formato não suportado. Use ${limits.formats.map((f) => f.label).join(", ")}.`;
  return null;
}

// Ponto único de entrada de documentos (arquivo, arrastar, colar, câmera).
export function acceptFile(file, source) {
  if (busy()) {
    toast("Já existe um documento em processamento. Aguarde, cancele ou substitua-o.", { tone: "error" });
    return;
  }
  const problem = validateLocally(file);
  if (problem) {
    if (camera) { camera.destroy(); camera = null; }
    resetState();
    state.notice = { tone: "error", text: problem };
    render();
    announce(`Arquivo recusado: ${problem}`);
    return;
  }
  if (getPrefs().autoStart) { submitFile(file, source); return; }
  if (camera) { camera.destroy(); camera = null; }
  resetState();
  state.file = { name: file.name || "documento", size: file.size, type: file.type,
    previewUrl: PREVIEWABLE.has(file.type) ? URL.createObjectURL(file) : null };
  state.pending = { file, source };
  state.phase = "ready";
  render();
  announce("Documento pronto. Confira a pré-visualização e ative Reconhecer texto.");
}

function startRecognition() {
  if (state.phase !== "ready" || !state.pending) return;
  const { file, source } = state.pending;
  submitFile(file, source);
}

function newReading() {
  // cada novo documento começa com identificação automática (a escolha manual vale só para o documento atual)
  resetState();
  state.scriptHint = "auto";
  history.replaceState(null, "", "#/nova-leitura");
  render();
}

function removePending() {
  resetState();
  state.scriptHint = "auto";
  history.replaceState(null, "", "#/nova-leitura");
  render();
  announce("Documento removido.");
}

async function reprocessWith(script) {
  const job = state.job;
  if (!job || busy()) return;
  try {
    const next = await api.reprocess(job.id, script);
    reader.stop();
    state.result = null;
    state.error = null;
    state.job = next;
    state.phase = "processing";
    history.replaceState(null, "", `#/leitura/${next.id}`);
    render();
    announce("Reprocessando o documento com a escrita escolhida.");
    poll();
  } catch (error) {
    toast(error.message, { tone: "error" });
  }
}

export function submitFile(file, source) {
  if (busy()) {
    toast("Já existe um documento em processamento. Aguarde, cancele ou substitua-o.", { tone: "error" });
    return;
  }
  if (camera) { camera.destroy(); camera = null; }
  resetState();
  state.file = { name: file.name || "documento", size: file.size, type: file.type,
    previewUrl: PREVIEWABLE.has(file.type) ? URL.createObjectURL(file) : null };
  state.retryFile = { file, source };
  state.phase = "uploading";
  render();
  announce("Documento recebido. Enviando para o processamento automático.");
  const key = (crypto.randomUUID && crypto.randomUUID()) || `${Date.now()}-${Math.random()}`;
  upload = uploadDocument(file, {
    source, script: state.scriptHint, idempotencyKey: key,
    onProgress: (loaded, total) => { state.uploadProgress = { loaded, total }; renderPanel(); renderProgress(); },
  });
  upload.promise.then((job) => {
    upload = null;
    state.job = job;
    state.phase = "processing";
    if (location.hash !== `#/leitura/${job.id}`) history.replaceState(null, "", `#/leitura/${job.id}`);
    render();
    poll();
  }).catch((error) => {
    upload = null;
    if (error.code === "aborted") return;
    state.phase = "failed";
    state.error = { message: error.message, code: error.code };
    render();
    announce(`Falha: ${error.message}`);
  });
}

async function poll() {
  window.clearTimeout(pollTimer);
  if (!state.job) return;
  const id = state.job.id;
  try {
    const job = await api.job(id);
    if (state.job?.id !== id) return;
    state.job = job;
    state.connectionLost = false;
    if (TERMINAL.has(job.state)) {
      await finish(job);
      return;
    }
    renderProgress();
    renderPanel();
    pollTimer = window.setTimeout(poll, 450);
  } catch (error) {
    if (state.job?.id !== id) return;
    if (error.status === 404) {
      state.phase = "failed";
      state.error = { message: "Tarefa não encontrada no backend.", code: "not_found" };
      render();
      return;
    }
    state.connectionLost = true;
    renderPanel();
    pollTimer = window.setTimeout(poll, 2000);
  }
}

async function finish(job) {
  if (job.state === "cancelled") {
    state.phase = "cancelled";
  } else if (job.result_available) {
    try {
      state.result = await api.result(job.id);
      state.llm = await api.llmStatus().catch(() => null);
      state.phase = "done";
      reader.load(state.result.pages.filter((p) => p.status === "ok").flatMap((p) => p.blocks), state.result.language.language);
      announce(`${STATE_INFO[job.state].label}: ${fmtNumber(state.result.metrics.char_count)} caracteres reconhecidos.`);
    } catch (error) {
      state.phase = "failed";
      state.error = { message: error.message, code: error.code };
    }
  } else {
    state.phase = "failed";
    state.error = job.error ? { message: job.error.message, code: job.error.code } : { message: "O processamento falhou.", code: "failed" };
    announce(`Falha no processamento: ${state.error.message}`);
  }
  render();
  refreshSummary();
}

async function loadJob(id) {
  resetState();
  state.phase = "processing";
  state.job = { id, state: "queued", stage: "received", stage_label: "Carregando…", stages: [], document: { name: "…", size_bytes: 0 } };
  render();
  try {
    const job = await api.job(id);
    state.job = job;
    state.file = { name: job.document.name, size: job.document.size_bytes, type: job.document.media_type, previewUrl: null };
    if (TERMINAL.has(job.state)) await finish(job);
    else { render(); poll(); }
  } catch (error) {
    state.phase = "failed";
    state.error = { message: error.status === 404 ? "Leitura não encontrada. Ela pode ter sido excluída pela política de retenção." : error.message, code: error.code };
    render();
  }
}

async function cancelCurrent({ remove = false } = {}) {
  if (upload) { upload.abort(); upload = null; resetState(); render(); return; }
  const job = state.job;
  if (!job) return;
  try {
    await api.cancel(job.id);
    if (remove) {
      let current = await api.job(job.id);
      for (let i = 0; i < 120 && !TERMINAL.has(current.state); i += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, 250));
        current = await api.job(job.id);
      }
      await api.deleteJob(job.id);
      resetState();
      history.replaceState(null, "", "#/nova-leitura");
      render();
      refreshSummary();
      announce("Documento removido.");
    } else {
      poll();
    }
  } catch (error) {
    toast(error.message, { tone: "error" });
  }
}

function chooseFile() {
  const input = document.getElementById("file-input");
  input.value = "";
  input.click();
}

async function replaceDocument() {
  if (busy()) {
    const ok = await confirmDialog({ title: "Substituir documento?", message: "O processamento atual será cancelado e removido. Em seguida, escolha o novo arquivo.", confirmLabel: "Substituir" });
    if (!ok) return;
    await cancelCurrent({ remove: true });
  }
  chooseFile();
}

async function pasteFromClipboard() {
  if (!navigator.clipboard?.read) {
    toast("Use Ctrl+V para colar uma imagem.", { tone: "error" });
    return;
  }
  try {
    const items = await navigator.clipboard.read();
    for (const item of items) {
      const type = item.types.find((t) => t.startsWith("image/"));
      if (type) {
        const blob = await item.getType(type);
        acceptFile(new File([blob], `colagem-${Date.now()}.${type.split("/")[1] || "png"}`, { type }), "paste");
        return;
      }
    }
    toast("A área de transferência não contém uma imagem.", { tone: "error" });
  } catch {
    toast("Sem permissão para ler a área de transferência. Use Ctrl+V.", { tone: "error" });
  }
}

function onPaste(event) {
  if (!dom || !document.body.contains(dom.root)) return;
  const target = event.target;
  if (target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement) return;
  const file = [...(event.clipboardData?.files || [])][0];
  if (file) {
    event.preventDefault();
    acceptFile(file, "paste");
  }
}

const COPY_VARIANTS = {
  raw: ["raw", "Texto bruto copiado."],
  processed: ["processed", "Texto processado copiado."],
  llm: ["llm_corrected", "Texto revisado por LLM copiado."],
};

function copyText() {
  if (!state.result) return;
  const [key, message] = COPY_VARIANTS[viewer ? viewer.activeVariant() : "processed"] || COPY_VARIANTS.processed;
  const text = state.result.text[key] ?? state.result.text.processed;
  navigator.clipboard.writeText(text)
    .then(() => toast(message))
    .catch(() => toast("Não foi possível copiar o texto.", { tone: "error" }));
}

// Revisão por LLM (Groq): sob demanda, com consentimento explícito a cada documento (ADR-0008).
async function reviewWithLlm(mode) {
  const job = state.job;
  if (!job || !state.result || state.llmBusy) return;
  const ok = await confirmDialog({
    title: "Enviar o texto à Groq para revisão?",
    message: "O texto reconhecido deste documento (nunca a imagem ou o arquivo) será enviado à API Groq, um serviço " +
      "externo, para apontar erros de reconhecimento. Cada correção proposta é validada neste computador; o texto " +
      "bruto e o processado não mudam. O envio fica registrado em Configurações › Serviços remotos.",
    confirmLabel: "Enviar e revisar",
  });
  if (!ok) return;
  state.llmBusy = true;
  state.viewerTab = "llm";
  renderAcquisition();
  try {
    state.result = await api.llmReview(job.id, mode);
    toast(state.result.text.llm_status);
    announce(state.result.text.llm_status);
  } catch (error) {
    toast(error.message, { tone: "error" });
  } finally {
    state.llmBusy = false;
    state.llm = await api.llmStatus().catch(() => state.llm);
    render();
  }
}

// ---------- renderização ----------

function renderDropzone() {
  const limits = state.limits;
  const zone = h("button", { class: "dropzone", type: "button", "aria-describedby": "dz-sub dz-formats",
    "aria-label": "Envie ou capture um documento. Ativar para escolher um arquivo." },
    h("span", { class: "dropzone-icon" }, icon("doc-scan")),
    h("span", { class: "dropzone-title", text: "Envie ou capture um documento" }),
    h("span", { class: "dropzone-sub", id: "dz-sub", text: "Arraste, solte ou cole seu arquivo aqui" }),
    h("span", { class: "formats", id: "dz-formats" },
      (limits ? limits.formats.map((f) => f.label) : ["PNG", "JPG", "BMP", "TIFF", "WEBP", "PDF"]).map((label) => h("span", { class: "format-chip", text: label }))));
  zone.addEventListener("click", chooseFile);
  zone.addEventListener("dragover", (event) => { event.preventDefault(); zone.dataset.drag = "over"; });
  zone.addEventListener("dragleave", () => { delete zone.dataset.drag; });
  zone.addEventListener("drop", (event) => {
    event.preventDefault();
    delete zone.dataset.drag;
    const files = [...(event.dataTransfer?.files || [])];
    if (files.length > 1) toast("Apenas um documento por vez; o primeiro foi usado.");
    if (files[0]) acceptFile(files[0], "upload");
  });
  const note = limits ? `Até ${limits.max_upload_mb} MB · PDF com até ${limits.max_pages} páginas` : "";
  return [
    zone,
    h("div", { class: "acq-actions" },
      button("Escolher arquivo", { icon: "upload", variant: "primary", onClick: chooseFile }),
      button("Câmera", { icon: "camera", onClick: openCamera }),
      button("Colar imagem", { icon: "clipboard", onClick: pasteFromClipboard }),
      h("span", { class: "acq-note", text: note })),
  ];
}

function scriptSelect({ id, value, onChange, includeAuto = true }) {
  const catalog = state.scripts;
  const select = h("select", { class: "select", id, "aria-describedby": `${id}-help` });
  const options = catalog ? catalog.options : [{ key: "auto", label: "Automática (recomendado)", available: true }];
  for (const option of options) {
    if (!includeAuto && option.key === "auto") continue;
    const tag = option.key === "auto" ? "" : !option.available ? " — não instalada"
      : option.validation && option.validation !== "validated" ? ` — ${VALIDATION_LABELS[option.validation]}` : "";
    select.append(h("option", { value: option.key, text: `${option.label}${tag}`, disabled: !option.available,
      selected: option.key === value }));
  }
  select.addEventListener("change", () => onChange(select.value));
  return select;
}

function scriptHelp(id) {
  const catalog = state.scripts;
  let text = "Automática: o sistema identifica a escrita pela imagem antes de ler todas as linhas.";
  if (catalog && !catalog.manual_selection) text = "O motor disponível não oferece escolha de escrita.";
  else if (catalog && catalog.unsupported.length) {
    text += ` Sem reconhecedor instalado: ${catalog.unsupported.map((u) => u.label).join(", ")}.`;
  }
  return h("p", { class: "field-help", id: `${id}-help`, text });
}

function readyCard() {
  const file = state.file;
  const preview = h("div", { class: "ready-preview" });
  if (file.previewUrl) {
    preview.append(h("img", { src: file.previewUrl, alt: `Pré-visualização de ${file.name}` }));
  } else {
    preview.append(icon("doc"), h("span", { class: "ready-preview-note",
      text: (file.type || "").includes("pdf") ? "PDF — páginas exibidas após o reconhecimento" : "Pré-visualização indisponível neste formato" }));
  }
  const select = scriptSelect({ id: "script-select", value: state.scriptHint, onChange: (v) => { state.scriptHint = v; } });
  return h("div", { class: "ready" }, preview,
    h("div", { class: "ready-body" },
      h("p", { class: "doc-name", title: file.name, text: file.name }),
      h("p", { class: "doc-meta" }, file.type ? h("span", { text: file.type.split("/")[1]?.toUpperCase() }) : null,
        h("span", { text: fmtBytes(file.size) }), h("span", { text: { upload: "Arquivo", paste: "Colado", camera: "Câmera" }[state.pending?.source] || "" })),
      h("div", { class: "ready-option" },
        h("label", { class: "field-label", for: "script-select", text: "Escrita do documento" }), select, scriptHelp("script-select")),
      h("div", { class: "acq-actions" },
        button("Reconhecer texto", { icon: "scan", variant: "primary", onClick: startRecognition }),
        button("Substituir", { icon: "replace", onClick: chooseFile }),
        button("Remover", { icon: "trash", variant: "danger", onClick: removePending }))));
}

function openCamera() {
  if (busy()) return;
  resetState();
  state.phase = "camera";
  camera = createCamera({
    onConfirm: (file) => { camera = null; acceptFile(file, "camera"); },
    onClose: () => { camera = null; state.phase = "empty"; render(); },
    onChooseFile: chooseFile,
  });
  render();
  camera.start();
}

function docHeader() {
  const file = state.file || { name: state.job?.document?.name || "Documento", size: state.job?.document?.size_bytes };
  const job = state.job;
  const fmt = job?.document?.extension ? job.document.extension.toUpperCase() : (file.type ? file.type.split("/")[1]?.toUpperCase() : null);
  const pages = job?.document?.page_count;
  const thumbSrc = file.previewUrl || (job && job.documents_available && job.document.page_count ? api.pageImageUrl(job.id, 1) : null);
  const thumb = h("div", { class: "doc-thumb", "aria-hidden": "true" });
  if (thumbSrc && (file.previewUrl || state.phase === "done")) {
    const img = h("img", { src: thumbSrc, alt: "" });
    img.addEventListener("error", () => { clear(thumb); thumb.append(icon("doc")); });
    thumb.append(img);
  } else {
    thumb.append(icon("doc"));
  }
  const actions = busy()
    ? [button("Substituir", { icon: "replace", size: "sm", onClick: replaceDocument }),
       button("Remover", { icon: "trash", size: "sm", variant: "danger", onClick: async () => {
         const ok = await confirmDialog({ title: "Remover documento?", message: "O processamento será cancelado e a tarefa excluída.", confirmLabel: "Remover", danger: true });
         if (ok) cancelCurrent({ remove: true });
       } })]
    : [button("Nova leitura", { icon: "scan", size: "sm", variant: "primary", onClick: newReading })];
  return h("div", { class: "doc-head" }, thumb,
    h("div", { class: "doc-info" },
      h("p", { class: "doc-name", title: file.name, text: file.name }),
      h("p", { class: "doc-meta" }, fmt ? h("span", { text: fmt }) : null, file.size ? h("span", { text: fmtBytes(file.size) }) : null,
        pages ? h("span", { text: `${pages} página(s)` }) : null,
        job ? h("span", { text: `Tarefa ${job.id.slice(0, 8)}` }) : null)),
    h("div", { class: "doc-actions" }, actions));
}

function stepper() {
  const records = new Map((state.job?.stages || []).map((s) => [s.stage, s]));
  return h("ol", { class: "stepper", "aria-label": "Etapas do processamento" }, STEPS.map(([stage, label]) => {
    const record = records.get(stage);
    const status = record ? record.status : "pending";
    const text = { pending: "pendente", running: "em andamento", done: "concluída", skipped: "não executada", failed: "falhou" }[status];
    return h("li", { class: "step", dataset: { status }, title: record?.detail || label },
      h("span", { class: "step-bar", "aria-hidden": "true" }),
      h("span", { class: "step-label", text: label }),
      h("span", { class: "sr-only", text: `: ${text}${record?.detail ? `. ${record.detail}` : ""}` }));
  }));
}

function renderProgress() {
  if (!dom) return;
  clear(dom.progress);
  if (state.phase === "uploading") {
    const p = state.uploadProgress;
    const pct = p && p.total ? p.loaded / p.total : null;
    const meter = h("span", { class: "meter", role: "progressbar", "aria-label": "Envio do arquivo", "aria-valuemin": "0", "aria-valuemax": "100",
      "aria-valuenow": pct === null ? undefined : String(Math.round(pct * 100)) }, h("span"));
    if (pct !== null) meter.firstChild.style.width = `${Math.round(pct * 100)}%`;
    dom.progress.append(h("div", { class: "progress-line" }, h("span", { class: "spinner", "aria-hidden": "true" }), h("strong", { text: "Enviando" }), pct !== null ? meter : null));
    return;
  }
  if (!state.job || state.phase === "empty" || state.phase === "camera") return;
  dom.progress.append(stepper());
  const job = state.job;
  if (state.phase === "processing") {
    const line = h("div", { class: "progress-line" }, h("span", { class: "spinner", "aria-hidden": "true" }), h("strong", { text: job.stage_label }));
    if (job.progress && job.progress.pages_total) {
      const pct = job.progress.pages_done / job.progress.pages_total;
      const meter = h("span", { class: "meter", role: "progressbar", "aria-label": "Páginas processadas", "aria-valuemin": "0",
        "aria-valuemax": String(job.progress.pages_total), "aria-valuenow": String(job.progress.pages_done) }, h("span"));
      meter.firstChild.style.width = `${Math.round(pct * 100)}%`;
      line.append(meter, h("span", { text: `Página ${job.progress.pages_done} de ${job.progress.pages_total}` }));
    } else if (job.state === "queued") {
      line.append(h("span", { text: job.queue_position ? `Na fila (posição ${job.queue_position})` : "Na fila" }));
    }
    dom.progress.append(line);
  } else if (state.phase === "done" && state.result) {
    dom.progress.append(h("div", { class: "progress-line" }, icon("check-circle", "icon icon-sm"),
      h("span", { text: `Processado em ${fmtDuration(state.result.metrics.latency_ms_total)} pelo orquestrador (${state.result.routing.router_version}).` })));
  }
}

function renderAcquisition() {
  if (!dom) return;
  clear(dom.top);
  clear(dom.message);
  clear(dom.viewer);
  if (state.phase === "empty") {
    dom.top.append(...renderDropzone());
  } else if (state.phase === "ready") {
    dom.top.append(readyCard());
  } else if (state.phase === "camera" && camera) {
    dom.top.append(camera.root);
  } else {
    dom.top.append(docHeader());
  }
  if (state.notice) {
    dom.message.append(h("div", { class: `inline-msg ${state.notice.tone === "error" ? "error" : "info"}`, role: "alert" },
      icon("alert", "icon icon-sm"), h("span", { text: state.notice.text })));
  }
  if (state.phase === "failed") {
    dom.message.append(h("div", { class: "inline-msg error", role: "alert" }, icon("alert", "icon icon-sm"),
      h("span", { text: state.error?.message || "Falha no processamento." })));
  }
  if (state.phase === "done" && state.result) {
    if (state.result.status === "partial") {
      dom.message.append(h("div", { class: "inline-msg warn" }, icon("alert", "icon icon-sm"),
        h("span", { text: "Concluído parcialmente: veja as páginas com falha e as limitações no painel de resultado." })));
    }
    viewer = createViewer(state.result, {
      layoutDetail: state.layoutDetail, initialTab: state.viewerTab,
      llm: { status: state.llm, busy: state.llmBusy, onReview: reviewWithLlm },
    });
    dom.viewer.append(viewer.root);
  }
  renderProgress();
}

function renderPanel() {
  if (!dom) return;
  const panel = renderResultPanel(state, {
    reader, tts: { ...tts, hasVoice: tts.hasVoice || localVoices().length > 0 },
    onCancel: () => cancelCurrent(), onCopy: copyText, onStart: startRecognition, onReprocess: reprocessWith,
    scriptSelect,
    onRetry: () => { const retry = state.retryFile; if (retry) submitFile(retry.file, retry.source); },
    onNew: () => { newReading(); chooseFile(); },
  });
  dom.panel.replaceWith(panel);
  dom.panel = panel;
}

function render() {
  renderAcquisition();
  renderPanel();
}

// ---------- montagem ----------

export async function mountReading(main, { jobId } = {}) {
  const top = h("div", { class: "acq-top" });
  const progress = h("div", { class: "acq-progress" });
  const message = h("div");
  const viewerHost = h("div");
  const acq = h("section", { class: "card acq", "aria-label": "Documento" }, top, message, progress, viewerHost);
  const panel = h("aside");
  const root = h("div", {},
    h("div", { class: "page-head" }, h("div", {},
      h("h1", { class: "page-title", tabindex: "-1", text: "Nova leitura" }),
      h("p", { class: "page-desc", text: "Envie, capture ou cole um documento para iniciar o reconhecimento." }))),
    h("div", { class: "reading-grid" }, acq, panel));
  clear(main).append(root);
  dom = { root, top, progress, message, viewer: viewerHost, panel };

  if (!pasteBound) { document.addEventListener("paste", onPaste); pasteBound = true; }
  const input = document.getElementById("file-input");
  input.onchange = () => { const file = input.files?.[0]; if (file) acceptFile(file, "upload"); };

  if (!state.limits) {
    api.limits().then((limits) => {
      state.limits = limits;
      input.accept = limits.accept;
      if (state.phase === "empty") renderAcquisition();
    }).catch(() => {});
    api.capabilities().then((caps) => {
      state.layoutDetail = caps.capabilities.find((c) => c.id === "layout")?.detail || null;
    }).catch(() => {});
  }
  if (!state.scripts) {
    api.scripts().then((catalog) => {
      state.scripts = catalog;
      if (state.phase === "ready" || state.phase === "done") render();
    }).catch(() => {});
  }

  if (jobId) {
    if (state.job?.id !== jobId) { await loadJob(jobId); return; }
  } else if (!busy() && state.phase !== "camera" && state.phase !== "ready") {
    resetState();
    state.scriptHint = "auto";
  }
  if (state.phase === "camera" && !camera) state.phase = "empty";
  render();
}

export function unmountReading() {
  if (camera) { camera.destroy(); camera = null; if (state.phase === "camera") state.phase = "empty"; }
  reader.stop();
  dom = null;
}
