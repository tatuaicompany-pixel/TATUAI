import DashboardFilters from "../components/DashboardFilters";
import DashboardView from "../components/DashboardView";
import { ErrorState, LoadingState } from "../components/ui";
import { useAuth } from "../context/auth";
import { useDashboard } from "../hooks/useDashboard";

export default function TeacherOverviewPage() {
  const { token } = useAuth();
  const { data, subjects, filters, setFilters, loading, error, retry } = useDashboard(token ?? "", "class");

  return (
    <div>
      <div className="page-title">
        <h1>Visão geral das turmas</h1>
        <div className="subtitle">
          Indicadores agregados dos alunos das suas turmas
          {data?.student_count !== undefined ? ` (${data.student_count} aluno${data.student_count === 1 ? "" : "s"})` : ""}.
        </div>
      </div>

      <DashboardFilters subjects={subjects} filters={filters} onChange={setFilters} showCompare={false} />

      {loading && !data && <LoadingState />}
      {error && !data && <ErrorState message={error} onRetry={retry} />}
      {data && <DashboardView data={data} />}
    </div>
  );
}
