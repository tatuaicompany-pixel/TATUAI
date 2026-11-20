// Indicador circular do backend: cinza (não verificado), verde (saudável), amarelo (degradado/iniciando),
// vermelho (indisponível). O verde só aparece depois de uma resposta real de /health.

import { api } from "./api.js";
import { button, clear, h } from "./dom.js";
import { fmtTime } from "./format.js";

const STATES = {
  unknown: "ainda não verificado",
  ok: "conectado e saudável",
  degraded: "conectado, com componentes indisponíveis",
  starting: "inicializando",
  down: "indisponível",
};
const CHECK_LABELS = { storage: "Armazenamento", worker: "Fila de processamento", printed_ocr_engine: "Motor de OCR impresso" };
const CHECK_VALUES = { ok: "ok", error: "erro", missing: "ausente" };

let snapshot = { state: "unknown", health: null, checkedAt: null, error: null };
const listeners = new Set();
let timer = null;

export function onHealth(fn) {
  listeners.add(fn);
  fn(snapshot);
  return () => listeners.delete(fn);
}

function render() {
  const dot = document.getElementById("status-dot");
  const tip = document.getElementById("status-tip");
  const text = `Estado do backend: ${STATES[snapshot.state]}`;
  dot.dataset.state = snapshot.state;
  dot.setAttribute("aria-label", text);
  tip.textContent = snapshot.checkedAt ? `${text} · verificado às ${fmtTime(snapshot.checkedAt)}` : text;
  const version = document.getElementById("app-version");
  if (version && snapshot.health) version.textContent = `v${snapshot.health.version}`;
  renderPopover();
  for (const fn of listeners) fn(snapshot);
}

function renderPopover() {
  const pop = document.getElementById("status-popover");
  if (pop.hidden) return;
  clear(pop);
  pop.append(h("p", { class: "popover-title" }, h("span", { class: "dot", "aria-hidden": "true" }), `Backend ${STATES[snapshot.state]}`));
  if (snapshot.health) {
    for (const [key, value] of Object.entries(snapshot.health.checks)) {
      pop.append(h("p", { class: "popover-row" }, h("span", { text: CHECK_LABELS[key] || key }), h("strong", { text: CHECK_VALUES[value] || value })));
    }
    pop.append(h("p", { class: "popover-row" }, h("span", { text: "Versão" }), h("strong", { text: snapshot.health.version })));
  }
  if (snapshot.error) pop.append(h("p", { class: "popover-row" }, h("span", { text: snapshot.error })));
  if (snapshot.checkedAt) pop.append(h("p", { class: "popover-row" }, h("span", { text: "Última verificação" }), h("strong", { text: fmtTime(snapshot.checkedAt) })));
  pop.append(h("div", { class: "popover-actions" }, button("Verificar agora", { size: "sm", icon: "refresh", onClick: () => check() })));
}

export async function check() {
  window.clearTimeout(timer);
  try {
    const health = await api.health();
    snapshot = { state: health.status === "ok" ? "ok" : "degraded", health, checkedAt: new Date(), error: null };
  } catch (error) {
    snapshot = { state: "down", health: null, checkedAt: new Date(), error: error.message };
  }
  render();
  timer = window.setTimeout(check, snapshot.state === "ok" ? 10000 : 3000);
  return snapshot;
}

function heartbeat() {
  if (document.visibilityState === "visible") api.heartbeat().catch(() => {});
}

export function initHealth() {
  const dot = document.getElementById("status-dot");
  const tip = document.getElementById("status-tip");
  const pop = document.getElementById("status-popover");
  const showTip = () => { if (pop.hidden) tip.hidden = false; };
  const hideTip = () => { tip.hidden = true; };
  dot.addEventListener("mouseenter", showTip);
  dot.addEventListener("mouseleave", hideTip);
  dot.addEventListener("focus", showTip);
  dot.addEventListener("blur", hideTip);
  dot.addEventListener("click", () => {
    pop.hidden = !pop.hidden;
    dot.setAttribute("aria-expanded", String(!pop.hidden));
    hideTip();
    renderPopover();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !pop.hidden) { pop.hidden = true; dot.setAttribute("aria-expanded", "false"); dot.focus(); }
  });
  document.addEventListener("click", (event) => {
    if (!pop.hidden && !pop.contains(event.target) && event.target !== dot) { pop.hidden = true; dot.setAttribute("aria-expanded", "false"); }
  });
  render();
  check();
  heartbeat();
  window.setInterval(heartbeat, 20000);
  document.addEventListener("visibilitychange", heartbeat);
}
