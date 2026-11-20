import { useState } from "react";
import { HttpError, type Status, type WhisperApi } from "../engine/api";
import * as I from "./icons";

export const GROQ_LABEL: Record<string, string> = {
  unknown: "não verificado", not_configured: "não configurado", testing: "testando conexão…",
  connected: "conectado", invalid_key: "chave inválida", unavailable: "serviço indisponível",
  model_unavailable: "modelo indisponível",
};
const LEVELS = [
  { v: 1, name: "Leve", hint: "Pontuação, maiúsculas, espaços e ortografia evidente." },
  { v: 2, name: "Contextual", hint: "Também palavras mal reconhecidas e termos da disciplina." },
  { v: 3, name: "Avançada", hint: "Também frases fragmentadas e palavras recuperadas pelo contexto." },
];

export function SettingsPanel({ api, status, onStatus, canManage }: {
  api: WhisperApi; status: Status | null; onStatus: (s: Status) => void; canManage: boolean;
}) {
  const [key, setKey] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState<"" | "save" | "test" | "prefs">("");
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);

  async function run(kind: "save" | "test" | "prefs", fn: () => Promise<Status>, ok: (s: Status) => string | null) {
    setBusy(kind);
    setMsg(null);
    try {
      const s = await fn();
      onStatus(s);
      const text = ok(s);
      if (text) setMsg({ tone: s.groq.state === "connected" ? "ok" : "bad", text });
    } catch (e) {
      setMsg({ tone: "bad", text: (e as HttpError).message });
    } finally {
      setBusy("");
    }
  }

  const g = status?.groq;
  const state = busy === "test" || busy === "save" ? "testing" : g?.state ?? "unknown";
  const tone = state === "connected" ? "ok" : state === "testing" || state === "unknown" ? "idle" : state === "unavailable" ? "warn" : "bad";
  const describe = (s: Status) =>
    s.groq.state === "connected" ? "Conexão confirmada pela Groq." : s.groq.message ?? GROQ_LABEL[s.groq.state];

  return (
    <div className="tw-settings">
      <h3 className="tw-settings-title"><I.Spark width={18} height={18} />Configurações de Inteligência Artificial</h3>

      <section className="tw-field-group" aria-labelledby="tw-key-h">
        <h4 id="tw-key-h">Chave da API Groq</h4>
        <div className="tw-status-line" role="status">
          <span className={`tw-dot is-${tone}`} />
          <strong>{GROQ_LABEL[state] ?? state}</strong>
          {g?.key_masked && <code className="tw-masked">{g.key_masked}</code>}
          {typeof g?.latency_ms === "number" && state === "connected" && <span className="tw-num tw-muted">{g.latency_ms} ms</span>}
        </div>
        {g?.key_source === "ambiente" && (
          <p className="tw-help">Usando a variável de ambiente GROQ_API_KEY do TATU'AI. Salvar uma chave aqui passa a ter prioridade.</p>
        )}
        {g?.message && state !== "connected" && state !== "testing" && <p className="tw-help is-bad">{g.message}</p>}

        <form className="tw-key" onSubmit={(e) => {
          e.preventDefault();
          if (key.trim()) void run("save", () => api.saveKey(key.trim()), (s) => { setKey(""); return describe(s); });
        }}>
          <label htmlFor="tw-key-input" className="tw-sr">Nova chave da API Groq</label>
          <div className="tw-input-wrap">
            <input id="tw-key-input" type={show ? "text" : "password"} value={key} onChange={(e) => setKey(e.target.value)}
              placeholder="gsk_••••••••••••••••" autoComplete="off" spellCheck={false} disabled={!canManage}
              aria-describedby="tw-key-help" />
            <button type="button" className="tw-icon-btn" onClick={() => setShow((v) => !v)} disabled={!canManage}
              aria-label={show ? "Ocultar chave" : "Mostrar chave"} title={show ? "Ocultar" : "Mostrar"}>
              {show ? <I.EyeOff width={18} height={18} /> : <I.Eye width={18} height={18} />}
            </button>
          </div>
          <div className="tw-key-actions">
            <button type="button" className="tw-btn is-small" disabled={!canManage}
              onClick={() => navigator.clipboard?.readText().then((t) => setKey(t.trim()), () =>
                setMsg({ tone: "bad", text: "O navegador bloqueou a área de transferência; use Ctrl+V no campo." }))}>
              <I.Clipboard width={16} height={16} />Colar
            </button>
            <button type="button" className="tw-btn is-small" disabled={!key}
              onClick={() => void navigator.clipboard?.writeText(key)}>
              <I.Copy width={16} height={16} />Copiar
            </button>
            <button type="submit" className="tw-btn is-small is-primary" disabled={!canManage || !key.trim() || !!busy}>
              Salvar conexão
            </button>
            <button type="button" className="tw-btn is-small" disabled={!canManage || !g?.configured || !!busy}
              onClick={() => void run("test", api.testConnection, describe)}>
              Testar conexão
            </button>
          </div>
          <p id="tw-key-help" className="tw-help">
            {canManage
              ? "A chave fica só no servidor (arquivo .env do Tatu_Whisper) e nunca volta para o navegador; ela é testada na Groq antes de ser salva."
              : "Somente professores e administradores alteram a chave."}
          </p>
        </form>
        {msg && <p className={`tw-help is-${msg.tone}`} role="alert">{msg.text}</p>}
      </section>

      <section className="tw-field-group" aria-labelledby="tw-models-h">
        <h4 id="tw-models-h">Modelos</h4>
        <label className="tw-row">
          <span>Transcrição (Whisper)</span>
          <select value={status?.stt_model ?? ""} disabled={!canManage || !status}
            onChange={(e) => void run("prefs", () => api.saveSettings({ stt_model: e.target.value }), () => null)}>
            <option value="whisper-large-v3-turbo">Turbo · mais rápido</option>
            <option value="whisper-large-v3">Large v3 · mais preciso</option>
          </select>
        </label>
        <div className="tw-row">
          <span>Revisão e classificação</span>
          <code className="tw-masked">{status?.llm_model ?? "—"}</code>
        </div>
        <label className="tw-row">
          <span>Idioma da fala</span>
          <select value={status?.language ?? "auto"} disabled={!canManage || !status}
            onChange={(e) => void run("prefs", () => api.saveSettings({ language: e.target.value }), () => null)}>
            <option value="auto">Automático</option>
            <option value="pt">Português</option>
            <option value="en">Inglês</option>
            <option value="es">Espanhol</option>
          </select>
        </label>
      </section>

      <section className="tw-field-group" aria-labelledby="tw-review-h">
        <h4 id="tw-review-h">Revisão das legendas</h4>
        <label className="tw-row tw-switch-row">
          <span>Revisão automática pela IA</span>
          <input type="checkbox" role="switch" className="tw-switch" checked={!!status?.auto_review}
            disabled={!canManage || !status}
            onChange={(e) => void run("prefs", () => api.saveSettings({ auto_review: e.target.checked }), () => null)} />
        </label>
        <div className="tw-levels" role="radiogroup" aria-label="Nível de correção">
          {LEVELS.map((l) => (
            <button key={l.v} type="button" role="radio" aria-checked={status?.correction_level === l.v}
              className="tw-level" disabled={!canManage || !status}
              onClick={() => void run("prefs", () => api.saveSettings({ correction_level: l.v }), () => null)}>
              <strong>Nível {l.v} · {l.name}</strong>
              <span>{l.hint}</span>
            </button>
          ))}
        </div>
        <p className="tw-help">
          A transcrição original do Whisper é sempre preservada. Correções com baixa confiança, que acrescentem
          conteúdo ou resumam o texto são recusadas e o trecho fica marcado como incerto.
        </p>
      </section>
    </div>
  );
}
