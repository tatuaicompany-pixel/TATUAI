// Fluxo central: selecionar arquivo -> validar -> POST /api/ocr -> renderizar.

import { api, ApiError, downloadExport, downloadTextFile } from './api.js';
import {
  $, copyText, describeLanguage, formatBytes, formatLatency, hideAlert, percentLabel,
  setText, showAlert, showToast, toPercent,
} from './ui.js';

const MAX_MB = 25;
const ALLOWED_EXT = /\.(pdf|tif|tiff|jpg|jpeg|png|bmp|webp)$/i;
const RESULT_BUTTONS = ['copy-btn', 'download-txt-btn', 'speak-btn', 'export-docx-btn', 'export-json-btn'];

const state = {
  file: null,
  previewUrl: null,
  report: null,
  running: false,
  activePage: 0,
};

let onCompleted = () => {};

function stem(name) {
  return String(name || 'ocr').replace(/\.[^.]+$/, '') || 'ocr';
}

function setResultButtons(enabled) {
  RESULT_BUTTONS.forEach((id) => {
    const btn = $(id);
    if (btn) btn.disabled = !enabled;
  });
  const speak = $('speak-btn');
  if (speak && enabled && !('speechSynthesis' in window)) {
    speak.disabled = true;
    speak.title = 'Este navegador não expõe speechSynthesis.';
  }
}

function updateExtractButton() {
  const btn = $('extract-btn');
  if (!btn) return;
  btn.disabled = state.running || !state.file;
  setText('extract-label', state.running ? 'Processando…' : 'Extrair texto');
  if (state.running) {
    setText('extract-help', state.file?.name?.toLowerCase().endsWith('.pdf')
      ? 'Processando o PDF página por página. Isso pode levar alguns minutos.'
      : 'Processando documento no motor OCR…');
  } else if (state.file) {
    setText('extract-help', 'Pronto. Clique para iniciar o reconhecimento.');
  } else {
    setText('extract-help', 'Selecione um documento para habilitar a extração.');
  }
}

function clearPreviewUrl() {
  if (state.previewUrl) {
    URL.revokeObjectURL(state.previewUrl);
    state.previewUrl = null;
  }
}

export function clearFile() {
  clearPreviewUrl();
  state.file = null;
  const preview = $('preview');
  if (preview) preview.hidden = true;
  const input = $('file-input');
  if (input) input.value = '';
  const camera = $('camera-input');
  if (camera) camera.value = '';
  setText('upload-hint', 'Nenhum arquivo selecionado.');
  updateExtractButton();
}

export function selectFile(file) {
  if (!file) return false;
  hideAlert('result-alert');
  const validExtension = ALLOWED_EXT.test(file.name || '');
  const validType = (file.type || '').startsWith('image/') || file.type === 'application/pdf';
  if (!validExtension && !validType) {
    showAlert('result-alert', 'Formato não suportado. Use PDF, TIFF, JPG, PNG, BMP ou WEBP.');
    showToast('Formato não suportado.', 'error');
    return false;
  }
  if (!file.size) {
    showAlert('result-alert', 'O arquivo está vazio (0 bytes).');
    return false;
  }
  if (file.size > MAX_MB * 1024 * 1024) {
    showAlert('result-alert', `O arquivo tem ${formatBytes(file.size)} e o limite é ${MAX_MB} MB.`);
    return false;
  }

  clearPreviewUrl();
  state.file = file;
  const preview = $('preview');
  const image = $('preview-image');
  if (image) {
    if ((file.type || '').startsWith('image/')) {
      state.previewUrl = URL.createObjectURL(file);
      image.src = state.previewUrl;
    } else {
      image.src = 'assets/document.svg';
    }
  }
  setText('preview-name', file.name || 'documento');
  setText('preview-info', `${formatBytes(file.size)} • ${file.type || 'tipo não informado'}`);
  if (preview) preview.hidden = false;
  setText('upload-hint', `${file.name} pronto para OCR.`);
  updateExtractButton();
  return true;
}

