import DashboardFilters from "../components/DashboardFilters";
import DashboardView from "../components/DashboardView";
import { ErrorState, LoadingState } from "../components/ui";
import { useAuth } from "../context/auth";
import { useDashboard } from "../hooks/useDashboard";

export default function StudentDashboardPage() {
  const { token } = useAuth();
  const { data, subjects, filters, setFilters, loading, error, retry } = useDashboard(token ?? "", "student");

  return (
    <div>
      <div className="page-title">
        <h1>Painel de evolução</h1>
        <div className="subtitle">Acompanhe seu tempo de estudo e desempenho.</div>
      </div>

      <DashboardFilters subjects={subjects} filters={filters} onChange={setFilters} />

      {loading && !data && <LoadingState />}
      {error && !data && <ErrorState message={error} onRetry={retry} />}
      {data && <DashboardView data={data} />}
    </div>
  );
}
