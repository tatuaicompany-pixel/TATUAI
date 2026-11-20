/**
 * Per-chunk client telemetry. Times are performance.now() milliseconds on this page.
 *   endToCaption   = caption on screen − arrival of the last voiced frame   (what the reader perceives)
 *   startToCaption = caption on screen − arrival of the first voiced frame  (wait for the first words)
 *   closeWait      = chunk cut − last voiced frame        (segmentation)
 *   queueWait      = first send − chunk cut               (backlog / retries ahead)
 *   network        = round trip − server time             (transport)
 *   server, groq   = reported by the backend
 */
export interface ChunkRecord {
  seq: number;
  audioMs: number;
  bytes: number;
  firstSpeechAt: number;
  lastSpeechAt: number;
  emittedAt: number;
  sentAt?: number;
  lastSentAt?: number;
  respAt?: number;
  shownAt?: number;
  attempts: number;
  failures: number;
  serverMs?: number;
  groqMs?: number;
  segments?: number;
  outcome: "pending" | "ok" | "dropped";
}

export interface Stat {
  n: number;
  mean?: number;
  max?: number;
  p50?: number;
  p90?: number;
  p95?: number;
  p99?: number;
}

export function percentile(values: number[], p: number): number | undefined {
  if (!values.length) return undefined;
  const s = [...values].sort((a, b) => a - b);
  return s[Math.max(0, Math.ceil((p / 100) * s.length) - 1)];
}

export function stat(values: number[]): Stat {
  const v = values.filter((x) => Number.isFinite(x));
  if (!v.length) return { n: 0 };
  const r = (x: number | undefined) => (x === undefined ? undefined : Math.round(x));
  return {
    n: v.length,
    mean: r(v.reduce((a, b) => a + b, 0) / v.length),
    max: r(Math.max(...v)),
    p50: r(percentile(v, 50)),
    p90: r(percentile(v, 90)),
    p95: r(percentile(v, 95)),
    p99: r(percentile(v, 99)),
  };
}

export function summarize(records: ChunkRecord[], reviews: number[], startedAt: number | null, now: number) {
  const done = records.filter((r) => r.outcome === "ok" && r.respAt !== undefined);
  const shown = (r: ChunkRecord) => r.shownAt ?? r.respAt!;
  const attempts = records.reduce((a, r) => a + r.attempts, 0);
  const minutes = startedAt ? Math.max((now - startedAt) / 60000, 1 / 60) : 0;
  return {
    chunks: records.length,
    delivered: done.length,
    dropped: records.filter((r) => r.outcome === "dropped").length,
    pending: records.filter((r) => r.outcome === "pending").length,
    attempts,
    failureRate: attempts ? +(records.reduce((a, r) => a + r.failures, 0) / attempts).toFixed(3) : 0,
    retransmissionRate: records.length ? +((attempts - records.length) / records.length).toFixed(3) : 0,
    requestsPerMin: minutes ? +(attempts / minutes).toFixed(1) : 0,
    kbPerMin: minutes ? +(records.reduce((a, r) => a + r.bytes, 0) / 1024 / minutes).toFixed(1) : 0,
    audioMs: stat(done.map((r) => r.audioMs)),
    endToCaption: stat(done.map((r) => shown(r) - r.lastSpeechAt)),
    startToCaption: stat(done.map((r) => shown(r) - r.firstSpeechAt)),
    closeWait: stat(done.map((r) => r.emittedAt - r.lastSpeechAt)),
    queueWait: stat(done.map((r) => (r.sentAt ?? r.emittedAt) - r.emittedAt)),
    network: stat(done.map((r) => r.respAt! - r.lastSentAt! - (r.serverMs ?? 0))),
    server: stat(done.map((r) => r.serverMs ?? NaN)),
    groq: stat(done.map((r) => r.groqMs ?? NaN)),
    review: stat(reviews),
  };
}

export type TelemetrySummary = ReturnType<typeof summarize>;
