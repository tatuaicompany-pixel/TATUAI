/** HTTP client for /api/v1/whisper (EduTrack's backend). The Groq key never passes through the browser. */
export interface Segment {
  id: number;
  start_ms: number;
  end_ms: number;
  raw: string;
  language: string | null;
  corrected: string | null;
  review: "pending" | "corrected" | "unchanged" | "uncertain" | "skipped";
  confidence: number | null;
  uncertain: string[];
  changes: { from: string; to: string }[];
  version: number;
}

export interface Classification {
  subject: string;
  knowledge_area: string;
  topic: string;
  subtopics: string[];
  concepts: string[];
  keywords: string[];
  definitions: { term: string; definition: string }[];
  formulas: string[];
  names: { name: string; kind: string }[];
  summary: string;
  confidence: number;
  classification_status: "classified" | "insufficient_evidence";
}

export interface GroqConnection {
  state: "unknown" | "not_configured" | "connected" | "invalid_key" | "unavailable" | "model_unavailable";
  message: string | null;
  checked_at: number | null;
}

export interface SavedState {
  state: "never" | "saved" | "needs_subject";
  lecture_id?: number | null;
  at?: number | null;
  error?: string | null;
  subject?: string;
}

export interface SessionState {
  session_id: string;
  status: "active" | "paused" | "finished";
  version: number;
  segments: Segment[];
  classification: Classification | null;
  llm: { state: string; error: string | null };
  language: string | null;
  stt: { chunks: number; last_latency_s: number | null; model: string | null };
  saved: SavedState;
  groq?: GroqConnection;
}

export interface Status {
  groq: GroqConnection & { configured: boolean; key_masked: string; key_source: string | null; latency_ms?: number };
  stt_model: string;
  stt_models: string[];
  llm_model: string;
  correction_level: number;
  auto_review: boolean;
  language: string;
}

export interface LibraryItem {
  lecture_id: number;
  session_id: string;
  subject_id: number;
  subject: string | null;
  topic: string;
  subtopics: string[];
  keywords: string[];
  summary: string;
  confidence: number | null;
  classification_status: string | null;
  language: string;
  status: string;
  duration_ms: number | null;
  created_at: string | null;
}

export interface LibraryDetail extends LibraryItem {
  knowledge_area: string | null;
  concepts: string[];
  definitions: { term: string; definition: string }[];
  formulas: string[];
  names: { name: string; kind: string }[];
  review: Record<string, { state: string; uncertain: string[]; changes: { from: string; to: string }[] }>;
  transcripts: Record<"raw" | "corrected", { sequence: number; start_ms: number; end_ms: number; text: string }[]>;
}

export class HttpError extends Error {
  constructor(
    public status: number,
    message: string,
    public kind?: string,
    public retryAfter?: number,
    public activeSession?: string,
  ) {
    super(message);
  }
}

export type WhisperApi = ReturnType<typeof createApi>;

export function createApi(apiBase: string, getToken: () => string | null, onUnauthorized?: () => void) {
  const base = `${apiBase.replace(/\/$/, "")}/whisper`;

  async function call<T>(path: string, init: { method?: string; json?: unknown; body?: Blob } = {}): Promise<T> {
    const headers: Record<string, string> = {};
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    if (init.json !== undefined) headers["Content-Type"] = "application/json";
    if (init.body) headers["Content-Type"] = "audio/wav";
    let res: Response;
    try {
      res = await fetch(base + path, {
        method: init.method ?? "GET",
        headers,
        body: init.json !== undefined ? JSON.stringify(init.json) : init.body,
      });
    } catch {
      throw new HttpError(0, "Sem conexão com o servidor do TATU.", "offline");
    }
    if (res.status === 401) {
      onUnauthorized?.();
      throw new HttpError(401, "Sessão expirada. Entre novamente.", "auth");
    }
    if (!res.ok) {
      let message = `Erro inesperado (${res.status}).`;
      let kind: string | undefined;
      try {
        const data = await res.json();
        kind = data.kind;
        if (typeof data.detail === "string") message = data.detail;
        else if (Array.isArray(data.detail)) message = data.detail.map((d: { msg?: string }) => d.msg).join("; ");
      } catch {
        /* non-JSON body */
      }
      const ra = Number(res.headers.get("Retry-After"));
      throw new HttpError(res.status, message, kind, Number.isFinite(ra) && ra > 0 ? ra : undefined,
        res.headers.get("X-Active-Session") ?? undefined);
    }
    return (await res.json()) as T;
  }

  const q = (params: Record<string, string | number | undefined | null>) =>
    "?" + Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "")
      .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");

  return {
    health: () => call<{ status: string }>("/health"),
    status: () => call<Status>("/status"),
    saveSettings: (body: Partial<{ stt_model: string; correction_level: number; auto_review: boolean; language: string }>) =>
      call<Status>("/settings", { method: "PUT", json: body }),
    saveKey: (api_key: string) => call<Status>("/settings/key", { method: "PUT", json: { api_key } }),
    testConnection: () => call<Status>("/settings/test", { method: "POST" }),
    openSession: (session_id: string, force = false, restore?: Segment[]) =>
      call<SessionState>("/sessions", { method: "POST", json: { session_id, force, restore } }),
    getSession: (sid: string, since: number) => call<SessionState>(`/sessions/${sid}${q({ since })}`),
    postChunk: (sid: string, c: { seq: number; startMs: number; endMs: number; overlapMs: number; voicedMs: number }, wav: Blob) =>
      call<{ segments: Segment[]; version: number; language: string | null }>(
        `/sessions/${sid}/chunks${q({ seq: c.seq, start_ms: c.startMs, end_ms: c.endMs, overlap_ms: c.overlapMs, voiced_ms: c.voicedMs })}`,
        { method: "POST", body: wav },
      ),
    setState: (sid: string, status: "active" | "paused") =>
      call<SessionState>(`/sessions/${sid}/state`, { method: "POST", json: { status } }),
    finish: (sid: string) => call<SessionState>(`/sessions/${sid}/finish`, { method: "POST" }),
    save: (sid: string, subject_id: number | null, final: boolean) =>
      call<SavedState>(`/sessions/${sid}/save`, { method: "POST", json: { subject_id, final } }),
    library: (qText?: string, subjectId?: number) =>
      call<LibraryItem[]>(`/library${q({ q: qText, subject_id: subjectId })}`),
    libraryItem: (id: number) => call<LibraryDetail>(`/library/${id}`),
    subjects: async () => {
      const token = getToken();
      const res = await fetch(`${apiBase.replace(/\/$/, "")}/subjects`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new HttpError(res.status, "Não foi possível carregar as disciplinas.");
      return (await res.json()) as { id: number; name: string; is_active: boolean }[];
    },
  };
}
