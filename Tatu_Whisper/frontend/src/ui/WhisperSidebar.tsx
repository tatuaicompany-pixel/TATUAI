import { memo, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { createApi, type Segment, type Status } from "../engine/api";
import { CaptionEngine, type EngineState } from "../engine/captionEngine";
import * as I from "./icons";
import { LibraryPanel } from "./LibraryPanel";
import { GROQ_LABEL, SettingsPanel } from "./SettingsPanel";
import "./whisper.css";

export interface WhisperSidebarProps {
  token: string | null;
  apiBase: string;
  role: "student" | "teacher" | "admin";
  onUnauthorized?: () => void;
}

type Tab = "live" | "library" | "settings";
const OPEN_KEY = "tatu-whisper-open";
const PANEL = 380;
const WIDE = 720;

// The launcher opens /?whisper=open; the app's redirects (login, home) drop the query, so keep the intent now.
try {
  if (new URLSearchParams(location.search).get("whisper") === "open") localStorage.setItem(OPEN_KEY, "1");
} catch {
  /* storage blocked: the dock button still opens the panel */
}

function readOpen(): boolean {
  try {
    return localStorage.getItem(OPEN_KEY) === "1";
  } catch {
    return false;
  }
}

const pct = (v: number | null | undefined) => `${Math.round((v ?? 0) * 100)}%`;

export function WhisperSidebar(props: WhisperSidebarProps) {
  const tokenRef = useRef(props.token);
  tokenRef.current = props.token;
  const unauthorized = useRef(props.onUnauthorized);
  unauthorized.current = props.onUnauthorized;
  const api = useMemo(() => createApi(props.apiBase, () => tokenRef.current, () => unauthorized.current?.()),
    [props.apiBase]);
  // The engine is created and disposed by the same effect: StrictMode's mount/unmount/mount must not leave a
  // disposed engine behind (a memoized instance would be disposed once and reused dead).
  const [engine, setEngine] = useState<CaptionEngine | null>(null);
  useEffect(() => {
    const e = new CaptionEngine(api);
    setEngine(e);
    return () => e.dispose();
  }, [api]);
  if (!props.token || !engine) return null;
  return <Sidebar {...props} api={api} engine={engine} />;
}

function Sidebar({ role, api, engine }: WhisperSidebarProps & { api: ReturnType<typeof createApi>; engine: CaptionEngine }) {
  const st = useSyncExternalStore(engine.subscribe, engine.getState);

  const [open, setOpen] = useState(readOpen);
  const [wide, setWide] = useState(false);
  const [tab, setTab] = useState<Tab>("live");
  const [status, setStatus] = useState<Status | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(OPEN_KEY, open ? "1" : "0");
    } catch {
      /* private mode */
    }
  }, [open]);

  // Reserve room for the panel on wide screens so it never covers the page; overlay on small screens.
  useEffect(() => {
    const apply = () => {
      const space = open && window.innerWidth >= 1100 ? (wide ? WIDE : PANEL) + 24 : 0;
      document.documentElement.style.setProperty("--tw-sidebar-space", `${space}px`);
    };
    apply();
    window.addEventListener("resize", apply);
    return () => {
      window.removeEventListener("resize", apply);
      document.documentElement.style.setProperty("--tw-sidebar-space", "0px");
    };
  }, [open, wide]);

  // Server + Groq status while idle (sessions report it themselves through the poll).
  useEffect(() => {
    let alive = true;
    const load = () =>
      api.status().then(
        (s) => alive && (setStatus(s), engine.setServer("online", s.groq)),
        (e) => alive && engine.setServer(e?.status === 0 ? "offline" : "online"),
      );
    void load();
    const t = setInterval(load, 30_000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [api, engine]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && wide && setWide(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [wide]);

  const recording = st.phase === "recording";
  const last = st.segments[st.segments.length - 1];

  if (!open) {
    return (
      <div className="tw-root tw-dock">
        {recording && last && <p className="tw-dock-caption" aria-live="polite">{last.corrected ?? last.raw}</p>}
        <button type="button" className={`tw-dock-btn${recording ? " is-live" : ""}`} onClick={() => setOpen(true)}
          aria-label={recording ? "Abrir Tatu_Whisper (legendando)" : "Abrir Tatu_Whisper"}>
          <I.Mic width={26} height={26} />
          {recording && <span className="tw-live-dot" aria-hidden="true" />}
        </button>
      </div>
    );
  }

  return (
    <aside className={`tw-root tw-panel${wide ? " is-wide" : ""}`} aria-label="Tatu_Whisper — legendagem inteligente">
      <header className="tw-head">
        <span className="tw-logo" aria-hidden="true"><I.Wave width={22} height={22} /></span>
        <div className="tw-title">
          <h2>Tatu_Whisper</h2>
          <p>Legendagem inteligente</p>
        </div>
        <button type="button" className="tw-icon-btn" onClick={() => setWide((w) => !w)}
          aria-label={wide ? "Reduzir painel" : "Ampliar painel"} title={wide ? "Reduzir (Esc)" : "Ampliar"}>
          {wide ? <I.Shrink /> : <I.Expand />}
        </button>
        <button type="button" className="tw-icon-btn" onClick={() => { setOpen(false); setWide(false); }}
          aria-label="Recolher painel" title="Recolher (a legendagem continua)">
          <I.ChevronRight />
        </button>
      </header>

      <ConnectionLine st={st} />

      <div className="tw-tabs" role="tablist" aria-label="Seções">
        {([["live", "Legendas"], ["library", "Biblioteca"], ["settings", "Configurações"]] as [Tab, string][]).map(
          ([id, label]) => (
            <button key={id} type="button" role="tab" aria-selected={tab === id} className="tw-tab"
              onClick={() => setTab(id)}>{label}</button>
          ),
        )}
      </div>

      <div className="tw-body">
        {tab === "live" && <LiveTab st={st} engine={engine} api={api} wide={wide} onSettings={() => setTab("settings")} />}
        {tab === "library" && <LibraryPanel api={api} />}
        {tab === "settings" && <SettingsPanel api={api} status={status} onStatus={(s) => { setStatus(s); engine.setServer("online", s.groq); }} canManage={role !== "student"} />}
      </div>
    </aside>
  );
}

function ConnectionLine({ st }: { st: EngineState }) {
  const groq = st.groq?.state ?? "unknown";
  const groqTone = groq === "connected" ? "ok" : groq === "unknown" ? "idle" : groq === "unavailable" ? "warn" : "bad";
  return (
    <div className="tw-conn">
      <span className={`tw-dot is-${st.server === "online" ? "ok" : st.server === "offline" ? "bad" : "idle"}`} />
      <span>{st.server === "online" ? "Servidor conectado" : st.server === "offline" ? "Servidor offline — reconectando" : "Verificando servidor…"}</span>
      <span className="tw-conn-sep" aria-hidden="true" />
      <span className={`tw-dot is-${groqTone}`} />
      <span title={st.groq?.message ?? undefined}>Groq: {GROQ_LABEL[groq] ?? groq}</span>
      {st.language && <span className="tw-lang" title="Idioma identificado">{st.language.toUpperCase()}</span>}
    </div>
  );
}

function LiveTab({ st, engine, api, wide, onSettings }: {
  st: EngineState; engine: CaptionEngine; api: ReturnType<typeof createApi>; wide: boolean; onSettings: () => void;
}) {
  const [view, setView] = useState<"corrected" | "raw">("corrected");
  const [size, setSize] = useState(0);
  const busy = st.phase === "starting" || st.phase === "finishing";
  const level = Math.max(0, Math.min(1, (st.level + 65) / 50));

  const micLabel = {
    idle: st.sessionId ? "Retomar legendagem" : "Iniciar legendagem", starting: "Conectando…",
    recording: "Pausar legendagem", paused: "Retomar legendagem", finishing: "Finalizando…",
    finished: "Iniciar nova aula", error: "Tentar novamente",
  }[st.phase];
  const stateText = {
    idle: st.sessionId ? "Aula interrompida — toque para retomar" : "Pronto para legendar",
    starting: "Conectando…", recording: st.speaking ? "Ouvindo…" : "Gravando", paused: "Pausado",
    finishing: "Concluindo revisão e salvando…", finished: "Aula finalizada", error: "Erro",
  }[st.phase];

  const onMic = () => {
    if (st.phase === "recording") void engine.pause();
    else if (st.phase === "paused") void engine.resume();
    else void engine.start();
  };

  const snrWord = st.snr >= 20 ? "excelente" : st.snr >= 12 ? "bom" : st.snr >= 6 ? "ruidoso" : "muito ruidoso";
  const active = st.phase === "recording" || st.phase === "paused";
  const warning = st.micMessage ?? st.sttError ?? st.error;

  return (
    <div className={`tw-live${wide ? " is-wide" : ""}`}>
      <section className="tw-hero" aria-label="Captação de áudio">
        <div className="tw-meter" aria-hidden="true">
          {[0, 1, 2, 3, 4, 5, 6].map((i) => (
            <span key={i} style={{ height: `${18 + i * 9}%`, opacity: recording(st) && level > i / 7 ? 1 : 0.22 }} />
          ))}
        </div>
        <div className="tw-mic-wrap">
          <button type="button" className={`tw-mic is-${st.phase}`} onClick={onMic} disabled={busy}
            aria-label={micLabel} aria-pressed={st.phase === "recording"}
            style={{ ["--tw-lvl" as string]: recording(st) ? level : 0 }}>
            <span className="tw-mic-core">{st.phase === "recording" ? <I.Pause width={30} height={30} /> : <I.Mic width={30} height={30} />}</span>
          </button>
          <p className="tw-state" role="status">{stateText}</p>
        </div>
        <div className="tw-noise">
          <span className="tw-noise-k">Ruído</span>
          <strong className="tw-num">{active && st.processing ? `${Math.round(st.snr)} dB` : "—"}</strong>
          <span className="tw-noise-v">{active && st.processing ? `SNR ${snrWord}` : "SNR"}</span>
          {st.processing && (
            <span className={`tw-ns${st.processing.noiseSuppression ? "" : " is-off"}`}
              title={`Cancelamento de eco: ${st.processing.echoCancellation ? "sim" : "não"} · Ganho automático: ${st.processing.autoGainControl ? "sim" : "não"} · Isolamento de voz: ${st.processing.voiceIsolation ? "sim" : "não"}`}>
              {st.processing.noiseSuppression ? "Supressão ativa" : "Sem supressão"}
            </span>
          )}
        </div>
      </section>

      {warning && (
        <p className="tw-alert" role="alert">
          <I.Alert width={16} height={16} />
          <span>{warning}</span>
          {st.conflict && <button type="button" className="tw-link" onClick={() => void engine.start(true)}>Assumir aqui</button>}
          {st.groq?.state === "not_configured" && <button type="button" className="tw-link" onClick={onSettings}>Configurar</button>}
        </p>
      )}

      <Academic st={st} />

      <section className="tw-captions" aria-label="Legendas em tempo real">
        <div className="tw-cap-head">
          <h3>Legendas em tempo real</h3>
          <div className="tw-seg" role="group" aria-label="Versão do texto">
            <button type="button" aria-pressed={view === "corrected"} onClick={() => setView("corrected")}>Corrigida</button>
            <button type="button" aria-pressed={view === "raw"} onClick={() => setView("raw")}>Original</button>
          </div>
          <button type="button" className="tw-icon-btn tw-aa" onClick={() => setSize((s) => (s + 1) % 3)}
            aria-label="Tamanho do texto das legendas" title="Tamanho do texto">Aa</button>
        </div>
        <CaptionList segments={st.segments} view={view} size={size} listening={recording(st) && st.speaking}
          queue={st.queue} />
      </section>

      <div className="tw-controls">
        {st.phase === "finished" ? (
          <button type="button" className="tw-btn" onClick={() => void engine.start()}><I.Plus />Nova aula</button>
        ) : (
          <button type="button" className="tw-btn" onClick={() => void engine.finish()} disabled={!active}>
            <I.Stop />Finalizar
          </button>
        )}
        <button type="button" className="tw-btn" onClick={() => void engine.save(st.phase === "finished")}
          disabled={!st.segments.length || !!st.saved.saving || busy}>
          <I.CloudUp />Salvar
        </button>
      </div>

      <SaveLine st={st} engine={engine} api={api} />
    </div>
  );
}

const recording = (st: EngineState) => st.phase === "recording";

function Academic({ st }: { st: EngineState }) {
  const c = st.classification;
  const known = c && c.classification_status === "classified";
  const llm = st.llm.state;
  const note = llm === "classifying" ? "Classificando a aula…" : llm === "correcting" ? "Revisando legendas…"
    : llm === "disabled" ? "Revisão inativa: configure a chave da Groq."
    : !c ? (st.segments.length ? "Aguardando contexto suficiente para classificar." : "A disciplina aparece quando a aula começar.")
    : !known ? "Ainda sem evidência suficiente para classificar." : null;
  return (
    <section className="tw-academic" aria-label="Conteúdo acadêmico" aria-busy={llm === "classifying"}>
      <dl>
        <div><dt><I.Cap width={18} height={18} />Disciplina</dt><dd>{known ? c.subject : "—"}</dd></div>
        <div><dt><I.Book width={18} height={18} />Assunto</dt><dd>{known ? c.topic : "—"}</dd></div>
      </dl>
      {known && (
        <div className="tw-conf">
          <span>Confiança da IA</span>
          <span className="tw-bar" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(c.confidence * 100)}
            aria-label="Confiança da classificação"><i style={{ width: pct(c.confidence) }} /></span>
          <strong className="tw-num">{pct(c.confidence)}</strong>
        </div>
      )}
      {note && <p className={`tw-note${llm === "classifying" || llm === "correcting" ? " is-busy" : ""}`}>{note}</p>}
    </section>
  );
}

function highlight(text: string, terms: string[]) {
  const t = terms.filter((x) => x.trim().length > 1);
  if (!t.length) return text;
  const rx = new RegExp(`(${t.map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return text.split(rx).map((part, i) =>
    i % 2 ? <mark key={i} className="tw-uncertain" title="Trecho incerto: mantido como foi reconhecido">{part}</mark> : part,
  );
}

const CaptionList = memo(function CaptionList({ segments, view, size, listening, queue }: {
  segments: Segment[]; view: "corrected" | "raw"; size: number; listening: boolean; queue: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  useEffect(() => {
    const el = ref.current;
    if (el && pinned.current) el.scrollTop = el.scrollHeight;
  }, [segments, view, size]);

  return (
    <div ref={ref} className={`tw-cap-list is-s${size}`} role="log" aria-live="polite" aria-relevant="additions"
      tabIndex={0} onScroll={(e) => {
        const el = e.currentTarget;
        pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
      }}>
      {!segments.length && <p className="tw-empty">As legendas aparecem aqui assim que a fala for reconhecida.</p>}
      {segments.map((s) => {
        const corrected = view === "corrected" && s.review === "corrected" && s.corrected;
        const text = corrected ? s.corrected! : s.raw;
        const changes = s.changes.map((c) => `“${c.from}” → “${c.to}”`).join("\n");
        return (
          <p key={s.id} className={`tw-cap is-${s.review}`}>
            <time className="tw-num">{fmt(s.start_ms)}</time>
            <span>{view === "corrected" ? highlight(text, s.uncertain) : text}</span>
            {corrected && (
              <span className="tw-cap-mark" role="img" aria-label="Revisado pela IA" title={`Revisado pela IA:\n${changes}`}>
                <I.Check width={14} height={14} />
              </span>
            )}
          </p>
        );
      })}
      {(listening || queue > 0) && (
        <p className="tw-cap-pending" aria-hidden="true"><span /><span /><span />{queue > 1 ? ` ${queue} trechos na fila` : ""}</p>
      )}
    </div>
  );
});

function fmt(ms: number) {
  const s = Math.floor(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function SaveLine({ st, engine, api }: { st: EngineState; engine: CaptionEngine; api: ReturnType<typeof createApi> }) {
  const [subjects, setSubjects] = useState<{ id: number; name: string }[]>([]);
  const [choice, setChoice] = useState("");
  const needs = st.saved.state === "needs_subject";
  useEffect(() => {
    if (needs && !subjects.length) api.subjects().then((s) => setSubjects(s.filter((x) => x.is_active)), () => undefined);
  }, [needs, subjects.length, api]);

  const at = st.saved.at ? new Date(st.saved.at * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }) : null;
  return (
    <div className={`tw-save${st.saved.saving ? " is-saving" : ""}`} aria-live="polite">
      <I.CloudUp width={18} height={18} />
      {st.saved.saving ? <span>Salvando no EduTrack…</span>
        : needs ? (
          <form className="tw-save-form" onSubmit={(e) => { e.preventDefault(); if (choice) void engine.save(st.phase === "finished", Number(choice)); }}>
            <label htmlFor="tw-subject">Disciplina para salvar</label>
            <select id="tw-subject" value={choice} onChange={(e) => setChoice(e.target.value)} required>
              <option value="">Escolha…</option>
              {subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
            <button type="submit" className="tw-link" disabled={!choice}>Salvar</button>
          </form>
        )
        : st.saved.state === "saved" ? <span>Salvo no EduTrack às {at}{st.saved.subject ? ` · ${st.saved.subject}` : ""}</span>
        : <span>{st.segments.length ? "Ainda não salvo — salvamento automático a cada 3 min" : "Nada para salvar ainda"}</span>}
      {st.saved.error && !needs && <span className="tw-save-err" role="alert">{st.saved.error}</span>}
    </div>
  );
}
