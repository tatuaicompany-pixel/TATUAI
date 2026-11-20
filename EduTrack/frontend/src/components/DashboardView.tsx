import { formatDuration, formatPercent } from "../lib/format";
import type { Dashboard } from "../types";
import {
  AccuracyOverTimeChart,
  ComparisonPanel,
  QuizPerformanceChart,
  StudyPerDayChart,
  SubjectHoursChart,
  TrendPanel,
} from "./charts";
import { DataSourceBanner, Kpi } from "./ui";

export default function DashboardView({ data }: { data: Dashboard }) {
  const s = data.summary;
  return (
    <>
      <DataSourceBanner source={data.data_source} />

      <div className="kpis">
        <Kpi value={`${s.total_study_hours}h`} label="Horas de estudo" />
        <Kpi value={String(s.days_studied)} label="Dias com estudo" />
        <Kpi value={String(s.sessions)} label="Sessões" />
        <Kpi value={formatDuration(s.avg_session_seconds)} label="Média por sessão" />
        <Kpi value={String(s.quizzes_completed)} label="Quizzes concluídos" />
        <Kpi value={formatPercent(s.accuracy_rate)} label="Taxa de acerto" />
      </div>

      {data.comparison && <ComparisonPanel comparison={data.comparison} />}

      <div className="grid grid-2">
        <StudyPerDayChart points={data.study_per_day} />
        <AccuracyOverTimeChart points={data.accuracy_over_time} />
        <SubjectHoursChart subjects={data.by_subject} />
        <QuizPerformanceChart subjects={data.by_subject} />
      </div>

      <div style={{ marginTop: 16 }}>
        <TrendPanel trends={data.trends} />
      </div>
    </>
  );
}
