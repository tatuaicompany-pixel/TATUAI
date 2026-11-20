import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { LoadingState } from "../components/ui";
import { useAuth } from "../context/auth";
import { formatClock, formatDuration } from "../lib/format";
import { ApiError } from "../lib/http";
import type { StudySession, Subject } from "../types";

function newEventId(): string {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

function message(e: unknown): string {
  return e instanceof Error ? e.message : "Erro inesperado.";
}

export default function StudyTimerPage() {
  const { token } = useAuth();
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectId, setSubjectId] = useState("");
  const [session, setSession] = useState<StudySession | null>(null);
  const [fetchedAt, setFetchedAt] = useState<number>(Date.now());
  const [, setTick] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const applySession = useCallback((s: StudySession) => {
    setSession(s);
    setFetchedAt(Date.now());
  }, []);

  // Load subjects and recover any open session (handles reload/reconnect).
  useEffect(() => {
    api
      .subjects(token ?? "")
      .then(setSubjects)
      .catch(() => setSubjects([]));
    api
      .currentSession(token ?? "")
      .then(applySession)
      .catch((e) => {
        if (!(e instanceof ApiError && e.status === 404)) setError(message(e));
      })
      .finally(() => setLoading(false));
  }, [token, applySession]);

  // Cosmetic clock tick only — the server remains the authority for duration.
  useEffect(() => {
    const id = setInterval(() => setTick((t) => t + 1), 1000);
    return () => clearInterval(id);
  }, []);

  // Heartbeat while active so the server does not mark the session abandoned.
  useEffect(() => {
    if (!session || session.status !== "active" || !token) return;
    const id = setInterval(() => {
      api
        .heartbeat(token, session.id)
        .then(applySession)
        .catch(() => {});
    }, 30000);
    return () => clearInterval(id);
  }, [session?.id, session?.status, token, applySession]);

  async function run(fn: () => Promise<StudySession>, ok?: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const s = await fn();
      applySession(s);
      if (ok) setNotice(ok);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  async function start() {
    if (!subjectId) {
      setError("Selecione uma matéria.");
      return;
    }
    await run(() => api.startSession(token ?? "", Number(subjectId), newEventId()), "Sessão iniciada.");
  }

  async function end() {
    if (!session) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const s = await api.endSession(token ?? "", session.id, newEventId());
      setNotice(`Sessão encerrada. Tempo efetivo: ${formatDuration(s.effective_duration_seconds)}.`);
      setSession(null);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  const subjectName = subjects.find((s) => s.id === session?.subject_id)?.name ?? `Matéria #${session?.subject_id}`;
  const display = session
    ? session.live_duration_seconds +
      (session.status === "active" ? Math.max(0, Math.floor((Date.now() - fetchedAt) / 1000)) : 0)
    : 0;
  const active = session?.status === "active";
  const paused = session?.status === "paused";

  if (loading) return <LoadingState label="Carregando sessão…" />;

  return (
    <div>
      <div className="page-title">
        <h1>Cronômetro de estudo</h1>
        <div className="subtitle">O tempo oficial é calculado pelo servidor, não pelo navegador.</div>
      </div>

      {error && (
        <div className="banner banner-error" role="alert">
          {error}
        </div>
      )}
      {notice && <div className="banner banner-real">{notice}</div>}

      {session && (active || paused) ? (
        <div className="card" style={{ maxWidth: 480, margin: "0 auto" }}>
          <h3 style={{ textAlign: "center", marginTop: 0 }}>{subjectName}</h3>
          <div className="timer-status">
            {active ? (
              <span className="badge" style={{ background: "var(--success-bg)", color: "var(--success)" }}>
                Em andamento
              </span>
            ) : (
              <span className="badge" style={{ background: "var(--warning-bg)", color: "var(--warning)" }}>
                Pausada
              </span>
            )}
          </div>
          <div className="timer-display">{formatClock(display)}</div>
          <p style={{ textAlign: "center", color: "var(--text-muted)", fontSize: "0.85rem" }}>
            Tempo efetivo acumulado: {formatDuration(session.effective_duration_seconds)}
            {session.pause_count ? ` · ${session.pause_count} pausa${session.pause_count === 1 ? "" : "s"}` : ""}
          </p>
          <div className="timer-controls">
            {active ? (
              <button
                className="btn btn-secondary"
                onClick={() => run(() => api.pauseSession(token ?? "", session.id, newEventId()))}
                disabled={busy}
              >
                Pausar
              </button>
            ) : (
              <button
                className="btn btn-primary"
                onClick={() => run(() => api.resumeSession(token ?? "", session.id, newEventId()))}
                disabled={busy}
              >
                Retomar
              </button>
            )}
            <button className="btn btn-danger" onClick={end} disabled={busy}>
              Encerrar
            </button>
          </div>
        </div>
      ) : (
        <div className="card" style={{ maxWidth: 480, margin: "0 auto" }}>
          <h3 style={{ marginTop: 0 }}>Iniciar sessão de estudo</h3>
          <div className="field">
            <label htmlFor="subject">Matéria</label>
            <select id="subject" className="select" value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
              <option value="">Selecione…</option>
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>
          <button className="btn btn-primary" onClick={start} disabled={busy} style={{ width: "100%" }}>
            {busy ? "Iniciando…" : "Iniciar sessão"}
          </button>
        </div>
      )}
    </div>
  );
}