function renderPages(report) {
  const tabs = $('page-tabs');
  if (!tabs) return;
  tabs.innerHTML = '';
  const pages = Array.isArray(report.pages) ? report.pages : [];
  if (pages.length < 2) {
    tabs.hidden = true;
    return;
  }
  tabs.hidden = false;
  const makeTab = (label, index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'page-tab';
    button.textContent = label;
    button.setAttribute('role', 'tab');
    button.setAttribute('aria-selected', String(state.activePage === index));
    button.addEventListener('click', () => {
      state.activePage = index;
      renderText(report);
      renderPages(report);
    });
    return button;
  };
  tabs.appendChild(makeTab('Tudo', 0));
  pages.forEach((page, i) => tabs.appendChild(makeTab(`Página ${page.index ?? i + 1}`, i + 1)));
}

function renderText(report) {
  const target = $('result-text');
  if (!target) return;
  if ($('output-select')?.value === 'json') {
    target.textContent = JSON.stringify(report, null, 2);
    return;
  }
  const pages = Array.isArray(report.pages) ? report.pages : [];
  if (state.activePage > 0 && pages[state.activePage - 1]) {
    target.textContent = pages[state.activePage - 1].text || 'Página sem texto reconhecido.';
    return;
  }
  target.textContent = report.text || 'Nenhum texto reconhecido nesta imagem.';
}

// Resultado dos motores LENS NEXT: página única (report.lens) ou documento (report.lens.pages[]).
function lensPages(report) {
  const lens = report.lens || {};
  if (Array.isArray(lens.pages)) return lens.pages;
  return lens.status ? [lens] : [];
}

function describeMotor(report) {
  const motor = report.selected_motor || report.primary_engine || '—';
  if (motor !== 'lens_next') return motor;
  const page = lensPages(report).find((p) => p.status === 'ok');
  return page?.engine?.name ? `LENS NEXT · ${page.engine.name}` : 'LENS NEXT';
}

const SCRIPT_STATUS = {
  identified: 'identificada',
  ambiguous: 'ambígua',
  undetermined: 'indeterminada',
  no_text: 'sem texto',
  manual: 'escolha manual',
};

function describeSubject(subject) {
  if (!subject?.subject) return '—';
  if (subject.subject === 'Outros') return 'Outros (matéria não identificada)';
  const pct = Math.round((subject.confidence || 0) * 100);
  return `${subject.subject} · confiança ${pct}%`;
}

function describeScript(report) {
  const labels = [];
  let status = '';
  for (const page of lensPages(report)) {
    const detection = page.script_detection;
    if (!detection || !detection.script_label) continue;
    if (!labels.includes(detection.script_label)) labels.push(detection.script_label);
    status = status || SCRIPT_STATUS[detection.status] || detection.status || '';
  }
  if (!labels.length) return '—';
  return status ? `${labels.join(', ')} (${status})` : labels.join(', ');
}

function describePagePrep(report) {
  const notes = [];
  for (const page of lensPages(report)) {
    for (const step of page.preprocessing?.steps || []) {
      if (!notes.includes(step)) notes.push(step);
    }
    if (page.handwriting?.status === 'detected' && !notes.includes('possível manuscrito detectado')) {
      notes.push('possível manuscrito detectado');
    }
  }
  if (notes.length) return notes.join(' · ');
  return lensPages(report).length ? 'nenhum ajuste necessário' : '—';
}

