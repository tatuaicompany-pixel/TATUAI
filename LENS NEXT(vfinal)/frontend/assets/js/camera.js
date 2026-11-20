// Captura pela câmera com a API real do navegador (getUserMedia). Nada é simulado:
// sem câmera ou sem permissão, a mensagem explica e o envio de arquivo continua disponível.

import { button, clear, h, icon } from "./dom.js";

export const CAMERA_ERRORS = {
  NotAllowedError: "Permissão de câmera negada. Libere o acesso nas permissões do navegador ou envie um arquivo.",
  SecurityError: "O navegador bloqueou o acesso à câmera nesta página.",
  NotFoundError: "Nenhuma câmera foi encontrada neste computador.",
  OverconstrainedError: "A câmera selecionada não está disponível.",
  NotReadableError: "A câmera está em uso por outro aplicativo.",
  AbortError: "A câmera não respondeu ao ser iniciada.",
};
const ERRORS = CAMERA_ERRORS;

export function cameraSupported() {
  return Boolean(navigator.mediaDevices?.getUserMedia);
}

// Compartilhado pela captura manual (abaixo) e pela captura automática (views/capture.js).
export async function listVideoDevices() {
  return (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
}

export function openCameraStream(deviceId, { width = 1920, height = 1080 } = {}) {
  return navigator.mediaDevices.getUserMedia({
    video: { deviceId: deviceId ? { exact: deviceId } : undefined, width: { ideal: width }, height: { ideal: height } },
    audio: false,
  });
}

export function cameraErrorMessage(error) {
  return ERRORS[error?.name] || "Não foi possível iniciar a câmera.";
}

export function createCamera({ onConfirm, onClose, onChooseFile }) {
  let stream = null;
  let captured = null; // Blob
  let capturedUrl = null;
  const select = h("select", { class: "select", "aria-label": "Câmera" });
  const stage = h("div", { class: "stage" });
  const actions = h("div", { class: "camera-actions" });
  const root = h("section", { class: "camera", "aria-label": "Captura pela câmera" },
    h("div", { class: "camera-head" },
      h("h2", {}, icon("camera"), "Câmera"),
      select,
      button("", { icon: "x", title: "Fechar câmera", variant: "ghost", onClick: () => close() })),
    stage, actions);

  function stopStream() {
    if (stream) for (const track of stream.getTracks()) track.stop();
    stream = null;
  }

  function showMessage(text, withFile = true) {
    clear(stage);
    stage.append(h("div", { class: "stage-msg", role: "alert" }, icon("alert", "icon icon-lg"), h("p", { text }),
      withFile ? button("Escolher arquivo", { icon: "upload", onClick: () => { close(); onChooseFile(); } }) : null));
    clear(actions);
  }

  async function listDevices(currentId) {
    const devices = await listVideoDevices();
    clear(select);
    devices.forEach((device, index) => {
      select.append(h("option", { value: device.deviceId, text: device.label || `Câmera ${index + 1}` }));
    });
    if (currentId) select.value = currentId;
    select.disabled = devices.length < 2;
    return devices;
  }

  async function start(deviceId) {
    stopStream();
    discardCapture();
    if (!navigator.mediaDevices?.getUserMedia) {
      showMessage("Este navegador não oferece acesso à câmera.");
      return;
    }
    clear(stage);
    stage.append(h("div", { class: "stage-msg" }, h("span", { class: "spinner", "aria-hidden": "true" }), "Solicitando acesso à câmera…"));
    try {
      stream = await openCameraStream(deviceId);
    } catch (error) {
      showMessage(cameraErrorMessage(error));
      return;
    }
    const track = stream.getVideoTracks()[0];
    await listDevices(track.getSettings().deviceId);
    const video = h("video", { autoplay: true, playsinline: true, muted: true, "aria-label": "Imagem da câmera em tempo real" });
    video.srcObject = stream;
    clear(stage);
    stage.append(video);
    clear(actions);
    actions.append(button("Capturar", { icon: "camera", variant: "primary", onClick: () => capture(video) }));
  }

  function discardCapture() {
    if (capturedUrl) URL.revokeObjectURL(capturedUrl);
    captured = null;
    capturedUrl = null;
  }

  function capture(video) {
    if (!video.videoWidth) return;
    const canvas = h("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    canvas.toBlob((blob) => {
      if (!blob) return;
      captured = blob;
      capturedUrl = URL.createObjectURL(blob);
      stopStream();
      clear(stage);
      stage.append(h("img", { src: capturedUrl, alt: "Imagem capturada" }));
      clear(actions);
      actions.append(
        button("Refazer", { icon: "replace", onClick: () => start(select.value) }),
        button("Usar esta imagem", { icon: "check", variant: "primary", onClick: confirm }),
      );
    }, "image/png");
  }

  function confirm() {
    if (!captured) return;
    const stamp = new Date().toISOString().replace(/[-:]/g, "").replace("T", "-").slice(0, 15);
    const file = new File([captured], `captura-${stamp}.png`, { type: "image/png" });
    discardCapture();
    onConfirm(file);
  }

  function close() {
    stopStream();
    discardCapture();
    onClose();
  }

  select.addEventListener("change", () => start(select.value));

  return { root, start: () => start(), destroy: () => { stopStream(); discardCapture(); } };
}
