// Configurações por categoria. Valores do backend vêm de /settings, /capabilities e /diagnostics.
// Preferências de acessibilidade e áudio são locais desta interface.

import { api } from "../api.js";
import { button, clear, confirmDialog, h, icon, toast } from "../dom.js";
import { fmtBytes, fmtDateTime, fmtDuration, fmtNumber, LANGUAGE_NAMES } from "../format.js";
import { getPrefs, setPref } from "../prefs.js";
import { refreshSummary } from "../sidebar.js";
import { localVoices, speechSupported, whenVoicesReady } from "../tts.js";

const SECTIONS = [
  ["processamento", "Processamento", "route"],
  ["idiomas", "Idiomas", "globe"],
  ["motores", "Motores e modelos", "layers"],
  ["hardware", "CPU e GPU", "cpu"],
  ["remotos", "Serviços remotos", "cloud-off"],
  ["privacidade", "Privacidade e armazenamento", "shield"],
  ["acessibilidade", "Acessibilidade", "access"],
  ["audio", "Áudio", "volume"],
  ["diagnostico", "Diagnóstico", "activity"],
];
const STATUS_BADGE = {
  available: ["Disponível", "success"], partial: ["Parcial", "info"], not_installed: ["Não instalado", "muted"],
  planned: ["Planejado", "muted"], blocked: ["Bloqueado", "danger"],
};

function field(label, help, control) {
  return h("div", { class: "field" },
    h("div", {}, h("p", { class: "field-label", text: label }), help ? h("p", { class: "field-help", text: help }) : null),
    h("div", { class: "field-control" }, control));
}

function saveRow(onSave) {
  const stateEl = h("span", { class: "save-state", role: "status" });
  const btn = button("Salvar", { variant: "primary", size: "sm", onClick: async () => {
    btn.disabled = true;
    stateEl.textContent = "Salvando…";
    try {
      await onSave();
      stateEl.textContent = "Salvo.";
      toast("Configurações salvas.");
    } catch (error) {
      stateEl.textContent = error.message;
    } finally {
      btn.disabled = false;
    }
  } });
  return h("div", { class: "form-actions" }, btn, stateEl);
}

function numberInput(value, min, max, label) {
  return h("input", { class: "input", type: "number", min, max, step: "1", value, "aria-label": label, inputmode: "numeric" });
}

function header(title, lead) {
  return h("div", {}, h("h2", { text: title }), lead ? h("p", { class: "lead", text: lead }) : null);
}

export async function mountSettings(main, { section } = {}) {
  const current = SECTIONS.some(([id]) => id === section) ? section : "processamento";
  const nav = h("nav", { class: "card settings-nav", "aria-label": "Categorias de configuração" });
  const panel = h("section", { class: "card settings-panel", "aria-live": "polite" });
  clear(main).append(
    h("div", { class: "page-head" }, h("div", {}, h("h1", { class: "page-title", tabindex: "-1", text: "Configurações" }),
      h("p", { class: "page-desc", text: "A seleção automática de recursos é o padrão. Ajustes avançados ficam aqui." }))),
    h("div", { class: "settings" }, nav, panel));
  for (const [id, label, iconName] of SECTIONS) {
    const btn = h("button", { type: "button", "aria-current": id === current ? "true" : undefined }, icon(iconName, "icon icon-sm"), label);
    btn.addEventListener("click", () => { location.hash = `#/configuracoes/${id}`; });
    nav.append(btn);
  }
  panel.append(h("p", { class: "status-detail" }, h("span", { class: "spinner", "aria-hidden": "true" })));
  try {
    await RENDER[current](panel);
  } catch (error) {
    clear(panel).append(h("div", { class: "inline-msg error", role: "alert" }, icon("alert", "icon icon-sm"), h("span", { text: error.message })));
  }
}