export function renderReport(report) {
  state.report = report;
  state.activePage = 0;
  const chars = Number(report.character_count ?? (report.text || '').length ?? 0);
  const quality = report.final_quality_score ?? report.quality_score;
  const confidence = report.calibrated_confidence ?? report.engine_confidence;

  setText('result-kicker', 'Resultado OCR');
  setText('result-title', report.request_file_name || report.image_name || 'Documento processado');
  setText('result-char-count', `${chars.toLocaleString('pt-BR')} caracteres`);
  renderPages(report);
  renderText(report);

  setText('result-status', report.cache_status === 'HIT' ? 'Concluído (resultado em cache)' : 'Concluído');
  setText('result-language', describeLanguage(report.language));
  setText('result-quality', percentLabel(quality, 1));
  setText('result-confidence', percentLabel(confidence, 1));
  setText('result-confidence-type', report.confidence_type || 'heuristic');
  setText('result-selected-motor', describeMotor(report));
  setText('result-motors', (report.motors_used || []).join(', ') || report.engine_used || '—');
  setText('result-subject', describeSubject(report.subject));
  setText('result-script', describeScript(report));
  setText('result-page-prep', describePagePrep(report));
  setText('result-variants', (report.variants_used || []).join(', ') || report.selected_variant || '—');
  const pageLabel = report.pdf_truncated
    ? `${report.page_count} de ${report.pages_total} páginas (limite do servidor)`
    : `${report.page_count || 1} de ${report.pages_total || report.page_count || 1}`;
  setText('result-pages', pageLabel);
  setText('result-latency', formatLatency(report.latency_ms ?? report.actual_latency_ms));
  setText('result-cache', report.cache_status || '—');

  const accuracy = toPercent(confidence);
  setText('sidebar-accuracy', accuracy == null ? '--' : `${accuracy.toFixed(1)}%`);
  setText('sidebar-accuracy-caption', `Qualidade ${percentLabel(quality, 1)} • ${report.request_file_name || 'documento'}`);

  if (report.pdf_truncated) {
    showAlert('result-alert', `Atenção: o PDF tem ${report.pages_total} páginas e apenas as ${report.page_count} primeiras foram processadas.`, 'info');
  } else if (!report.text) {
    showAlert('result-alert', 'O OCR não reconheceu texto neste documento. Tente outra imagem ou a estratégia "Máxima precisão".', 'info');
  } else {
    hideAlert('result-alert');
  }
  setResultButtons(true);
  onCompleted(report);
}

async function extract() {
  if (state.running || !state.file) return;
  state.running = true;
  updateExtractButton();
  hideAlert('result-alert');
  setText('result-kicker', 'Processando');
  setText('result-title', state.file.name);
  setText('result-status', 'Enviando ao backend…');
  const target = $('result-text');
  if (target) target.textContent = 'O motor está analisando pré-processamentos e consenso. Aguarde.';

  try {
    const report = await api.ocr(state.file, {
      strategy: $('strategy-select')?.value || 'balanced',
      languages: $('language-select')?.value || 'pt,en',
    });
    renderReport(report);
    showToast('Leitura concluída e salva no histórico.', 'success');
  } catch (err) {
    const message = err instanceof ApiError ? err.message : (err?.message || 'Falha inesperada no OCR.');
    setText('result-kicker', 'Erro');
    setText('result-title', 'Não foi possível concluir a leitura');
    setText('result-status', err instanceof ApiError ? `${err.code} (HTTP ${err.status || '—'})` : 'Falha local');
    if (target) target.textContent = message;
    showAlert('result-alert', message);
    showToast(message, 'error', 6000);
    setResultButtons(false);
  } finally {
    state.running = false;
    updateExtractButton();
  }
}

function currentText() {
  const pages = Array.isArray(state.report?.pages) ? state.report.pages : [];
  if (state.activePage > 0 && pages[state.activePage - 1]) return pages[state.activePage - 1].text || '';
  return state.report?.text || '';
}

async function handleExport(fmt) {
  if (!state.report) return;
  try {
    const info = await downloadExport(fmt, {
      historyId: state.report.history_id,
      fallbackName: stem(state.report.request_file_name),
    });
    showToast(`${info.name} baixado (${formatBytes(info.size)}).`, 'success');
  } catch (err) {
    const message = err?.message || 'Falha ao exportar.';
    showAlert('result-alert', message);
    showToast(message, 'error', 6000);
  }
}

