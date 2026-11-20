import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { EmptyState, ErrorState, LoadingState } from "../components/ui";
import { useAuth } from "../context/auth";
import type { StudentQuiz } from "../types";

const DIFF_LABELS: Record<string, string> = {
  easy: "Fácil",
  medium: "Médio",
  hard: "Difícil",
};

export default function QuizzesPage() {
  const { token } = useAuth();
  const [quizzes, setQuizzes] = useState<StudentQuiz[] | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .quizzes(token ?? "")
      .then(setQuizzes)
      .catch((e) => setError(e instanceof Error ? e.message : "Erro ao carregar quizzes."))
      .finally(() => setLoading(false));
  }, [token]);

  return (
    <div>
      <div className="page-title">
        <h1>Quizzes</h1>
        <div className="subtitle">Quizzes disponíveis para suas matérias.</div>
      </div>

      {loading && <LoadingState />}
      {error && !loading && <ErrorState message={error} />}
      {!loading && !error && quizzes?.length === 0 && (
        <EmptyState title="Nenhum quiz disponível" description="Quando houver quizzes publicados para suas turmas, eles aparecerão aqui." />
      )}

      <div className="grid grid-2">
        {quizzes?.map((q) => (
          <Link key={q.id} to={`/quizzes/${q.id}`} className="card" style={{ color: "var(--text)", textDecoration: "none", display: "block" }}>
            <h3 style={{ marginBottom: 6 }}>{q.title}</h3>
            {q.description && <p style={{ color: "var(--text-muted)", fontSize: "0.88rem" }}>{q.description}</p>}
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", fontSize: "0.78rem", color: "var(--text-muted)" }}>
              <span className="badge badge-real">{DIFF_LABELS[q.difficulty] ?? q.difficulty}</span>
              <span>{q.questions.length} questão{q.questions.length === 1 ? "" : "s"}</span>
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}
