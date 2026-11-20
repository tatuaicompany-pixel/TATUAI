import { useCallback, useEffect, useState } from "react";
import { api, type DashboardParams } from "../api";
import type { Dashboard, Subject } from "../types";

export interface Filters {
  startDate: string;
  endDate: string;
  demo: string;
  subjectIds: string[];
  compare: boolean;
}

export const EMPTY_FILTERS: Filters = {
  startDate: "",
  endDate: "",
  demo: "",
  subjectIds: [],
  compare: false,
};

export function useDashboard(token: string, mode: "student" | "class") {
  const [data, setData] = useState<Dashboard | null>(null);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    if (!token) return;
    setLoading(true);
    setError("");
    const params: DashboardParams = {};
    if (filters.startDate && filters.endDate) {
      params.start_date = filters.startDate;
      params.end_date = filters.endDate;
    }
    if (filters.subjectIds.length) params.subject_ids = filters.subjectIds.join(",");
    if (filters.demo) params.demo = filters.demo as "true" | "false";
    if (filters.compare) params.compare = true;

    const call = mode === "student" ? api.dashboard(token, params) : api.classOverview(token, params);
    call
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "Erro ao carregar o painel."))
      .finally(() => setLoading(false));
  }, [token, mode, filters]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    api
      .subjects(token)
      .then(setSubjects)
      .catch(() => setSubjects([]));
  }, [token]);

  return { data, subjects, filters, setFilters, loading, error, retry: load };
}
