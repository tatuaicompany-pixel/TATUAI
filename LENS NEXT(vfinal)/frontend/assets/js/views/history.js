// Histórico: leituras persistidas no backend, com abertura do resultado e exclusão.

import { api } from "../api.js";
import { button, clear, confirmDialog, h, icon, toast } from "../dom.js";
import { fmtBytes, fmtDateTime, fmtNumber, LANGUAGE_NAMES, STATE_INFO } from "../format.js";
import { refreshSummary } from "../sidebar.js";

const PAGE = 50;

export async function mountHistory(main) {
  const body = h("div", { class: "card" });
  const desc = h("p", { class: "page-desc", text: "Leituras processadas neste computador." });
  const clearAll = button("Excluir todo o histórico", { icon: "trash", variant: "danger", size: "sm", onClick: removeAll });
  clear(main).append(
    h("div", { class: "page-head" },
      h("div", {}, h("h1", { class: "page-title", tabindex: "-1", text: "Histórico" }), desc),
      clearAll),
    body);

  let items = [];
  let total = 0;

  api.settings().then(({ settings }) => {
    const r = settings.retention;
    const docs = r.documents_days === 0 ? "somente durante a sessão" : `por ${r.documents_days} dia(s)`;
    desc.textContent = `Leituras processadas neste computador. Imagens originais são mantidas ${docs}; textos e resultados, por ${r.results_days} dia(s).`;
  }).catch(() => {});

  async function load(offset = 0) {
    try {
      const page = await api.history(PAGE, offset);
      items = offset ? items.concat(page.items) : page.items;
      total = page.total;
      render();
    } catch (error) {
      clear(body).append(h("div", { class: "empty-state" }, icon("alert"), h("strong", { text: "Não foi possível carregar o histórico." }), h("span", { text: error.message })));
    }
  }

  async function remove(item) {
    const ok = await confirmDialog({ title: "Excluir leitura?", message: `“${item.document.name}” e seus arquivos serão removidos deste computador.`, confirmLabel: "Excluir", danger: true });
    if (!ok) return;
    try {
      await api.deleteJob(item.id);
      toast("Leitura excluída.");
      refreshSummary();
      load();
    } catch (error) {
      toast(error.message, { tone: "error" });
    }
  }

  async function removeAll() {
    if (!total) return;
    const ok = await confirmDialog({ title: "Excluir todo o histórico?", message: "Todas as leituras, textos e imagens armazenados serão removidos deste computador. Esta ação não pode ser desfeita.", confirmLabel: "Excluir tudo", danger: true });
    if (!ok) return;
    try {
      const { deleted } = await api.deleteAll();
      toast(`${deleted} leitura(s) excluída(s).`);
      refreshSummary();
      load();
    } catch (error) {
      toast(error.message, { tone: "error" });
    }
  }

  function render() {
    clear(body);
    clearAll.disabled = total === 0;
    if (!items.length) {
      body.append(h("div", { class: "empty-state" }, icon("history"), h("strong", { text: "Nenhuma leitura no histórico" }),
        h("span", { text: "Os documentos processados aparecerão aqui." }),
        h("a", { class: "btn btn-primary", href: "#/nova-leitura" }, icon("scan", "icon icon-sm"), "Nova leitura")));
      return;
    }
    const rows = items.map((item) => {
      const info = STATE_INFO[item.state] || { label: item.state, tone: "muted" };
      const open = h("a", { class: "btn btn-sm", href: `#/leitura/${item.id}` }, icon("open", "icon icon-sm"), "Abrir");
      let availability;
      if (item.result_available) availability = h("span", { class: "badge badge-success", text: item.documents_available ? "Texto e imagem" : "Somente texto" });
      else availability = h("span", { class: "badge badge-muted", text: "Indisponível" });
      return h("tr", {},
        h("td", {}, h("div", { class: "cell-doc" }, h("span", { class: "file-icon" }, icon("doc", "icon icon-sm")),
          h("div", {}, h("p", { class: "name", title: item.document.name, text: item.document.name }),
            h("p", { class: "sub", text: [item.document.extension?.toUpperCase(), fmtBytes(item.document.size_bytes)].filter(Boolean).join(" · ") })))),
        h("td", { text: fmtDateTime(item.created_at) }),
        h("td", {}, h("span", { class: `badge badge-${info.tone}` }, h("span", { class: "dot" }), info.label),
          item.error ? h("p", { class: "sub", title: item.error.message, text: item.error.message }) : null),
        h("td", { text: item.language ? (LANGUAGE_NAMES[item.language] || item.language) : "—" }),
        h("td", { text: item.document.page_count ? fmtNumber(item.document.page_count) : "—" }),
        h("td", { text: item.engines.length ? item.engines.join(", ") : "—" }),
        h("td", {}, availability),
        h("td", {}, h("div", { class: "row-actions" }, item.result_available ? open : null,
          button("", { icon: "trash", size: "sm", variant: "danger", title: `Excluir ${item.document.name}`, onClick: () => remove(item) }))));
    });
    body.append(h("div", { class: "table-wrap" }, h("table", { class: "table" },
      h("caption", { class: "sr-only", text: `Histórico de leituras (${total})` }),
      h("thead", {}, h("tr", {}, ["Documento", "Data", "Estado", "Idioma", "Páginas", "Motores", "Resultado", ""].map((t) => h("th", { scope: "col", text: t })))),
      h("tbody", {}, rows))));
    if (items.length < total) {
      body.append(h("div", { class: "card-pad" }, button(`Carregar mais (${total - items.length})`, { onClick: () => load(items.length) })));
    }
  }

  await load();
}
