/**
 * Caption engine: capture -> segmentation -> ordered upload (Whisper) -> incremental state from the server
 * (LLM corrections and classification arrive asynchronously and never block captions).
 * Resilient to network loss (chunks wait in the queue), server restarts (session restored from the local copy)
 * and tab reloads (session id + segments kept in sessionStorage for this tab only).
 */
import { MicCapture, type CaptureFrame, type CaptureInfo, type CaptureOptions, type MicState } from "../audio/capture";
import { HttpError, type Classification, type GroqConnection, type LabOptions, type SavedState, type Segment, type SessionState, type WhisperApi } from "./api";
import { Chunker, encodeWav, type Chunk, type ChunkParams } from "./chunker";
import { summarize, type ChunkRecord } from "./telemetry";

/** Controlled-experiment switches (benchmark only), read once from localStorage["tw-lab"]. */
export interface LabConfig {
  capture?: CaptureOptions;
  chunk?: Partial<ChunkParams>;
  server?: LabOptions;
}

function readLab(): LabConfig {
  try {
    return JSON.parse(localStorage.getItem("tw-lab") || "{}");
  } catch {
    return {};
  }
}

export type Phase = "idle" | "starting" | "recording" | "paused" | "finishing" | "finished" | "error";

export interface EngineState {
  phase: Phase;
  sessionId: string | null;
  mic: MicState;
  micMessage: string | null;
  processing: CaptureInfo | null;
  level: number;
  floor: number;
  snr: number;
  speaking: boolean;
  server: "unknown" | "online" | "offline";
  groq: GroqConnection | null;
  segments: Segment[];
  classification: Classification | null;
  llm: { state: string; error: string | null };
  language: string | null;
  queue: number;
  sttLatency: number | null;
  sttError: string | null;
  saved: SavedState & { saving?: boolean };
  error: string | null;
  conflict: string | null;
}

