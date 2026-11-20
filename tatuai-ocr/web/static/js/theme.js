// Tema real via [data-theme] + CSS variables, persistido em localStorage.

import { $ } from './ui.js';

const STORAGE_KEY = 'tatuai.theme';
const MEDIA = '(prefers-color-scheme: dark)';

export function getPreference() {
  const stored = localStorage.getItem(STORAGE_KEY);
  return stored === 'light' || stored === 'dark' || stored === 'system' ? stored : 'light';
}

export function resolveTheme(preference = getPreference()) {
  if (preference === 'system') {
    return window.matchMedia?.(MEDIA)?.matches ? 'dark' : 'light';
  }
  return preference;
}

export function applyTheme(preference = getPreference()) {
  const theme = resolveTheme(preference);
  document.documentElement.setAttribute('data-theme', theme);
  const toggle = $('theme-toggle');
  if (toggle) {
    toggle.setAttribute('aria-pressed', String(theme === 'dark'));
    toggle.textContent = theme === 'dark' ? 'Tema claro' : 'Tema escuro';
  }
  const select = $('theme-select');
  if (select && select.value !== preference) select.value = preference;
  return theme;
}

export function setPreference(preference) {
  localStorage.setItem(STORAGE_KEY, preference);
  return applyTheme(preference);
}

export function toggleTheme() {
  const next = resolveTheme() === 'dark' ? 'light' : 'dark';
  return setPreference(next);
}

export function initTheme() {
  applyTheme();
  $('theme-toggle')?.addEventListener('click', () => toggleTheme());
  $('theme-select')?.addEventListener('change', (event) => setPreference(event.target.value));
  window.matchMedia?.(MEDIA)?.addEventListener?.('change', () => {
    if (getPreference() === 'system') applyTheme('system');
  });
}
