import type { ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatPercent, shortDate } from "../lib/format";
import type { AccuracyPoint, Comparison, DayPoint, SubjectMetric, Trend } from "../types";
import { TREND_LABELS } from "../types";
import { EmptyState } from "./ui";

/**
 * Paleta dos gráficos (premium) — espelha os tokens --c* do index.css.
 * Hex literais aqui porque variáveis CSS são instáveis dentro de atributos
 * de apresentação SVG (fill/stroke) em alguns navegadores.
 */
const COLORS = {
  primary: "#35b6f5",
  deep: "#147cb8",
  success: "#0f6a48",
  danger: "#c23b3b",
  neutral: "#c1cddb",
  grid: "#e3eaf2",
  tick: "#667085",
};

interface TooltipEntry {
  dataKey?: string | number;
  name?: string | number;
  value?: number | string;
  color?: string;
  fill?: string;
}

interface ChartTooltipProps {
  active?: boolean;
  payload?: TooltipEntry[];
  label?: string | number;
  labelFormatter?: (label: string | number) => string;
  formatter?: (value: number | string, name: string | number) => [string, string];
}

function ChartTooltip({ active, payload, label, labelFormatter, formatter }: ChartTooltipProps) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="chart-tooltip">
      {label != null && label !== "" && (
        <div className="chart-tooltip-title">{labelFormatter ? labelFormatter(label) : label}</div>
      )}
      {payload.map((entry, i) => {
        const value = entry.value ?? 0;
        const name = entry.name ?? "";
        const [displayValue, displayName] = formatter
          ? formatter(value, name)
          : [String(value), String(name)];
        return (
          <div className="chart-tooltip-row" key={i}>
            <span className="chart-tooltip-dot" style={{ background: entry.color || entry.fill }} />
            <span className="chart-tooltip-name">{displayName}</span>
            <span className="chart-tooltip-value">{displayValue}</span>
          </div>
        );
      })}
    </div>
  );
}

function ChartCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>{title}</h3>
      {children}
    </div>
  );
}

const AXIS = { tickLine: false, axisLine: false, fontSize: 11, tick: { fill: COLORS.tick } };
const CURSOR = { fill: "rgba(53, 182, 245, 0.08)" };

