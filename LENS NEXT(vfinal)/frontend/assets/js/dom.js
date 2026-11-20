// Utilitários de DOM. Todo texto vindo do backend entra via textContent (nunca innerHTML).

const SVG_NS = "http://www.w3.org/2000/svg";

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key === "dataset") Object.assign(el.dataset, value);
    else if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2), value);
    else if (value === true) el.setAttribute(key, "");
    else el.setAttribute(key, String(value));
  }
  append(el, children);
  return el;
}

export function append(parent, children) {
  for (const child of children.flat(Infinity)) {
    if (child === undefined || child === null || child === false) continue;
    parent.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return parent;
}

export function icon(name, cls = "icon") {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", cls);
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `/assets/icons.svg#i-${name}`);
  svg.append(use);
  return svg;
}

export function svgEl(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, String(value));
  return el;
}

export function clear(el) {
  while (el.firstChild) el.firstChild.remove();
  return el;
}

export function button(label, { icon: iconName, variant = "", size = "", onClick, disabled, title, ariaLabel, type = "button" } = {}) {
  const cls = ["btn", variant && `btn-${variant}`, size && `btn-${size}`, !label && "btn-icon"].filter(Boolean).join(" ");
  const el = h("button", { class: cls, type, title, "aria-label": ariaLabel || (!label ? title : undefined) });
  if (iconName) el.append(icon(iconName, "icon icon-sm"));
  if (label) el.append(h("span", { text: label }));
  if (disabled) el.disabled = true;
  if (onClick) el.addEventListener("click", onClick);
  return el;
}

export function announce(message) {
  const region = document.getElementById("announcer");
  if (!region) return;
  region.textContent = "";
  window.setTimeout(() => { region.textContent = message; }, 30);
}

export function toast(message, { tone = "info", timeout = 4200 } = {}) {
  const host = document.getElementById("toasts");
  if (!host) return;
  const el = h("div", { class: `toast ${tone === "error" ? "error" : ""}`, role: tone === "error" ? "alert" : "status" },
    icon(tone === "error" ? "alert" : "check-circle", "icon icon-sm"), h("span", { text: message }));
  host.append(el);
  window.setTimeout(() => el.remove(), timeout);
}

export function confirmDialog({ title, message, confirmLabel = "Confirmar", cancelLabel = "Cancelar", danger = false }) {
  return new Promise((resolve) => {
    const dialog = h("dialog", { class: "modal", "aria-labelledby": "dlg-title" });
    const confirm = button(confirmLabel, { variant: danger ? "danger" : "primary" });
    const cancel = button(cancelLabel);
    dialog.append(
      h("div", { class: "modal-body" }, h("h2", { id: "dlg-title", text: title }), h("p", { text: message })),
      h("div", { class: "modal-actions" }, cancel, confirm),
    );
    const done = (value) => { dialog.close(); dialog.remove(); resolve(value); };
    confirm.addEventListener("click", () => done(true));
    cancel.addEventListener("click", () => done(false));
    dialog.addEventListener("cancel", (event) => { event.preventDefault(); done(false); });
    document.body.append(dialog);
    dialog.showModal();
    cancel.focus();
  });
}
