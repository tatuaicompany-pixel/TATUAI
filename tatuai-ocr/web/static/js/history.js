// Histórico real: lista, abre e exclui registros persistidos pelo backend.

import { api, downloadExport } from './api.js';
import {
  $, copyText, describeLanguage, formatLatency, formatTimestamp, hideAlert, percentLabel,
  renderMetaList, setText, showAlert, showToast,
} from './ui.js';

// filter = matéria da pasta aberta (null = todas as leituras).
const state = { items: [], selected: null, filter: null };

// Mesma ordem de ocr_engine/subjects/classifier.py; "Outros" sempre por último.
const SUBJECT_ORDER = [
  'Biologia', 'Química', 'Física', 'Matemática', 'História', 'Geografia', 'Português',
  'Filosofia', 'Sociologia', 'Artes', 'Educação Física', 'Inglês', 'Outros',
];

const subjectName = (item) => item.subject?.subject || 'Outros';

function renderFolders() {
  const box = $('history-folders');
  if (!box) return;
  box.innerHTML = '';
  const counts = new Map();
  state.items.forEach((item) => counts.set(subjectName(item), (counts.get(subjectName(item)) || 0) + 1));
  // Todas as matérias sempre aparecem; as sem leituras ficam apagadas, com 0.
  const folders = [[null, 'Todas', state.items.length]];
  SUBJECT_ORDER.forEach((name) => folders.push([name, name, counts.get(name) || 0]));
  folders.forEach(([value, label, count]) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `folder-chip${value !== null && !count ? ' is-empty' : ''}`;
    btn.setAttribute('aria-pressed', String(state.filter === value));
    const icon = document.createElement('span');
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = value === null ? '🗂️' : '📁';
    const text = document.createElement('span');
    text.textContent = label;
    const badge = document.createElement('span');
    badge.className = 'folder-count';
    badge.textContent = String(count);
    btn.append(icon, text, badge);
    btn.addEventListener('click', () => {
      state.filter = value;
      renderFolders();
      renderList();
    });
    box.appendChild(btn);
  });
}

function renderRecent(items) {
  const list = $('recent-list');
  if (!list) return;
  list.innerHTML = '';
  if (!items.length) {
    const li = document.createElement('li');
    li.className = 'empty';
    li.textContent = 'Sem histórico';
    list.appendChild(li);
    return;
  }
  items.slice(0, 3).forEach((item) => {
    const li = document.createElement('li');
    const name = document.createElement('span');
    name.textContent = item.file_name || 'documento';
    const time = document.createElement('span');
    time.className = 'recent-time';
    time.textContent = formatTimestamp(item.timestamp).slice(0, 16);
    li.append(name, time);
    list.appendChild(li);
  });
}

function renderList() {
  const list = $('history-list');
  if (!list) return;
  list.innerHTML = '';
  if (!state.items.length) {
    const li = document.createElement('li');
    li.className = 'empty';
    li.textContent = 'Nenhuma leitura salva ainda.';
    list.appendChild(li);
    return;
  }
  const visible = state.filter ? state.items.filter((item) => subjectName(item) === state.filter) : state.items;
  if (!visible.length) {
    const li = document.createElement('li');
    li.className = 'empty';
    li.textContent = `Nenhuma leitura de ${state.filter} ainda. Leia um texto dessa matéria pela câmera ou em "Nova leitura".`;
    list.appendChild(li);
    return;
  }
  visible.forEach((item) => {
    const li = document.createElement('li');
    li.className = `history-item${state.selected?.id === item.id ? ' is-active' : ''}`;

    const open = document.createElement('button');
    open.type = 'button';
    open.className = 'history-open';
    const name = document.createElement('div');
    name.className = 'history-name';
    name.textContent = item.file_name || 'documento';
    const sub = document.createElement('div');
    sub.className = 'history-sub';
    const language = item.language?.code && item.language.code !== 'unknown' ? item.language.code : '—';
    const subject = document.createElement('span');
    subject.className = 'history-subject';
    subject.textContent = subjectName(item);
    sub.append(subject, ` • ${formatTimestamp(item.timestamp)} • ${item.character_count || 0} caracteres • idioma ${language}`);
    open.append(name, sub);
    open.addEventListener('click', () => openItem(item.id));

    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'btn btn-sm btn-danger';
    remove.textContent = 'Excluir';
    remove.addEventListener('click', () => deleteItem(item));

    li.append(open, remove);
    list.appendChild(li);
  });
}

