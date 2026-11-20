import { useEffect, useMemo, useState } from "react";
import type { LibraryDetail, LibraryItem, WhisperApi } from "../engine/api";
import * as I from "./icons";

const date = (iso: string | null) =>
  iso ? new Date(iso).toLocaleDateString("pt-BR", { day: "2-digit", month: "short", year: "numeric" }) : "";
const mins = (ms: number | null) => (ms ? `${Math.max(1, Math.round(ms / 60000))} min` : "");

export function LibraryPanel({ api }: { api: WhisperApi }) {
  const [q, setQ] = useState("");
  const [subject, setSubject] = useState<number | null>(null);
  const [items, setItems] = useState<LibraryItem[] | null>(null);
  const [all, setAll] = useState<LibraryItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      api.library(q.trim() || undefined, subject ?? undefined).then(
        (r) => { setItems(r); setError(null); if (!q.trim() && subject === null) setAll(r); },
        (e) => setError((e as Error).message),
      );
    }, q ? 300 : 0);
    return () => clearTimeout(t);
  }, [api, q, subject]);

  const subjects = useMemo(() => {
    const m = new Map<number, string>();
    all.forEach((i) => m.set(i.subject_id, i.subject ?? "—"));
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1], "pt-BR"));
  }, [all]);

  const groups = useMemo(() => {
    const g = new Map<string, Map<string, LibraryItem[]>>();
    (items ?? []).forEach((i) => {
      const s = g.get(i.subject ?? "—") ?? new Map<string, LibraryItem[]>();
      s.set(i.topic, [...(s.get(i.topic) ?? []), i]);
      g.set(i.subject ?? "—", s);
    });
    return [...g.entries()].sort((a, b) => a[0].localeCompare(b[0], "pt-BR"));
  }, [items]);

  if (open !== null) return <Detail api={api} id={open} onBack={() => setOpen(null)} />;

  return (
    <div className="tw-library">
      <label className="tw-search">
        <I.Search width={18} height={18} />
        <span className="tw-sr">Pesquisar materiais</span>
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder="Pesquisar assunto, palavra-chave ou trecho" />
      </label>
      {subjects.length > 1 && (
        <div className="tw-chips" role="group" aria-label="Filtrar por disciplina">
          <button type="button" aria-pressed={subject === null} onClick={() => setSubject(null)}>Todas</button>
          {subjects.map(([id, name]) => (
            <button key={id} type="button" aria-pressed={subject === id} onClick={() => setSubject(id)}>{name}</button>
          ))}
        </div>
      )}
      {error && <p className="tw-alert" role="alert"><I.Alert width={16} height={16} /><span>{error}</span></p>}
      {items === null && !error && <p className="tw-empty">Carregando materiais…</p>}
      {items?.length === 0 && (
        <p className="tw-empty">
          {q || subject !== null ? "Nenhum material corresponde à pesquisa." : "As aulas salvas no EduTrack aparecem aqui, organizadas por disciplina e assunto."}
        </p>
      )}
      {groups.map(([subj, topics]) => (
        <section key={subj} className="tw-lib-group" aria-label={subj}>
          <h3>{subj}</h3>
          {[...topics.entries()].map(([topic, list]) => list.map((i) => (
            <button key={i.lecture_id} type="button" className="tw-lib-item" onClick={() => setOpen(i.lecture_id)}>
              <span className="tw-lib-top">
                <strong>{topic}</strong>
                <time className="tw-num">{date(i.created_at)}</time>
              </span>
              {i.summary && <span className="tw-lib-sum">{i.summary}</span>}
              <span className="tw-lib-meta">
                {i.keywords.slice(0, 4).join(" · ")}
                {i.duration_ms ? <span className="tw-num"> · {mins(i.duration_ms)}</span> : null}
                {i.status !== "completed" && <span> · em andamento</span>}
              </span>
            </button>
          )))}
        </section>
      ))}
    </div>
  );
}

function Detail({ api, id, onBack }: { api: WhisperApi; id: number; onBack: () => void }) {
  const [d, setD] = useState<LibraryDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<"corrected" | "raw">("corrected");
  useEffect(() => {
    api.libraryItem(id).then(setD, (e) => setError((e as Error).message));
  }, [api, id]);

  return (
    <article className="tw-detail">
      <button type="button" className="tw-back" onClick={onBack}><I.ChevronLeft width={18} height={18} />Biblioteca</button>
      {error && <p className="tw-alert" role="alert"><I.Alert width={16} height={16} /><span>{error}</span></p>}
      {!d && !error && <p className="tw-empty">Carregando…</p>}
      {d && (
        <>
          <h3>{d.topic}</h3>
          <p className="tw-detail-meta">
            {d.subject}{d.knowledge_area ? ` · ${d.knowledge_area}` : ""} · <time>{date(d.created_at)}</time>
            {d.duration_ms ? <> · <span className="tw-num">{mins(d.duration_ms)}</span></> : null}
            {typeof d.confidence === "number" && <> · confiança <span className="tw-num">{Math.round(d.confidence * 100)}%</span></>}
          </p>
          {d.summary && <p className="tw-detail-sum">{d.summary}</p>}
          {!!d.keywords.length && (
            <ul className="tw-tags" aria-label="Palavras-chave">{d.keywords.map((k) => <li key={k}>{k}</li>)}</ul>
          )}
          {!!d.subtopics.length && <p className="tw-detail-line"><strong>Subassuntos:</strong> {d.subtopics.join(", ")}</p>}
          {!!d.concepts.length && <p className="tw-detail-line"><strong>Conceitos:</strong> {d.concepts.join(", ")}</p>}
          {!!d.definitions.length && (
            <dl className="tw-defs">
              {d.definitions.map((x) => <div key={x.term}><dt>{x.term}</dt><dd>{x.definition}</dd></div>)}
            </dl>
          )}
          {!!d.formulas.length && (
            <ul className="tw-formulas" aria-label="Fórmulas">{d.formulas.map((f) => <li key={f}><code>{f}</code></li>)}</ul>
          )}
          {!!d.names.length && (
            <p className="tw-detail-line"><strong>Nomes citados:</strong> {d.names.map((n) => `${n.name} (${n.kind})`).join(", ")}</p>
          )}
          <div className="tw-cap-head">
            <h4>Transcrição</h4>
            <div className="tw-seg" role="group" aria-label="Versão da transcrição">
              <button type="button" aria-pressed={view === "corrected"} onClick={() => setView("corrected")}>Corrigida</button>
              <button type="button" aria-pressed={view === "raw"} onClick={() => setView("raw")}>Original</button>
            </div>
          </div>
          <div className="tw-transcript">
            {(d.transcripts[view] ?? []).map((s) => (
              <p key={s.sequence} className={d.review[String(s.sequence)] ? `is-${d.review[String(s.sequence)].state}` : ""}>
                <time className="tw-num">{Math.floor(s.start_ms / 60000)}:{String(Math.floor(s.start_ms / 1000) % 60).padStart(2, "0")}</time>
                <span>{s.text}</span>
              </p>
            ))}
          </div>
        </>
      )}
    </article>
  );
}
