// Bootstrap: liga tema, rotas, OCR, histórico e health check. Um listener por controle.

import { api, ApiError, getApiBase, getDefaultApiBase, resetApiBase, setApiBase } from './api.js';
import { $, renderMetaList, setText, showAlert, showToast } from './ui.js';
import { initHistory, loadHistory } from './history.js';
import { initOcr } from './ocr.js';
import { initRouter, initSidebarToggle, onNavigate } from './router.js';
import { initTheme } from './theme.js';

function setBackendStatus(kind, label) {
  const pill = $('backend-status');
  if (!pill) return;
  pill.className = `pill is-${kind}`;
  pill.textContent = label;
}

function renderEngines(health) {
  const rows = Object.entries(health.backends || {}).map(([name, info]) => [
    name,
    info.available ? `disponível${info.detail ? ` — ${info.detail}` : ''}` : `indisponível${info.detail ? ` — ${info.detail}` : ''}`,
  ]);
  rows.unshift(['Motor primário', health.primary_engine || '—']);
  rows.push(['Fallback ativo', health.fallback_engine || 'nenhum']);
  rows.push(['Limite de upload', `${health.max_upload_mb} MB`]);
  rows.push(['Páginas de PDF', String(health.max_pdf_pages)]);
  renderMetaList('engines-list', rows.length ? rows : [['Sem dados', '—']]);
  setText('language-method', health.language_detection?.method || '—');
  setText('language-supported', (health.language_detection?.supported || []).join(', ') || '—');
  setText('app-version', `v${health.engine_version || '—'}`);
}

async function checkHealth({ quiet = true } = {}) {
  setBackendStatus('checking', 'Verificando backend…');
  setText('api-base-label', getApiBase());
  try {
    const health = await api.health();
    const easyocr = health.backends?.easyocr?.available;
    setBackendStatus('online', `Backend conectado • ${easyocr ? 'EasyOCR pronto' : 'EasyOCR indisponível'}`);
    renderEngines(health);
    if (!quiet) showToast(`Backend ${getApiBase()} respondeu.`, 'success');
    return health;
  } catch (err) {
    setBackendStatus('offline', 'Backend indisponível');
    renderMetaList('engines-list', [['Backend', 'sem resposta']]);
    const message = err instanceof ApiError ? err.message : 'Backend inacessível.';
    if (!quiet) showToast(message, 'error', 7000);
    showAlert('api-base-alert', `${message} Inicie o uvicorn e clique em "Reverificar".`, 'error');
    return null;
  }
}

function initSettings() {
  const input = $('api-base-input');
  if (input) input.value = getApiBase();

  $('api-base-save')?.addEventListener('click', async () => {
    try {
      const saved = setApiBase(input?.value || '');
      if (input) input.value = saved;
      showAlert('api-base-alert', `Testando ${saved}…`, 'info');
      const health = await checkHealth({ quiet: false });
      showAlert('api-base-alert', health ? `Conectado a ${saved}.` : `Sem resposta de ${saved}.`, health ? 'success' : 'error');
      if (health) await loadHistory();
    } catch (err) {
      showAlert('api-base-alert', err?.message || 'URL inválida.', 'error');
    }
  });

  $('api-base-reset')?.addEventListener('click', async () => {
    const base = resetApiBase();
    if (input) input.value = base;
    showAlert('api-base-alert', `Restaurado para o padrão ${getDefaultApiBase()}.`, 'info');
    await checkHealth({ quiet: false });
    await loadHistory();
  });

  $('health-refresh')?.addEventListener('click', () => checkHealth({ quiet: false }));
}

async function bootstrap() {
  initTheme();
  initSidebarToggle();
  initRouter();
  initSettings();
  initHistory();
  initOcr({ onResult: () => loadHistory() });

  onNavigate((section) => {
    if (section === 'historico') loadHistory();
  });

  const health = await checkHealth();
  if (health) await loadHistory();
}

bootstrap().catch((err) => {
  console.error('Falha ao iniciar a interface', err);
  setBackendStatus('offline', 'Falha ao iniciar a interface');
});
