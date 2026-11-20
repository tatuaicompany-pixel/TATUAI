import type { ReactNode } from "react";
import type { DataSource } from "../types";

export function Spinner() {
  return <div className="spinner" aria-label="Carregando" />;
}

export function LoadingState({ label = "Carregando…" }: { label?: string }) {
  return (
    <div className="loading-row">
      <Spinner />
      <span>{label}</span>
    </div>
  );
}

function AlertIcon() {
  return (
    <svg width="32" height="32" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="1.5" />
      <path d="M12 7.5v5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
      <circle cx="12" cy="16" r="1" fill="currentColor" />
    </svg>
  );
}

function InboxIcon() {
  return (
    <svg width="32" height="32" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect x="3" y="5" width="18" height="14" rx="2" stroke="currentColor" strokeWidth="1.5" />
      <path d="M4 13h4l2 3h4l2-3h4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="state">
      <div className="icon"><AlertIcon /></div>
      <h3>Não foi possível carregar</h3>
      <p>{message}</p>
      {onRetry && (
        <button className="btn btn-secondary" onClick={onRetry} type="button">
          Tentar novamente
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, description }: { title: string; description?: string }) {
  return (
    <div className="state">
      <div className="icon"><InboxIcon /></div>
      <h3>{title}</h3>
      {description && <p>{description}</p>}
    </div>
  );
}

export function Kpi({ value, label }: { value: ReactNode; label: string }) {
  return (
    <div className="kpi">
      <div className="value">{value}</div>
      <div className="label">{label}</div>
    </div>
  );
}

export function DataSourceBanner({ source }: { source: DataSource }) {
  const map: Record<string, { cls: string; text: string }> = {
    demo: { cls: "banner-demo", text: "Dados simulados (demonstração) — não representam alunos reais." },
    real: { cls: "banner-real", text: "Dados reais." },
    mixed: { cls: "banner-mixed", text: "Atenção: este painel mistura dados reais e simulados." },
    empty: { cls: "banner-empty", text: "Sem dados no período selecionado." },
  };
  const m = map[source.source] ?? map.empty;
  return <div className={`banner ${m.cls}`}>{m.text}</div>;
}

export function roleBadgeLabel(role: string): string {
  if (role === "teacher") return "Professor";
  if (role === "admin") return "Administrador";
  return "Aluno";
}
