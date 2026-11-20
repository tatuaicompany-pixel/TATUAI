// Navegação por hash: #nova, #historico, #configuracoes.

import { $ } from './ui.js';

export const SECTIONS = ['nova', 'historico', 'configuracoes'];
const DEFAULT_SECTION = 'nova';
const listeners = new Set();

export function currentSection() {
  const hash = (window.location.hash || '').replace(/^#/, '').split('?')[0];
  return SECTIONS.includes(hash) ? hash : DEFAULT_SECTION;
}

export function onNavigate(callback) {
  listeners.add(callback);
  return () => listeners.delete(callback);
}

function render(section) {
  SECTIONS.forEach((name) => {
    const el = document.getElementById(`section-${name}`);
    if (el) el.hidden = name !== section;
  });
  document.querySelectorAll('.nav-item[data-section]').forEach((item) => {
    if (item.dataset.section === section) {
      item.setAttribute('aria-current', 'page');
    } else {
      item.removeAttribute('aria-current');
    }
  });
  listeners.forEach((callback) => {
    try {
      callback(section);
    } catch (err) {
      console.error('Falha ao reagir à navegação', err);
    }
  });
}

export function navigate(section) {
  const target = SECTIONS.includes(section) ? section : DEFAULT_SECTION;
  if (currentSection() === target) {
    render(target);
    return;
  }
  window.location.hash = `#${target}`;
}

export function initRouter() {
  window.addEventListener('hashchange', () => render(currentSection()));
  render(currentSection());
}

export function initSidebarToggle() {
  const toggle = $('sidebar-toggle');
  if (!toggle) return;
  const KEY = 'tatuai.sidebar';
  const collapsed = localStorage.getItem(KEY) === 'collapsed';
  document.body.classList.toggle('sidebar-collapsed', collapsed);
  toggle.setAttribute('aria-expanded', String(!collapsed));
  toggle.addEventListener('click', () => {
    const isCollapsed = document.body.classList.toggle('sidebar-collapsed');
    toggle.setAttribute('aria-expanded', String(!isCollapsed));
    localStorage.setItem(KEY, isCollapsed ? 'collapsed' : 'expanded');
  });
}
