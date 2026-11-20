import type { Subject } from "../types";
import type { Filters } from "../hooks/useDashboard";

interface Props {
  subjects: Subject[];
  filters: Filters;
  onChange: (next: Filters) => void;
  showCompare?: boolean;
}

export default function DashboardFilters({ subjects, filters, onChange, showCompare = true }: Props) {
  return (
    <div className="card filters">
      <div className="field">
        <label htmlFor="f-start">Início</label>
        <input
          id="f-start"
          type="date"
          className="input"
          value={filters.startDate}
          onChange={(e) => onChange({ ...filters, startDate: e.target.value })}
        />
      </div>
      <div className="field">
        <label htmlFor="f-end">Fim</label>
        <input
          id="f-end"
          type="date"
          className="input"
          value={filters.endDate}
          onChange={(e) => onChange({ ...filters, endDate: e.target.value })}
        />
      </div>
      <div className="field">
        <label htmlFor="f-demo">Dados</label>
        <select
          id="f-demo"
          className="select"
          value={filters.demo}
          onChange={(e) => onChange({ ...filters, demo: e.target.value })}
        >
          <option value="">Todos</option>
          <option value="false">Somente reais</option>
          <option value="true">Somente simulados</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="f-subjects">Matérias</label>
        <select
          id="f-subjects"
          className="select"
          multiple
          size={3}
          value={filters.subjectIds}
          onChange={(e) =>
            onChange({
              ...filters,
              subjectIds: Array.from(e.target.selectedOptions, (o) => o.value),
            })
          }
        >
          {subjects.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
      </div>
      {showCompare && (
        <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6, minWidth: 0 }}>
          <input
            type="checkbox"
            checked={filters.compare}
            onChange={(e) => onChange({ ...filters, compare: e.target.checked })}
          />
          <span>Comparar período anterior</span>
        </label>
      )}
    </div>
  );
}