export async function loadHistory() {
  try {
    const data = await api.history(200);
    state.items = data.items || [];
    hideAlert('history-alert');
    renderFolders();
    renderList();
    renderRecent(state.items);
    return state.items;
  } catch (err) {
    showAlert('history-alert', err?.message || 'Não foi possível carregar o histórico.');
    return [];
  }
}

function setDetailButtons(enabled) {
  ['history-copy', 'history-docx', 'history-json'].forEach((id) => {
    const btn = $(id);
    if (btn) btn.disabled = !enabled;
  });
}

export async function openItem(id) {
  try {
    const record = await api.historyItem(id);
    state.selected = record;
    setText('history-detail-title', record.file_name || 'documento');
    const legacy = !(record.text || '').trim();
    const target = $('history-detail-text');
    if (target) {
      target.textContent = legacy
        ? `${record.text_preview || ''}\n\n[Registro salvo por uma versão anterior: só o início do texto foi guardado. Refaça a leitura para copiar ou exportar o conteúdo completo.]`.trim()
        : record.text;
    }
    renderMetaList('history-detail-meta', [
      ['Data', formatTimestamp(record.timestamp)],
      ['Matéria', subjectName(record)],
      ['Idioma', describeLanguage(record.language)],
      ['Quality score', percentLabel(record.quality_score, 1)],
      ['Confiança', `${percentLabel(record.engine_confidence, 1)} (${record.confidence_type || 'heuristic'})`],
      ['Motores', (record.motors_used || []).join(', ') || '—'],
      ['Variante', record.variant || '—'],
      ['Páginas', `${record.page_count || 1} de ${record.pages_total || record.page_count || 1}`],
      ['Latência', formatLatency(record.latency_ms)],
      ['Caracteres', String(record.character_count || 0)],
      ['ID', record.id],
    ]);
    setDetailButtons(!legacy);
    renderList();
    if (legacy) {
      showAlert('history-alert',
        'Registro antigo: sem o texto completo salvo, portanto copiar e exportar estão desativados para ele.',
        'info');
    } else {
      hideAlert('history-alert');
    }
  } catch (err) {
    showAlert('history-alert', err?.message || 'Não foi possível abrir o registro.');
  }
}

async function deleteItem(item) {
  const label = item.file_name || 'este registro';
  if (!window.confirm(`Excluir "${label}" do histórico? A remoção é definitiva.`)) return;
  try {
    await api.deleteHistoryItem(item.id);
    if (state.selected?.id === item.id) {
      state.selected = null;
      setText('history-detail-title', 'Nenhum item aberto');
      setText('history-detail-text', 'Clique em um item da lista para abrir o texto completo.');
      renderMetaList('history-detail-meta', []);
      setDetailButtons(false);
    }
    await loadHistory();
    showToast('Registro excluído do arquivo de histórico.', 'success');
  } catch (err) {
    showAlert('history-alert', err?.message || 'Não foi possível excluir.');
  }
}

async function clearAll() {
  if (!state.items.length) {
    showToast('O histórico já está vazio.');
    return;
  }
  if (!window.confirm(`Apagar todas as ${state.items.length} leituras salvas?`)) return;
  try {
    const data = await api.clearHistory();
    state.selected = null;
    setDetailButtons(false);
    setText('history-detail-title', 'Nenhum item aberto');
    setText('history-detail-text', 'Clique em um item da lista para abrir o texto completo.');
    renderMetaList('history-detail-meta', []);
    await loadHistory();
    showToast(`${data.deleted_count} registro(s) removido(s).`, 'success');
  } catch (err) {
    showAlert('history-alert', err?.message || 'Não foi possível limpar o histórico.');
  }
}

export function initHistory() {
  $('history-refresh')?.addEventListener('click', async () => {
    await loadHistory();
    showToast('Histórico atualizado.');
  });
  $('history-clear')?.addEventListener('click', clearAll);
  $('history-copy')?.addEventListener('click', async () => {
    const ok = await copyText(state.selected?.text || '');
    showToast(ok ? 'Copiado ✓' : 'Não foi possível copiar.', ok ? 'success' : 'error');
  });
  $('history-docx')?.addEventListener('click', () => exportSelected('docx'));
  $('history-json')?.addEventListener('click', () => exportSelected('json'));
  setDetailButtons(false);
}

async function exportSelected(fmt) {
  if (!state.selected) return;
  try {
    const info = await downloadExport(fmt, { historyId: state.selected.id, fallbackName: 'historico' });
    showToast(`${info.name} baixado.`, 'success');
  } catch (err) {
    showAlert('history-alert', err?.message || 'Falha ao exportar.');
  }
}