const RENDER = {
  async processamento(panel) {
    const { settings } = await api.settings();
    const device = h("select", { class: "select", "aria-label": "Dispositivo preferido" },
      [["auto", "Automático (recomendado)"], ["cpu", "CPU"], ["gpu", "GPU (quando houver motor compatível)"]].map(([v, t]) => h("option", { value: v, text: t, selected: settings.processing.device === v })));
    const unload = numberInput(settings.processing.model_idle_unload_minutes, 0, 1440, "Minutos para descarregar modelos ociosos");
    const idle = numberInput(settings.system.idle_shutdown_minutes, 0, 1440, "Minutos para encerramento automático");
    clear(panel).append(
      header("Processamento", "O orquestrador escolhe automaticamente as capacidades (OCR impresso, manuscrito, matemática, OMR) e os motores instalados para cada documento. Não é preciso escolher estratégia antes de enviar."),
      h("div", {},
        field("Seleção automática de motores", "Comportamento padrão do LENS NEXT.", h("span", { class: "badge badge-success" }, h("span", { class: "dot" }), "Ativa")),
        field("Dispositivo preferido", "Na seleção automática, a GPU só é usada quando um motor instalado tem execução em GPU validada.", device),
        field("Descarregar modelos ociosos após (min)", "Libera RAM/VRAM. 0 mantém os modelos carregados.", unload),
        field("Encerrar automaticamente após (min)", "Encerra o servidor quando a interface está fechada e não há tarefas. 0 desativa.", idle)),
      saveRow(() => api.saveSettings({
        processing: { device: device.value, model_idle_unload_minutes: Number(unload.value) },
        system: { idle_shutdown_minutes: Number(idle.value) },
      })));
  },

  async idiomas(panel) {
    const data = await api.settings();
    const boxes = data.language_options.map((code) => h("label", { class: "check" },
      h("input", { type: "checkbox", value: code, checked: data.settings.language.candidates.includes(code) }), LANGUAGE_NAMES[code] || code));
    clear(panel).append(
      header("Idiomas", "Idiomas candidatos para a identificação automática. O reconhecimento de texto não depende desta lista; ela orienta apenas a identificação de idioma."),
      field("Idiomas candidatos", "Método atual: palavras-função (function-words/1), para texto em escrita latina.", h("div", { class: "checks" }, boxes)),
      saveRow(() => {
        const candidates = boxes.map((b) => b.querySelector("input")).filter((i) => i.checked).map((i) => i.value);
        if (!candidates.length) throw new Error("Selecione ao menos um idioma.");
        return api.saveSettings({ language: { candidates } });
      }));
  },

  async motores(panel) {
    const caps = await api.capabilities();
    const engines = caps.engines.map((e) => h("article", { class: "cap" },
      h("header", {}, h("span", { class: "cap-name", text: e.name }),
        h("span", { class: `badge badge-${e.maturity === "approved" ? "success" : "warning"}`, text: e.maturity === "approved" ? "Aprovado" : "Provisório" })),
      h("p", { text: `${e.version}` }),
      h("p", { text: `Capacidade: ${e.capability} · Dispositivos: ${e.devices.join(", ")} · ${e.loaded ? "carregado na memória" : "não carregado (sob demanda)"}` }),
      h("p", { text: `Modelos: ${e.model_ids.join(", ")}` }),
      h("p", { text: `Licença: ${e.license}` }),
      h("p", { text: e.installed ? e.detail : `Não instalado: ${e.detail}` })));
    const capabilities = caps.capabilities.map((c) => {
      const [label, tone] = STATUS_BADGE[c.status] || [c.status, "muted"];
      return h("article", { class: "cap" },
        h("header", {}, h("span", { class: "cap-num", text: String(c.subsystem).padStart(2, "0") }), h("span", { class: `badge badge-${tone}`, text: label })),
        h("p", { class: "cap-name", text: c.name }), h("p", { text: c.detail }));
    });
    clear(panel).append(
      header("Motores e modelos", "Motores instalados e o estado real de cada subsistema previsto na arquitetura. Recursos não instalados não são simulados."),
      h("div", {}, h("h3", { class: "section-title", text: "Motores instalados" }), h("div", { class: "cap-grid" }, engines)),
      h("div", {}, h("h3", { class: "section-title", text: "Subsistemas" }), h("div", { class: "cap-grid" }, capabilities)));
  },

  async hardware(panel) {
    const diag = await api.diagnostics();
    const hw = diag.hardware;
    clear(panel).append(
      header("CPU e GPU", "Detecção automática do hardware. Nenhuma configuração do sistema é alterada."),
      h("dl", { class: "kv" },
        h("dt", { text: "Processador" }), h("dd", { text: `${hw.cpu} (${hw.logical_cores} núcleos lógicos)` }),
        h("dt", { text: "Memória RAM" }), h("dd", { text: `${fmtNumber(Math.round(hw.ram_total_mb / 1024))} GB · disponível agora: ${fmtNumber(diag.memory.system_available_mb)} MB` }),
        h("dt", { text: "Sistema" }), h("dd", { text: hw.os }),
        ...hw.gpus.flatMap((g, i) => [h("dt", { text: `GPU ${i + 1}` }), h("dd", { text: `${g.name}${g.vram_total_mb ? ` · ${fmtNumber(g.vram_total_mb)} MB de VRAM` : ""}` })]),
        h("dt", { text: "Provedores ONNX Runtime" }), h("dd", { text: hw.onnx_providers.join(", ") || "—" }),
        h("dt", { text: "Execução em GPU" }), h("dd", { text: hw.gpu_execution_available ? "Disponível" : "Indisponível — nenhum provedor de GPU instalado; os motores atuais executam em CPU." })));
  },

  async remotos(panel) {
    const [diag, data, llm] = await Promise.all([api.diagnostics(), api.settings(), api.llmStatus()]);
    const log = diag.remote_transmissions;
    const enabled = h("input", { type: "checkbox", checked: data.settings.llm.enabled });
    const mode = h("select", { class: "select", "aria-label": "Modo padrão da revisão por LLM" },
      [["auto", "Automático (recomendado)"], ["selective", "Seletivo — só trechos suspeitos"], ["contextual", "Contextual — texto completo"]]
        .map(([v, t]) => h("option", { value: v, text: t, selected: data.settings.llm.mode === v })));
    const keySource = { env: "variável de ambiente GROQ_API_KEY", local_file: "cofre local protegido (DPAPI)" }[llm.key_source];
    const key = llm.key_configured
      ? h("div", {}, h("span", { class: "badge badge-success" }, h("span", { class: "dot" }), "Configurada"),
        h("p", { class: "status-detail", text: keySource }))
      : h("span", { class: "badge badge-muted", text: "Não configurada" });
    clear(panel).append(
      header("Serviços remotos", "Local-first: nenhum documento é transmitido para fora deste computador sem consentimento explícito."),
      h("div", {},
        h("h3", { class: "section-title", text: "Revisão de texto por LLM (Groq)" }),
        h("p", { class: "status-detail", text: "Camada posterior ao OCR: o motor local continua lendo a imagem; a Groq apenas revisa o texto já reconhecido e cada correção proposta é validada neste computador. O texto bruto e o processado nunca mudam." }),
        field("Permitir revisão por LLM", "Desligado por padrão. Mesmo ligado, cada documento exige um clique de consentimento na aba “Correção por LLM”.",
          h("label", { class: "check" }, enabled, "Ativar")),
        field("Modo padrão", "Automático: o analisador local decide. Seletivo: envia só trechos com indícios de erro. Contextual: envia todo o texto.", mode),
        field("Chave da API", "Por segurança, a chave não é digitada aqui. Defina GROQ_API_KEY no Windows ou use o aplicativo TATUAI LENS PostProcessor › Configurar chave.", key),
        field("Modelo", "Definido por GROQ_MODEL; se o modelo deixar de existir, o próximo da lista de preferência é usado.", h("span", { text: llm.model || "—" })),
        llm.reason && data.settings.llm.enabled ? h("div", { class: "inline-msg warn" }, icon("alert", "icon icon-sm"), h("span", { text: llm.reason })) : null,
        h("p", { class: "status-detail", text: llm.privacy }),
        saveRow(() => api.saveSettings({ llm: { enabled: enabled.checked, mode: mode.value } }))),
      h("div", {}, h("h3", { class: "section-title", text: "Registro de transmissões remotas" }),
        log.length
          ? h("ul", { class: "list-plain" }, log.map((t) => h("li", { text: `${fmtDateTime(t.at)} · ${t.provider} · ${t.purpose}${t.job_id ? ` · tarefa ${t.job_id.slice(0, 8)}` : ""}` })))
          : h("p", { class: "status-detail", text: "Nenhuma transmissão remota registrada." })));
  },

  async privacidade(panel) {
    const [{ settings, paths }, diag] = await Promise.all([api.settings(), api.diagnostics()]);
    const docs = numberInput(settings.retention.documents_days, 0, 3650, "Dias de retenção das imagens");
    const results = numberInput(settings.retention.results_days, 1, 3650, "Dias de retenção dos resultados");
    const storage = diag.storage;
    clear(panel).append(
      header("Privacidade e armazenamento", "Os dados ficam fora do OneDrive, somente neste computador. Logs técnicos não registram textos nem nomes de documentos."),
      h("div", {},
        field("Manter imagens originais por (dias)", "0 = somente durante a sessão (removidas ao encerrar).", docs),
        field("Manter textos e resultados por (dias)", "Após o prazo, a leitura é removida do histórico.", results)),
      saveRow(() => api.saveSettings({ retention: { documents_days: Number(docs.value), results_days: Number(results.value) } })),
      h("dl", { class: "kv" },
        h("dt", { text: "Pasta de dados" }), h("dd", { text: paths.data }),
        h("dt", { text: "Pasta de logs" }), h("dd", { text: paths.logs }),
        h("dt", { text: "Imagens armazenadas" }), h("dd", { text: fmtBytes(storage.documents_bytes) }),
        h("dt", { text: "Resultados armazenados" }), h("dd", { text: fmtBytes(storage.results_bytes) }),
        h("dt", { text: "Leituras no histórico" }), h("dd", { text: fmtNumber(storage.job_count) })),
      h("div", {}, button("Excluir todo o histórico", { icon: "trash", variant: "danger", size: "sm", onClick: async () => {
        const ok = await confirmDialog({ title: "Excluir todo o histórico?", message: "Todas as leituras, textos e imagens armazenados serão removidos deste computador.", confirmLabel: "Excluir tudo", danger: true });
        if (!ok) return;
        const { deleted } = await api.deleteAll();
        toast(`${deleted} leitura(s) excluída(s).`);
        refreshSummary();
        RENDER.privacidade(panel);
      } })));
  },

  async acessibilidade(panel) {
    const prefs = getPrefs();
    const scale = h("select", { class: "select", "aria-label": "Tamanho do texto" },
      [[1, "Padrão"], [1.125, "Grande"], [1.25, "Muito grande"]].map(([v, t]) => h("option", { value: v, text: t, selected: prefs.scale === v })));
    const contrast = h("input", { type: "checkbox", checked: prefs.contrast === "high" });
    const motion = h("input", { type: "checkbox", checked: prefs.motion === "reduced" });
    const autoStart = h("input", { type: "checkbox", checked: Boolean(prefs.autoStart) });
    autoStart.addEventListener("change", () => setPref("autoStart", autoStart.checked));
    scale.addEventListener("change", () => setPref("scale", Number(scale.value)));
    contrast.addEventListener("change", () => setPref("contrast", contrast.checked ? "high" : "normal"));
    motion.addEventListener("change", () => setPref("motion", motion.checked ? "reduced" : "auto"));
    clear(panel).append(
      header("Acessibilidade", "Preferências desta interface, aplicadas imediatamente. Navegação completa por teclado e leitores de tela."),
      h("div", {},
        field("Tamanho do texto", null, scale),
        field("Contraste reforçado", "Escurece textos secundários e bordas.", h("label", { class: "check" }, contrast, "Ativar")),
        field("Reduzir animações", "Também respeita a preferência do sistema.", h("label", { class: "check" }, motion, "Ativar")),
        field("Iniciar reconhecimento automaticamente", "Reconhece assim que o documento é recebido, sem a etapa de pré-visualização (escrita automática ou a última escolhida).",
          h("label", { class: "check" }, autoStart, "Ativar")),
        field("Atalhos", null, h("p", { class: "status-detail", text: "Ctrl+V cola uma imagem na Nova leitura · Tab percorre os controles · setas alternam as abas do resultado · Esc fecha janelas." }))));
  },

  async audio(panel) {
    clear(panel).append(header("Áudio", "Leitura em voz alta com vozes instaladas no Windows. Vozes de rede não são usadas."));
    if (!speechSupported()) { panel.append(h("p", { class: "status-detail", text: "Síntese de voz indisponível neste navegador." })); return; }
    await whenVoicesReady();
    const voices = localVoices();
    if (!voices.length) { panel.append(h("p", { class: "status-detail", text: "Nenhuma voz local instalada. Instale vozes em Configurações do Windows › Hora e idioma › Fala." })); return; }
    const prefs = getPrefs();
    const select = h("select", { class: "select", "aria-label": "Voz" },
      h("option", { value: "", text: "Automática (pelo idioma detectado)" }),
      voices.map((v) => h("option", { value: v.voiceURI, text: `${v.name} (${v.lang})`, selected: v.voiceURI === prefs.voiceURI })));
    const rate = h("input", { type: "range", min: "0.6", max: "1.6", step: "0.1", value: String(prefs.rate), "aria-label": "Velocidade da fala" });
    const rateLabel = h("span", { class: "status-detail", text: `${prefs.rate.toFixed(1)}×` });
    select.addEventListener("change", () => setPref("voiceURI", select.value));
    rate.addEventListener("input", () => { setPref("rate", Number(rate.value)); rateLabel.textContent = `${Number(rate.value).toFixed(1)}×`; });
    const test = button("Testar voz", { icon: "volume", size: "sm", onClick: () => {
      const voice = voices.find((v) => v.voiceURI === select.value) || voices.find((v) => v.lang.startsWith("pt")) || voices[0];
      const u = new SpeechSynthesisUtterance("Leitura em voz alta do LENS NEXT.");
      u.voice = voice; u.lang = voice.lang; u.rate = Number(rate.value);
      window.speechSynthesis.cancel(); window.speechSynthesis.speak(u);
    } });
    panel.append(h("div", {}, field("Voz", `${voices.length} voz(es) local(is) disponível(is).`, select),
      field("Velocidade", null, [rate, rateLabel]), field("Teste", null, test),
      field("Exportação de áudio", "Em desenvolvimento.", button("Exportar áudio", { size: "sm", disabled: true }))));
  },

  async diagnostico(panel) {
    const diag = await api.diagnostics();
    const app = diag.app;
    const events = diag.recent_events.slice().reverse();
    const latencies = diag.recent_latencies;
    clear(panel).append(
      header("Diagnóstico", "Estado técnico real da instância em execução."),
      h("dl", { class: "kv" },
        h("dt", { text: "Versão" }), h("dd", { text: app.version }),
        h("dt", { text: "Instância" }), h("dd", { text: `${app.instance_id.slice(0, 12)} · iniciada ${fmtDateTime(app.started_at)} · porta ${app.port ?? "—"}` }),
        h("dt", { text: "Python" }), h("dd", { text: app.python }),
        h("dt", { text: "Memória do processo" }), h("dd", { text: `${fmtNumber(diag.memory.process_rss_mb)} MB` }),
        h("dt", { text: "VRAM NVIDIA em uso" }), h("dd", { text: diag.memory.nvidia_vram_used_mb === null ? "—" : `${fmtNumber(diag.memory.nvidia_vram_used_mb)} MB` }),
        h("dt", { text: "Projeto" }), h("dd", { text: app.project_root }),
        h("dt", { text: "Dados de execução" }), h("dd", { text: app.runtime_home })),
      h("div", {}, h("h3", { class: "section-title", text: "Motores" }),
        h("ul", { class: "list-plain" }, diag.engines.map((e) => h("li", { text: `${e.name} — ${e.version} — ${e.loaded ? "carregado" : "não carregado"}` })))),
      h("div", {}, h("h3", { class: "section-title", text: "Tempos de processamento recentes" }),
        latencies.length
          ? h("ul", { class: "list-plain" }, latencies.map((l) => h("li", { text: `${fmtDuration(l.latency_ms)} · ${l.pages} página(s) · tarefa ${l.job_id.slice(0, 8)}` })))
          : h("p", { class: "status-detail", text: "Nenhuma leitura processada ainda." })),
      h("div", {}, h("h3", { class: "section-title", text: "Benchmarks" }), h("p", { class: "status-detail", text: diag.benchmarks.detail })),
      h("div", {}, h("h3", { class: "section-title", text: "Avisos e erros técnicos recentes" }),
        events.length
          ? h("div", { class: "events" }, events.map((e) => h("div", { text: `${fmtDateTime(e.at)} ${e.level} ${e.message}` })))
          : h("p", { class: "status-detail", text: "Nenhum aviso ou erro registrado nesta sessão." })),
      h("div", { class: "form-actions" },
        button("Atualizar", { icon: "refresh", size: "sm", onClick: () => RENDER.diagnostico(panel) }),
        button("Encerrar aplicação", { icon: "power", size: "sm", variant: "danger", onClick: async () => {
          const ok = await confirmDialog({ title: "Encerrar o LENS NEXT?", message: "O servidor local será encerrado e os modelos liberados da memória. Abra novamente pelo atalho da Área de Trabalho.", confirmLabel: "Encerrar", danger: true });
          if (!ok) return;
          try { await api.shutdown(); toast("Aplicação encerrada. Você já pode fechar esta janela."); } catch (error) { toast(error.message, { tone: "error" }); }
        } })));
  },
};