async function pasteFromClipboard() {
  if (!navigator.clipboard?.read) {
    showToast('Este navegador não permite ler a área de transferência. Use Ctrl+V sobre a página.', 'error', 6000);
    return;
  }
  try {
    const items = await navigator.clipboard.read();
    for (const item of items) {
      const type = item.types.find((t) => t.startsWith('image/'));
      if (!type) continue;
      const blob = await item.getType(type);
      const ext = type.split('/')[1] || 'png';
      selectFile(new File([blob], `colado.${ext}`, { type }));
      showToast('Imagem colada da área de transferência.', 'success');
      return;
    }
    showToast('Não há imagem na área de transferência.', 'error');
  } catch (err) {
    showToast('Permissão de leitura da área de transferência negada. Use Ctrl+V sobre a página.', 'error', 6000);
  }
}

export function initOcr({ onResult } = {}) {
  onCompleted = onResult || (() => {});
  const input = $('file-input');
  const camera = $('camera-input');
  const zone = $('drop-zone');

  $('upload-btn')?.addEventListener('click', () => input?.click());
  $('camera-btn')?.addEventListener('click', () => {
    if (!camera) return;
    camera.click();
    // Sem permissão/hardware o input simplesmente não retorna arquivo; avisamos ao cancelar.
    setTimeout(() => {
      if (!camera.files?.length && !state.file) {
        setText('upload-hint', 'Nenhuma captura recebida. Se a câmera estiver bloqueada, use "Escolher arquivo".');
      }
    }, 1500);
  });
  $('paste-btn')?.addEventListener('click', pasteFromClipboard);
  $('clear-file-btn')?.addEventListener('click', () => {
    clearFile();
    showToast('Arquivo removido.');
  });

  input?.addEventListener('change', (event) => selectFile(event.target.files?.[0]));
  camera?.addEventListener('change', (event) => selectFile(event.target.files?.[0]));

  zone?.addEventListener('click', () => input?.click());
  zone?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      input?.click();
    }
  });
  ['dragenter', 'dragover'].forEach((name) =>
    zone?.addEventListener(name, (event) => {
      event.preventDefault();
      zone.classList.add('dragover');
    }));
  ['dragleave', 'dragend'].forEach((name) =>
    zone?.addEventListener(name, () => zone.classList.remove('dragover')));
  zone?.addEventListener('drop', (event) => {
    event.preventDefault();
    zone.classList.remove('dragover');
    selectFile(event.dataTransfer?.files?.[0]);
  });

  window.addEventListener('paste', (event) => {
    const item = [...(event.clipboardData?.items || [])].find((i) => i.type.startsWith('image/'));
    if (!item) return;
    const file = item.getAsFile();
    if (file && selectFile(file)) showToast('Imagem colada.', 'success');
  });

  $('extract-btn')?.addEventListener('click', extract);
  $('output-select')?.addEventListener('change', () => {
    if (state.report) renderText(state.report);
  });

  $('copy-btn')?.addEventListener('click', async () => {
    const ok = await copyText(currentText());
    showToast(ok ? 'Copiado ✓' : 'Não foi possível copiar. Selecione o texto manualmente.', ok ? 'success' : 'error');
  });
  $('download-txt-btn')?.addEventListener('click', () => {
    try {
      const size = downloadTextFile(currentText(), `${stem(state.report?.request_file_name)}.txt`);
      showToast(`TXT baixado (${formatBytes(size)}).`, 'success');
    } catch (err) {
      showToast(err?.message || 'Nada para baixar.', 'error');
    }
  });
  $('speak-btn')?.addEventListener('click', () => {
    if (!('speechSynthesis' in window)) {
      showToast('Leitura em voz alta não suportada neste navegador.', 'error');
      return;
    }
    const text = currentText();
    if (!text) return;
    if (window.speechSynthesis.speaking) {
      window.speechSynthesis.cancel();
      showToast('Leitura interrompida.');
      return;
    }
    const utterance = new SpeechSynthesisUtterance(text.slice(0, 4000));
    utterance.lang = state.report?.language?.code === 'en' ? 'en-US' : 'pt-BR';
    window.speechSynthesis.speak(utterance);
    showToast('Lendo o texto em voz alta.');
  });
  $('export-docx-btn')?.addEventListener('click', () => handleExport('docx'));
  $('export-json-btn')?.addEventListener('click', () => handleExport('json'));

  setResultButtons(false);
  updateExtractButton();
}
