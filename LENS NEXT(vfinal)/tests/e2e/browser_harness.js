// Harness de E2E da interface (LENS NEXT). Uso: abrir a interface servida pelo backend real e colar este arquivo no
// console do navegador (ou injetá-lo por automação). NÃO simula o backend: alimenta os caminhos reais da interface
// (change do <input type=file>, evento paste, getUserMedia) com imagens geradas em canvas, e intercepta só os efeitos
// colaterais na máquina (área de transferência e downloads), registrando o que seria copiado/baixado.
//
// Procedimento e resultados: docs/engineering/testing.md §3.
(() => {
  const H = (window.__lensE2E = { copied: [], downloads: [], log: [] });

  // --- imagens de teste (texto renderizado pelo próprio navegador: shaping completo de árabe/índicas) ---------------
  H.textImage = (lines, { font = "36px Arial", width = 1100, lineHeight = 64, dir = "ltr", rotate180 = false } = {}) => {
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = 40 + lines.length * lineHeight;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    if (rotate180) { ctx.translate(canvas.width, canvas.height); ctx.rotate(Math.PI); }
    ctx.fillStyle = "#111";
    ctx.font = font;
    ctx.direction = dir;
    ctx.textAlign = dir === "rtl" ? "right" : "left";
    lines.forEach((line, i) => ctx.fillText(line, dir === "rtl" ? width - 40 : 40, 56 + i * lineHeight));
    return canvas;
  };
  H.toFile = (canvas, name = "teste.png", type = "image/png") =>
    new Promise((resolve) => canvas.toBlob((blob) => resolve(new File([blob], name, { type })), type, 0.92));
  H.blankFile = () => H.toFile(H.textImage([]), "em-branco.png");
  H.fakeFile = (name, bytes, type) => new File([bytes], name, { type });

  // --- entradas reais da interface ------------------------------------------------------------------------------------
  H.upload = (file) => {
    const input = document.getElementById("file-input");
    const dt = new DataTransfer();
    dt.items.add(file);
    input.files = dt.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  };
  H.paste = (file) => {
    const dt = new DataTransfer();
    dt.items.add(file);
    document.body.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
  };

  // --- câmera sintética: substitui SOMENTE a fonte do vídeo (getUserMedia); o fluxo da interface é o real ----------
  H.fakeCamera = (lines, options) => {
    const canvas = H.textImage(lines, { width: 1280, ...options });
    const ctx = canvas.getContext("2d");
    setInterval(() => { ctx.fillStyle = "rgba(255,255,255,0.01)"; ctx.fillRect(0, 0, 1, 1); }, 100); // gera quadros
    const stream = canvas.captureStream(10);
    navigator.mediaDevices.getUserMedia = async () => stream;
    navigator.mediaDevices.enumerateDevices = async () => [
      { kind: "videoinput", deviceId: "e2e-cam", label: "Câmera sintética (E2E)", groupId: "e2e" }];
  };

  // --- efeitos colaterais interceptados (nada é copiado nem baixado de verdade) --------------------------------------
  if (navigator.clipboard) {
    navigator.clipboard.writeText = async (text) => { H.copied.push(text); };
  }
  const originalClick = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    if (this.hasAttribute("download")) { H.downloads.push(this.href); return; }
    return originalClick.call(this);
  };
  document.addEventListener("click", (event) => {
    const a = event.target.closest && event.target.closest("a[download]");
    if (a) { event.preventDefault(); H.downloads.push(a.href); }
  }, true);

  // --- utilidades ---------------------------------------------------------------------------------------------------
  H.clickButton = (label) => {
    const el = [...document.querySelectorAll("button, a.btn")].find((b) => b.textContent.trim() === label && !b.disabled);
    if (!el) throw new Error(`botão não encontrado ou desabilitado: ${label}`);
    el.click();
    return true;
  };
  H.waitFor = async (predicate, timeoutMs = 120000, stepMs = 250) => {
    const started = performance.now();
    while (performance.now() - started < timeoutMs) {
      try { const value = predicate(); if (value) return value; } catch { /* tenta de novo */ }
      await new Promise((r) => setTimeout(r, stepMs));
    }
    throw new Error("tempo esgotado");
  };
  H.lastJobId = () => (location.hash.match(/leitura\/([0-9a-f]+)/) || [])[1];
  H.result = async () => {
    const id = H.lastJobId();
    const r = await fetch(`/api/v1/jobs/${id}/result`);
    return r.ok ? r.json() : null;
  };
  return "harness pronto";
})();
