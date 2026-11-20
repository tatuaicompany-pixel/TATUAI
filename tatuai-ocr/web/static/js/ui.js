// Helpers de DOM e feedback. Toast só aparece quando algo realmente aconteceu.

export const $ = (id) => document.getElementById(id);

export function setText(id, value) {
  const el = $(id);
  if (el) el.textContent = value;
  return el;
}

export function showToast(message, kind = 'info', timeout = 4000) {
  const stack = $('toast-stack');
  if (!stack) return null;
  const toast = document.createElement('div');
  toast.className = `toast${kind === 'error' ? ' is-error' : kind === 'success' ? ' is-success' : ''}`;
  toast.setAttribute('role', kind === 'error' ? 'alert' : 'status');
  toast.textContent = message;
  stack.appendChild(toast);
  setTimeout(() => toast.remove(), timeout);
  return toast;
}

export function showAlert(id, message, kind = 'error') {
  const el = $(id);
  if (!el) return;
  el.textContent = message;
  el.className = `alert alert-${kind}`;
  el.hidden = !message;
}

export function hideAlert(id) {
  const el = $(id);
  if (el) el.hidden = true;
}

export function formatBytes(bytes) {
  const n = Number(bytes);
  if (!Number.isFinite(n)) return '—';
  const units = ['B', 'KB', 'MB', 'GB'];
  let value = n;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${value.toFixed(i ? 1 : 0)} ${units[i]}`;
}

/** Scores do backend vêm 0–100; confidences às vezes 0–1. Normaliza sem inventar. */
export function toPercent(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return null;
  return n <= 1 ? n * 100 : n;
}

export function percentLabel(value, digits = 0) {
  const pct = toPercent(value);
  return pct == null ? '—' : `${pct.toFixed(digits)}%`;
}

export function formatTimestamp(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatLatency(ms) {
  const n = Number(ms);
  if (!Number.isFinite(n) || n <= 0) return '—';
  return n >= 1000 ? `${(n / 1000).toFixed(1)} s` : `${n.toFixed(0)} ms`;
}

export function describeLanguage(language) {
  if (!language || typeof language !== 'object') return 'Idioma: desconhecido';
  const { code, name, confidence, status } = language;
  if (!code || code === 'unknown') return 'Desconhecido';
  const pct = Math.round(Number(confidence || 0) * 100);
  const label = `${name || code} (${code})`;
  if (status === 'probable' || status === 'low_confidence') return `Provável ${label} — ${pct}%`;
  return `${label} — ${pct}%`;
}

export function renderMetaList(id, rows) {
  const el = $(id);
  if (!el) return;
  el.innerHTML = '';
  rows.forEach(([label, value]) => {
    const li = document.createElement('li');
    const left = document.createElement('span');
    left.textContent = label;
    const right = document.createElement('span');
    right.textContent = value;
    li.append(left, right);
    el.appendChild(li);
  });
}

/** Copia de verdade e só retorna true se o clipboard aceitou. */
export async function copyText(text) {
  if (!text) return false;
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Cai no fallback abaixo (contexto não seguro, permissão negada etc).
  }
  try {
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', 'readonly');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    return ok;
  } catch {
    return false;
  }
}
