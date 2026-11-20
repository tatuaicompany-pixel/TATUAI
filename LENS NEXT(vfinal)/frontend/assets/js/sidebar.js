// Barra lateral: navegação, recolhimento e painéis com dados reais do backend (/system/summary).

import { api } from "./api.js";
import { clear, h } from "./dom.js";
import { fmtNumber, fmtPercent, fmtRelative, LANGUAGE_NAMES, STATE_INFO } from "./format.js";
import { getPrefs, setPref } from "./prefs.js";

export function setActiveRoute(route) {
  for (const link of document.querySelectorAll(".nav-item")) {
    if (link.dataset.route === route) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

export async function refreshSummary() {
  const lastValue = document.getElementById("sb-last-value");
  const lastSub = document.getElementById("sb-last-sub");
  const histValue = document.getElementById("sb-hist-value");
  const histSub = document.getElementById("sb-hist-sub");
  try {
    const summary = await api.summary();
    clear(lastValue);
    if (summary.last) {
      const info = STATE_INFO[summary.last.state] || { label: summary.last.state, tone: "muted" };
      lastValue.append(h("span", { class: `badge badge-${info.tone}` }, h("span", { class: "dot" }), info.label));
      const parts = [];
      if (summary.last.engine_confidence !== null) parts.push(`confiança ${fmtPercent(summary.last.engine_confidence)}`);
      if (summary.last.language) parts.push(LANGUAGE_NAMES[summary.last.language] || summary.last.language);
      parts.push(fmtRelative(summary.last.completed_at));
      lastSub.textContent = parts.filter(Boolean).join(" · ");
    } else {
      lastValue.textContent = "Nenhuma";
      lastSub.textContent = "Nenhuma leitura executada";
    }
    histValue.textContent = summary.history_count === 1 ? "1 documento" : `${fmtNumber(summary.history_count)} documentos`;
    histSub.textContent = summary.active_jobs ? `${summary.active_jobs} em processamento` : "Leituras neste computador";
  } catch {
    lastValue.textContent = "—";
    lastSub.textContent = "Backend indisponível";
    histValue.textContent = "—";
  }
}

export function initSidebar() {
  const btn = document.getElementById("collapse-btn");
  const sync = () => {
    const collapsed = getPrefs().sidebar === "collapsed";
    btn.setAttribute("aria-expanded", String(!collapsed));
    btn.setAttribute("aria-label", collapsed ? "Expandir barra lateral" : "Recolher barra lateral");
    btn.title = collapsed ? "Expandir barra lateral" : "Recolher barra lateral";
  };
  btn.addEventListener("click", () => {
    setPref("sidebar", getPrefs().sidebar === "collapsed" ? "expanded" : "collapsed");
    sync();
  });
  sync();
  refreshSummary();
  window.setInterval(refreshSummary, 30000);
}
