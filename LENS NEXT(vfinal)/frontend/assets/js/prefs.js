// Preferências somente desta interface (tamanho do texto, contraste, movimento, voz, barra lateral, início automático).
// Ficam no navegador; o acesso pode falhar (perfil restrito), então tudo tem valor padrão.

const KEY = "lens-next.prefs.v1";
// autoStart: false → o documento fica em pré-visualização até "Reconhecer texto"; true → reconhece ao receber.
const DEFAULTS = { scale: 1, contrast: "normal", motion: "auto", sidebar: "expanded", voiceURI: "", rate: 1, autoStart: false };

function read() {
  try {
    return { ...DEFAULTS, ...JSON.parse(window.localStorage.getItem(KEY) || "{}") };
  } catch {
    return { ...DEFAULTS };
  }
}

let current = read();

export function getPrefs() {
  return { ...current };
}

export function setPref(name, value) {
  current = { ...current, [name]: value };
  try { window.localStorage.setItem(KEY, JSON.stringify(current)); } catch { /* armazenamento indisponível */ }
  applyPrefs();
}

export function applyPrefs() {
  const root = document.documentElement;
  root.style.setProperty("--scale", String(current.scale));
  root.dataset.contrast = current.contrast;
  if (current.motion === "reduced") root.dataset.motion = "reduced";
  else delete root.dataset.motion;
  const app = document.getElementById("app");
  if (app) app.dataset.sidebar = current.sidebar;
}
