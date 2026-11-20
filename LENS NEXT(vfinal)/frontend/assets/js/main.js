// Inicialização e roteamento por hash: #/nova-leitura, #/leitura/<id>, #/historico, #/configuracoes[/<seção>].

import { initHealth } from "./health.js";
import { applyPrefs } from "./prefs.js";
import { initSidebar, refreshSummary, setActiveRoute } from "./sidebar.js";
import { mountHistory } from "./views/history.js";
import { mountReading, unmountReading } from "./views/reading.js";
import { mountSettings } from "./views/settings.js";

const TITLES = { "nova-leitura": "Nova leitura", historico: "Histórico", configuracoes: "Configurações" };
let currentView = null;

function parse() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "leitura" && /^[0-9a-f]{32}$/.test(parts[1] || "")) return { route: "nova-leitura", jobId: parts[1] };
  if (parts[0] === "historico") return { route: "historico" };
  if (parts[0] === "configuracoes") return { route: "configuracoes", section: parts[1] };
  return { route: "nova-leitura" };
}

async function route() {
  const main = document.getElementById("main");
  const target = parse();
  if (currentView === "nova-leitura" && target.route !== "nova-leitura") unmountReading();
  currentView = target.route;
  setActiveRoute(target.route);
  document.title = `${TITLES[target.route]} · LENS NEXT`;
  if (target.route === "historico") await mountHistory(main);
  else if (target.route === "configuracoes") await mountSettings(main, { section: target.section });
  else await mountReading(main, { jobId: target.jobId });
  const heading = main.querySelector(".page-title");
  if (heading && document.activeElement && document.activeElement !== document.body && !main.contains(document.activeElement)) heading.focus();
  refreshSummary();
}

applyPrefs();
initHealth();
initSidebar();
window.addEventListener("hashchange", route);
document.addEventListener("dragover", (event) => event.preventDefault());
document.addEventListener("drop", (event) => event.preventDefault());
route();