const STORE = "tatu-whisper-session";
const POLL_MS = 2500;
const AUTOSAVE_MS = 180_000;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function readStore(): { sessionId: string; segments: Segment[] } | null {
  try {
    const raw = sessionStorage.getItem(STORE);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

const INITIAL: EngineState = {
  phase: "idle", sessionId: null, mic: "off", micMessage: null, processing: null, level: -90, floor: -90, snr: 0,
  speaking: false, server: "unknown", groq: null, segments: [], classification: null,
  llm: { state: "idle", error: null }, language: null, queue: 0, sttLatency: null, sttError: null,
  saved: { state: "never" }, error: null, conflict: null,
};

export class CaptionEngine {
  private state: EngineState;
  private listeners = new Set<() => void>();
  private mic: MicCapture;
  private chunker: Chunker;
  private queue: Chunk[] = [];
  private pumping = false;
  private failures = 0;
  private version = 0;
  private frames = 0;
  private subjectId: number | null = null;
  private savedVersion = -1;
  private timers: ReturnType<typeof setInterval>[] = [];
  private disposed = false;
  private lab = readLab();
  private records: ChunkRecord[] = [];
  private recordBySeq = new Map<number, ChunkRecord>();
  private receivedAt = new Map<number, number>();
  private reviews: number[] = [];
  private startedAt: number | null = null;

  constructor(private api: WhisperApi) {
    const stored = readStore();
    this.state = stored ? { ...INITIAL, sessionId: stored.sessionId, segments: stored.segments } : INITIAL;
    this.mic = new MicCapture(
      (f) => this.onFrame(f),
      (mic, message, info) => {
        this.set({ mic, micMessage: message ?? null, ...(info ? { processing: info } : {}) });
        if ((mic === "denied" || mic === "error") && this.state.phase === "recording") void this.pause();
      },
      this.lab.capture,
    );
    this.chunker = this.newChunker();
    (globalThis as Record<string, unknown>).__tatuWhisper = {
      telemetry: () => this.telemetry(), records: () => this.records, state: () => this.state, lab: this.lab,
    };
  }

  private newChunker(): Chunker {
    return new Chunker((c) => {
      const rec: ChunkRecord = { seq: c.seq, audioMs: c.endMs - c.startMs, bytes: 44 + c.pcm.length * 2,
        firstSpeechAt: c.firstSpeechAt, lastSpeechAt: c.lastSpeechAt, emittedAt: c.emittedAt, attempts: 0,
        failures: 0, outcome: "pending" };
      this.records.push(rec);
      this.recordBySeq.set(c.seq, rec);
      if (this.records.length > 2000) this.recordBySeq.delete(this.records.shift()!.seq); // bounded memory
      this.queue.push(c);
      this.set({ queue: this.queue.length });
      void this.pump();
    }, this.lab.chunk);
  }

  telemetry() {
    return summarize(this.records, this.reviews, this.startedAt, performance.now());
  }

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => void this.listeners.delete(fn);
  };
  getState = () => this.state;

  private set(patch: Partial<EngineState>): void {
    this.state = { ...this.state, ...patch };
    this.listeners.forEach((l) => l());
  }

  private onFrame(f: CaptureFrame): void {
    if (this.state.phase !== "recording") return;
    this.chunker.push({ ...f, at: performance.now() });
    // SNR is a speech-vs-noise measure: in silences keep the last value measured while someone was speaking.
    if (++this.frames % 3 === 0)
      this.set({ level: f.db, floor: f.floor, snr: f.speaking ? f.snr : this.state.snr, speaking: f.speaking });
  }

  private merge(segs: Segment[]): Segment[] {
    if (!segs.length) return this.state.segments;
    const map = new Map(this.state.segments.map((s) => [s.id, s]));
    const now = performance.now();
    for (const s of segs) {
      const old = map.get(s.id);
      if (!old || s.version >= old.version) map.set(s.id, s);
      if (!this.receivedAt.has(s.id)) this.receivedAt.set(s.id, now);
      else if (old?.review === "pending" && s.review !== "pending") this.reviews.push(now - this.receivedAt.get(s.id)!);
    }
    return [...map.values()].sort((a, b) => a.id - b.id);
  }

  private apply(s: SessionState): void {
    this.version = Math.max(this.version, s.version);
    this.set({
      segments: this.merge(s.segments),
      classification: s.classification ?? this.state.classification,
      llm: s.llm,
      language: s.language ?? this.state.language,
      saved: { ...this.state.saved, ...s.saved },
      server: "online",
      ...(s.groq ? { groq: s.groq } : {}),
    });
    this.persistLocal();
  }

  private persistLocal(): void {
    try {
      if (this.state.sessionId && this.state.phase !== "finished")
        sessionStorage.setItem(STORE, JSON.stringify({ sessionId: this.state.sessionId, segments: this.state.segments }));
    } catch {
      /* storage full or blocked: the server still has the session */
    }
  }

  // ------------------------------------------------------------------ lifecycle
  async start(force = false): Promise<void> {
    if (["starting", "recording", "paused", "finishing"].includes(this.state.phase)) return;
    const resuming = this.state.phase === "idle" && this.state.sessionId !== null;
    const sid = resuming ? this.state.sessionId! : crypto.randomUUID();
    if (!resuming) {
      this.version = 0;
      this.savedVersion = -1;
      this.subjectId = null;
      this.set({ ...INITIAL, groq: this.state.groq, server: this.state.server });
    }
    this.set({ phase: "starting", sessionId: sid, error: null, conflict: null });
    try {
      this.apply(await this.api.openSession(sid, force, resuming ? this.state.segments : undefined));
    } catch (e) {
      const err = e as HttpError;
      this.set({ phase: "idle", sessionId: resuming ? sid : null, error: err.message, conflict: err.activeSession ?? null,
        server: err.status === 0 ? "offline" : this.state.server });
      return;
    }
    this.set({ phase: "recording" });
    await this.mic.start();
    if (this.state.mic === "denied") {
      this.set({ phase: "paused", error: this.state.micMessage });
      return;
    }
    this.timers.push(setInterval(() => void this.poll(), POLL_MS));
    this.timers.push(setInterval(() => void this.autosave(), AUTOSAVE_MS));
  }

  async pause(): Promise<void> {
    if (this.state.phase !== "recording") return;
    this.set({ phase: "paused", speaking: false, level: -90 });
    this.chunker.flush();
    await this.mic.setEnabled(false);
    await this.api.setState(this.state.sessionId!, "paused").catch(() => undefined);
  }

  async resume(): Promise<void> {
    if (this.state.phase !== "paused") return;
    if (this.state.mic === "denied" || this.state.mic === "error" || this.state.mic === "off") await this.mic.start();
    else await this.mic.setEnabled(true);
    if (this.state.mic === "denied") return;
    this.set({ phase: "recording", error: null });
    await this.api.setState(this.state.sessionId!, "active").catch(() => undefined);
  }

  async finish(): Promise<void> {
    if (this.state.phase !== "recording" && this.state.phase !== "paused") return;
    this.set({ phase: "finishing", speaking: false, level: -90 });
    this.chunker.flush();
    this.mic.stop();
    const deadline = Date.now() + 90_000;
    while (this.queue.length && Date.now() < deadline && !this.disposed) {
      void this.pump();
      await sleep(250);
    }
    try {
      this.apply(await this.api.finish(this.state.sessionId!));
    } catch (e) {
      this.set({ error: (e as Error).message });
    }
    this.stopTimers();
    await this.save(true);
    this.set({ phase: "finished" });
  }

  /** Start a fresh lecture after finishing (the saved one stays in the library). */
  reset(): void {
    if (this.state.phase !== "finished" && this.state.phase !== "idle") return;
    sessionStorage.removeItem(STORE);
    this.set({ ...INITIAL, groq: this.state.groq, server: this.state.server });
  }

  async save(final = false, subjectId?: number): Promise<void> {
    if (subjectId) this.subjectId = subjectId;
    const sid = this.state.sessionId;
    if (!sid || !this.state.segments.length) return;
    this.set({ saved: { ...this.state.saved, saving: true } });
    try {
      const r = await this.api.save(sid, this.subjectId, final);
      this.savedVersion = this.version;
      this.set({ saved: { ...r, saving: false } });
      if (final) sessionStorage.removeItem(STORE);
    } catch (e) {
      const err = e as HttpError;
      if (err.status === 404) await this.reopen().catch(() => undefined);
      this.set({ saved: { ...this.state.saved, saving: false, error: err.message,
        state: err.kind === "subject_required" ? "needs_subject" : this.state.saved.state } });
    }
  }

  private async autosave(): Promise<void> {
    if (this.version === this.savedVersion || this.state.saved.saving) return;
    if (this.state.saved.state === "needs_subject" && !this.subjectId) return;
    await this.save(false);
  }

  private async reopen(): Promise<void> {
    this.apply(await this.api.openSession(this.state.sessionId!, true, this.state.segments));
  }

  // ------------------------------------------------------------------ network
  private async pump(): Promise<void> {
    if (this.pumping) return;
    this.pumping = true;
    try {
      while (this.queue.length && this.state.sessionId && !this.disposed) {
        const c = this.queue[0];
        try {
          const r = await this.api.postChunk(this.state.sessionId, c, encodeWav(c.pcm));
          this.queue.shift();
          this.failures = 0;
          this.version = Math.max(this.version, r.version);
          this.set({ segments: this.merge(r.segments), language: r.language ?? this.state.language,
            queue: this.queue.length, server: "online", sttError: null });
          this.persistLocal();
        } catch (e) {
          const err = e as HttpError;
          if (err.status === 401) return;
          if (err.status === 400 || err.status === 413) {
            this.queue.shift(); // malformed chunk: retrying would fail forever
            this.set({ queue: this.queue.length, sttError: err.message });
            continue;
          }
          if (err.status === 404) {
            await this.reopen().catch(() => undefined);
          } else if (err.status === 409 && err.kind === "not_active") {
            this.queue.shift();
            continue;
          }
          // offline, rate limited, Groq unavailable or key missing: keep the chunk, retry with backoff.
          this.failures++;
          this.set({ server: err.status === 0 ? "offline" : "online", sttError: err.message });
          await sleep(err.retryAfter ? err.retryAfter * 1000 : Math.min(15_000, 1000 * 2 ** this.failures));
        }
      }
    } finally {
      this.pumping = false;
    }
  }

  private async poll(): Promise<void> {
    const sid = this.state.sessionId;
    if (!sid || this.disposed) return;
    try {
      this.apply(await this.api.getSession(sid, this.version));
    } catch (e) {
      const err = e as HttpError;
      if (err.status === 404 && (this.state.phase === "recording" || this.state.phase === "paused"))
        await this.reopen().catch(() => undefined);
      else if (err.status === 0) this.set({ server: "offline" });
    }
  }

  setServer(server: EngineState["server"], groq?: GroqConnection): void {
    this.set({ server, ...(groq ? { groq } : {}) });
  }

  private stopTimers(): void {
    this.timers.forEach(clearInterval);
    this.timers = [];
  }

  dispose(): void {
    this.disposed = true;
    this.stopTimers();
    this.mic.stop();
  }
}
