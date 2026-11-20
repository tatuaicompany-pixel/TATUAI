// Cliente único da API. Nenhum outro módulo monta URL de backend.

const STORAGE_KEY = 'tatuai.apiBase';
const DEFAULT_PORT = '8000';

function normalize(url) {
  return String(url || '').trim().replace(/\/+$/, '');
}

function detectApiBase() {
  if (typeof window.__TATUAI_API_BASE__ === 'string' && window.__TATUAI_API_BASE__) {
    return normalize(window.__TATUAI_API_BASE__);
  }
  const stored = localStorage.getItem(STORAGE_KEY);
  if (stored) return normalize(stored);

  const { protocol, hostname, port, origin } = window.location;
  // Servido pelo próprio FastAPI: mesma origem.
  if (port === DEFAULT_PORT) return normalize(origin);
  // Servido por Live Server (:5500) ou aberto via file://: aponta para o uvicorn.
  const host = hostname || '127.0.0.1';
  const scheme = protocol === 'https:' ? 'https:' : 'http:';
  return `${scheme}//${host}:${DEFAULT_PORT}`;
}

let apiBase = detectApiBase();

export function getApiBase() {
  return apiBase;
}

export function getDefaultApiBase() {
  const { protocol, hostname, port, origin } = window.location;
  if (port === DEFAULT_PORT) return normalize(origin);
  const scheme = protocol === 'https:' ? 'https:' : 'http:';
  return `${scheme}//${hostname || '127.0.0.1'}:${DEFAULT_PORT}`;
}

export function setApiBase(url) {
  const clean = normalize(url);
  if (!/^https?:\/\/.+/i.test(clean)) {
    throw new ApiError('Informe uma URL http(s) válida.', { code: 'INVALID_API_BASE' });
  }
  apiBase = clean;
  localStorage.setItem(STORAGE_KEY, clean);
  return apiBase;
}

export function resetApiBase() {
  localStorage.removeItem(STORAGE_KEY);
  apiBase = detectApiBase();
  return apiBase;
}

export class ApiError extends Error {
  constructor(message, { status = 0, code = 'ERROR' } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

// Mensagens por status. O backend devolve {error, code, message}; se não vier,
// caímos nestes textos em vez de mostrar "undefined".
const STATUS_MESSAGES = {
  400: 'Arquivo inválido ou parâmetro incorreto.',
  404: 'Recurso não encontrado no backend.',
  413: 'Arquivo maior do que o limite aceito pelo servidor.',
  415: 'Formato de arquivo não suportado.',
  422: 'Conteúdo do arquivo inválido.',
  500: 'Erro interno no servidor OCR.',
  503: 'Motor OCR indisponível.',
};

async function parseError(response) {
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  const message =
    payload?.message ||
    (typeof payload?.detail === 'string' ? payload.detail : null) ||
    STATUS_MESSAGES[response.status] ||
    `Erro HTTP ${response.status}.`;
  return new ApiError(message, { status: response.status, code: payload?.code || `HTTP_${response.status}` });
}

async function request(path, { method = 'GET', body, headers, signal, expect = 'json' } = {}) {
  const url = `${apiBase}${path}`;
  let response;
  try {
    response = await fetch(url, { method, body, headers, signal });
  } catch (err) {
    if (err?.name === 'AbortError') throw err;
    throw new ApiError(
      `Não foi possível falar com o backend em ${apiBase}. Ele está rodando? (CORS ou rede)`,
      { code: 'NETWORK_ERROR' },
    );
  }
  if (!response.ok) throw await parseError(response);
  if (expect === 'blob') return response;
  if (expect === 'none') return null;
  return response.json();
}

export const api = {
  health: (signal) => request('/api/health', { signal }),

  ocr: (file, { strategy = 'balanced', languages = 'pt,en', gpu = false, signal } = {}) => {
    const form = new FormData();
    form.append('file', file);
    form.append('strategy', strategy);
    form.append('languages', languages);
    form.append('gpu', String(gpu));
    return request('/api/ocr', { method: 'POST', body: form, signal });
  },

  history: (limit = 30) => request(`/api/history?limit=${encodeURIComponent(limit)}`),
  historyItem: (id) => request(`/api/history/${encodeURIComponent(id)}`),
  deleteHistoryItem: (id) => request(`/api/history/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  clearHistory: () => request('/api/history', { method: 'DELETE' }),

  exportResponse: (fmt, { historyId } = {}) =>
    request(`/api/export/${encodeURIComponent(fmt)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(historyId ? { history_id: historyId } : {}),
      expect: 'blob',
    }),
};

function filenameFromHeaders(response, fallback) {
  const disposition = response.headers.get('Content-Disposition') || '';
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
  return match ? decodeURIComponent(match[1]) : fallback;
}

/** Baixa de verdade o binário produzido pelo backend e valida o que chegou. */
export async function downloadExport(fmt, { historyId, fallbackName = 'ocr' } = {}) {
  const response = await api.exportResponse(fmt, { historyId });
  const blob = await response.blob();
  if (!blob.size) {
    throw new ApiError('O servidor devolveu um arquivo vazio.', { code: 'EMPTY_EXPORT' });
  }
  const name = filenameFromHeaders(response, `${fallbackName}.${fmt}`);
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = name;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return { name, size: blob.size, type: blob.type || response.headers.get('Content-Type') || '' };
}

export function downloadTextFile(text, filename) {
  if (!text) throw new ApiError('Nada para baixar.', { code: 'EMPTY_TEXT' });
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return blob.size;
}
