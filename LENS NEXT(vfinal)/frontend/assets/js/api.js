// Cliente da API v1. A interface só conversa com o núcleo por aqui (ADR-0001).

const BASE = "/api/v1";
const CLIENT_HEADER = { "X-Lens-Request": "1" };

export class ApiError extends Error {
  constructor(status, code, message, details = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function parseError(response) {
  try {
    const body = await response.json();
    if (body && body.error) return new ApiError(response.status, body.error.code, body.error.message, body.error.details);
  } catch { /* corpo não JSON */ }
  return new ApiError(response.status, "http_error", `O servidor respondeu com o código ${response.status}.`);
}

export async function request(method, path, { json, timeout = 15000 } = {}) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeout);
  const headers = { ...CLIENT_HEADER };
  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  }
  let response;
  try {
    response = await fetch(`${BASE}${path}`, { method, headers, body, signal: controller.signal, cache: "no-store" });
  } catch (error) {
    throw new ApiError(0, error.name === "AbortError" ? "timeout" : "network",
      error.name === "AbortError" ? "O backend demorou demais para responder." : "Não foi possível conectar ao backend local.");
  } finally {
    window.clearTimeout(timer);
  }
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return null;
  return response.json();
}

export const api = {
  health: () => request("GET", "/health", { timeout: 4000 }),
  summary: () => request("GET", "/system/summary"),
  heartbeat: () => request("POST", "/system/heartbeat", { timeout: 4000 }),
  shutdown: () => request("POST", "/system/shutdown"),
  limits: () => request("GET", "/acquisition/limits"),
  job: (id) => request("GET", `/jobs/${encodeURIComponent(id)}`),
  cancel: (id) => request("POST", `/jobs/${encodeURIComponent(id)}/cancel`),
  result: (id) => request("GET", `/jobs/${encodeURIComponent(id)}/result`, { timeout: 30000 }),
  history: (limit = 50, offset = 0) => request("GET", `/history?limit=${limit}&offset=${offset}`),
  deleteJob: (id) => request("DELETE", `/history/${encodeURIComponent(id)}`),
  deleteAll: () => request("DELETE", "/history"),
  capabilities: () => request("GET", "/capabilities"),
  scripts: () => request("GET", "/ocr/scripts"),
  reprocess: (id, script) => request("POST", `/jobs/${encodeURIComponent(id)}/reprocess`, { json: { script } }),
  llmStatus: () => request("GET", "/llm/status"),
  // revisão remota sob demanda: só é chamada depois do consentimento explícito do usuário (ADR-0008)
  llmReview: (id, mode) => request("POST", `/jobs/${encodeURIComponent(id)}/llm-review`,
    { json: { consent: true, mode: mode || null }, timeout: 200000 }),
  settings: () => request("GET", "/settings"),
  saveSettings: (changes) => request("PUT", "/settings", { json: changes }),
  diagnostics: () => request("GET", "/diagnostics", { timeout: 20000 }),
  pageImageUrl: (id, page) => `${BASE}/jobs/${encodeURIComponent(id)}/pages/${page}/image`,
  exportUrl: (id, fmt, variant) => `${BASE}/jobs/${encodeURIComponent(id)}/export/${fmt}${variant ? `?variant=${variant}` : ""}`,
};

// Envio com progresso real de upload (XMLHttpRequest expõe bytes enviados; fetch não).
export function uploadDocument(file, { source, script = "auto", idempotencyKey, onProgress }) {
  let xhr;
  const promise = new Promise((resolve, reject) => {
    xhr = new XMLHttpRequest();
    xhr.open("POST", `${BASE}/jobs`);
    xhr.setRequestHeader("X-Lens-Request", "1");
    xhr.setRequestHeader("Idempotency-Key", idempotencyKey);
    xhr.responseType = "json";
    xhr.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable && onProgress) onProgress(event.loaded, event.total);
    });
    xhr.addEventListener("load", () => {
      const body = xhr.response;
      if (xhr.status >= 200 && xhr.status < 300) resolve(body);
      else if (body && body.error) reject(new ApiError(xhr.status, body.error.code, body.error.message, body.error.details));
      else reject(new ApiError(xhr.status, "http_error", `O servidor respondeu com o código ${xhr.status}.`));
    });
    xhr.addEventListener("error", () => reject(new ApiError(0, "network", "Não foi possível enviar o arquivo ao backend local.")));
    xhr.addEventListener("abort", () => reject(new ApiError(0, "aborted", "Envio cancelado.")));
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("source", source);
    form.append("script", script || "auto");
    xhr.send(form);
  });
  return { promise, abort: () => xhr && xhr.abort() };
}