export function StudyPerDayChart({ points }: { points: DayPoint[] }) {
  if (!points.length) return <EmptyState title="Tempo de estudo por dia" description="Sem sessões no período." />;
  return (
    <ChartCard title="Tempo de estudo por dia (horas)">
      <ResponsiveContainer width="100%" height={260}>
        <BarChart data={points}>
          <CartesianGrid strokeDasharray="3 3" stroke={COLORS.grid} vertical={false} />
          <XAxis dataKey="date" tickFormatter={shortDate} {...AXIS} />
          <YAxis {...AXIS} />
          <Tooltip
            cursor={CURSOR}
            content={<ChartTooltip labelFormatter={(l) => shortDate(String(l))} formatter={(v) => [`${v} h`, "Horas"]} />}
          />
          <Bar dataKey="hours" fill={COLORS.primary} name="Horas" radius={[6, 6, 0, 0]} maxBarSize={36} />
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function AccuracyOverTimeChart({ points }: { points: AccuracyPoint[] }) {
  if (!points.length) return <EmptyState title="Evolução da taxa de acerto" description="Sem tentativas avaliadas no período." />;
  return (
    <ChartCard title="Evolução da taxa de acerto">
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={points}>
          <CartesianGrid strokeDasharray="3 3" stroke={COLORS.grid} vertical={false} />
          <XAxis dataKey="date" tickFormatter={shortDate} {...AXIS} />
          <YAxis domain={[0, 1]} tickFormatter={(v: number) => formatPercent(v)} {...AXIS} />
          <Tooltip
            cursor={CURSOR}
            content={<ChartTooltip labelFormatter={(l) => shortDate(String(l))} formatter={(v) => [formatPercent(v as number), "Taxa de acerto"]} />}
          />
          <Line
            type="monotone"
            dataKey="accuracy"
            stroke={COLORS.primary}
            strokeWidth={2.5}
            strokeLinecap="round"
            dot={false}
            activeDot={{ r: 4 }}
            name="Taxa de acerto"
          />
        </LineChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function SubjectHoursChart({ subjects }: { subjects: SubjectMetric[] }) {
  if (!subjects.length) return <EmptyState title="Distribuição por matéria" description="Sem dados de estudo." />;
  return (
    <ChartCard title="Horas e sessões por matéria">
      <ResponsiveContainer width="100%" height={260}>
        <BarChart data={subjects}>
          <CartesianGrid strokeDasharray="3 3" stroke={COLORS.grid} vertical={false} />
          <XAxis dataKey="name" {...AXIS} />
          <YAxis yAxisId="left" {...AXIS} />
          <YAxis yAxisId="right" orientation="right" {...AXIS} />
          <Tooltip
            cursor={CURSOR}
            content={<ChartTooltip formatter={(v, name) => (name === "Horas" ? [`${v} h`, "Horas"] : [`${v}`, String(name)])} />}
          />
          <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12, color: COLORS.tick }} />
          <Bar yAxisId="left" dataKey="study_hours" fill={COLORS.primary} name="Horas" radius={[6, 6, 0, 0]} maxBarSize={24} />
          <Bar yAxisId="right" dataKey="sessions" fill={COLORS.deep} name="Sessões" radius={[6, 6, 0, 0]} maxBarSize={24} />
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function QuizPerformanceChart({ subjects }: { subjects: SubjectMetric[] }) {
  if (!subjects.length) return <EmptyState title="Desempenho nos quizzes" description="Sem tentativas registradas." />;
  return (
    <ChartCard title="Acertos, erros e não respondidas por matéria">
      <ResponsiveContainer width="100%" height={260}>
        <BarChart data={subjects}>
          <CartesianGrid strokeDasharray="3 3" stroke={COLORS.grid} vertical={false} />
          <XAxis dataKey="name" {...AXIS} />
          <YAxis {...AXIS} />
          <Tooltip cursor={CURSOR} content={<ChartTooltip />} />
          <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12, color: COLORS.tick }} />
          <Bar dataKey="correct" stackId="a" fill={COLORS.success} name="Acertos" />
          <Bar dataKey="incorrect" stackId="a" fill={COLORS.danger} name="Erros" />
          <Bar dataKey="unanswered" stackId="a" fill={COLORS.neutral} name="Não respondidas" radius={[6, 6, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function TrendPanel({ trends }: { trends: Trend[] }) {
  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Análise longitudinal por matéria</h3>
      {!trends.length && (
        <EmptyState title="Sem tentativas avaliadas" description="Ainda não há dados suficientes para classificar tendências." />
      )}
      <div className="kpis">
        {trends.map((t) => (
          <div className="kpi" key={t.subject_id}>
            <div className="label">{t.name}</div>
            <div className="value" style={{ fontSize: "1rem", paddingTop: 6 }}>
              {TREND_LABELS[t.trend] ?? t.trend}
            </div>
            <div className="label">
              {t.attempts} tentativa{t.attempts === 1 ? "" : "s"}
              {t.slope !== null ? ` · ${t.slope >= 0 ? "+" : ""}${t.slope.toFixed(2)}` : ""}
            </div>
          </div>
        ))}
      </div>
      <p style={{ fontSize: "0.75rem", color: "var(--text-muted)", marginTop: 8 }}>
        Critério: mínimo de 4 tentativas; melhora se inclinação ≥ +0,02, queda se ≤ −0,02; caso contrário, estabilidade.
        Questões discursivas não avaliadas não são contadas como erros.
      </p>
    </div>
  );
}

export function ComparisonPanel({ comparison }: { comparison: Comparison }) {
  const rows = [
    { k: "total_study_seconds", label: "Horas de estudo", fmt: (v: number) => `${Math.round(v / 3600)}h` },
    { k: "days_studied", label: "Dias", fmt: (v: number) => `${v}` },
    { k: "sessions", label: "Sessões", fmt: (v: number) => `${v}` },
    { k: "quizzes_completed", label: "Quizzes", fmt: (v: number) => `${v}` },
    { k: "accuracy_rate", label: "Taxa de acerto", fmt: (v: number) => formatPercent(v) },
  ];
  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <h3 style={{ marginTop: 0 }}>Comparação com período anterior (duração equivalente)</h3>
      <div className="kpis">
        {rows.map((r) => {
          const d = comparison.delta[r.k];
          const color = d === null ? "var(--text-muted)" : d >= 0 ? "var(--success)" : "var(--danger)";
          return (
            <div className="kpi" key={r.k}>
              <div className="value" style={{ color }}>
                {d === null ? "—" : `${d >= 0 ? "+" : ""}${r.fmt(d)}`}
              </div>
              <div className="label">{r.label}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

