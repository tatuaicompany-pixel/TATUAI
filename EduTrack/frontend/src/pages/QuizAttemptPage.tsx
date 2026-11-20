import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { ErrorState, LoadingState } from "../components/ui";
import { useAuth } from "../context/auth";
import { formatPercent } from "../lib/format";
import type { Attempt, StudentQuestion, StudentQuiz } from "../types";
import { QUESTION_TYPE_LABELS } from "../types";

type Phase = "loading" | "ready" | "attempting" | "submitted";

function answerValueFor(q: StudentQuestion, raw: string | null): unknown {
  if (q.question_type === "multiple_choice") return raw ? { key: raw } : null;
  if (q.question_type === "true_false") return raw === "true";
  return raw; // short_answer, calculation, essay, etc.
}

export default function QuizAttemptPage() {
  const { id } = useParams();
  const quizId = Number(id);
  const { token } = useAuth();

  const [quiz, setQuiz] = useState<StudentQuiz | null>(null);
  const [attempt, setAttempt] = useState<Attempt | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const startedAtRef = useRef<number>(0);

  useEffect(() => {
    api
      .quiz(token ?? "", quizId)
      .then(setQuiz)
      .catch((e) => setError(e instanceof Error ? e.message : "Erro ao carregar o quiz."))
      .finally(() => setPhase((p) => (p === "loading" ? "ready" : p)));
  }, [token, quizId]);

  async function begin() {
    setBusy(true);
    setError("");
    try {
      startedAtRef.current = Date.now();
      const a = await api.startAttempt(token ?? "", quizId);
      setAttempt(a);
      setPhase("attempting");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erro ao iniciar a tentativa.");
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    setBusy(true);
    setError("");
    const payload = quiz!.questions
      .filter((q) => answers[q.id] !== undefined && answers[q.id] !== "")
      .map((q) => ({ question_id: q.id, answer: answerValueFor(q, answers[q.id]) }));
    const elapsed = Math.round((Date.now() - startedAtRef.current) / 1000);
    try {
      const a = await api.submitAttempt(token ?? "", attempt!.id, payload, elapsed);
      setAttempt(a);
      setPhase("submitted");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erro ao enviar as respostas.");
    } finally {
      setBusy(false);
    }
  }

  function setAnswer(qid: number, value: string) {
    setAnswers((prev) => ({ ...prev, [qid]: value }));
  }

  if (phase === "loading") return <LoadingState label="Carregando quiz…" />;
  if (!quiz) return <ErrorState message={error || "Quiz não encontrado."} />;

  return (
    <div>
      <div className="page-title">
        <Link to="/quizzes" className="btn btn-ghost" style={{ padding: 0, marginBottom: 8 }}>
          ← Voltar aos quizzes
        </Link>
        <h1>{quiz.title}</h1>
        <div className="subtitle">{quiz.description}</div>
      </div>

      {error && (
        <div className="banner banner-error" role="alert">
          {error}
        </div>
      )}

      {phase === "ready" && (
        <div className="card">
          <p>
            Este quiz tem <strong>{quiz.questions.length}</strong> questão{quiz.questions.length === 1 ? "" : "s"}.
          </p>
          <button className="btn btn-primary" onClick={begin} disabled={busy}>
            {busy ? "Iniciando…" : "Iniciar tentativa"}
          </button>
        </div>
      )}

      {phase === "attempting" && (
        <>
          <div className="grid" style={{ gridTemplateColumns: "1fr" }}>
            {quiz.questions.map((q) => (
              <QuestionInput key={q.id} question={q} value={answers[q.id] ?? ""} onChange={setAnswer} />
            ))}
          </div>
          <div style={{ display: "flex", gap: 12, marginTop: 8 }}>
            <button className="btn btn-primary" onClick={submit} disabled={busy}>
              {busy ? "Enviando…" : "Enviar respostas"}
            </button>
          </div>
        </>
      )}

      {phase === "submitted" && attempt && <ResultView quiz={quiz} attempt={attempt} />}
    </div>
  );
}

function QuestionInput({
  question,
  value,
  onChange,
}: {
  question: StudentQuestion;
  value: string;
  onChange: (qid: number, value: string) => void;
}) {
  const isEssayLike = ["essay", "text_interpretation", "problem_solving", "contextualized"].includes(question.question_type);
  const isShortText = ["short_answer", "calculation"].includes(question.question_type);

  return (
    <div className="question">
      <div className="q-title">
        {question.position}. {question.prompt}{" "}
        <span style={{ color: "var(--text-subtle)", fontWeight: 400, fontSize: "0.75rem" }}>
          ({QUESTION_TYPE_LABELS[question.question_type]})
        </span>
      </div>

      {question.question_type === "multiple_choice" &&
        question.options?.map((opt) => (
          <label key={opt.key} className={`option${value === opt.key ? " selected" : ""}`}>
            <input
              type="radio"
              name={`q-${question.id}`}
              value={opt.key}
              checked={value === opt.key}
              onChange={() => onChange(question.id, opt.key)}
            />
            <span>
              <strong>{opt.key})</strong> {opt.text}
            </span>
          </label>
        ))}

      {question.question_type === "true_false" && (
        <>
          {["true", "false"].map((v) => (
            <label key={v} className={`option${value === v ? " selected" : ""}`}>
              <input
                type="radio"
                name={`q-${question.id}`}
                value={v}
                checked={value === v}
                onChange={() => onChange(question.id, v)}
              />
              <span>{v === "true" ? "Verdadeiro" : "Falso"}</span>
            </label>
          ))}
        </>
      )}

      {isEssayLike && (
        <textarea
          className="textarea"
          rows={4}
          value={value}
          onChange={(e) => onChange(question.id, e.target.value)}
          placeholder="Sua resposta…"
        />
      )}

      {isShortText && (
        <input
          className="input"
          value={value}
          onChange={(e) => onChange(question.id, e.target.value)}
          placeholder={question.question_type === "calculation" ? "Resultado numérico" : "Resposta"}
        />
      )}
    </div>
  );
}

function ResultView({ quiz, attempt }: { quiz: StudentQuiz; attempt: Attempt }) {
  const byQuestion = new Map(attempt.answers.map((a) => [a.question_id, a]));
  const pendingReview = attempt.answers.some((a) => a.is_correct === null);

  return (
    <div>
      <div className="card" style={{ marginBottom: 16 }}>
        <h3 style={{ marginTop: 0 }}>Resultado</h3>
        <div className="kpis">
          <div className="kpi">
            <div className="value">{formatPercent(attempt.score)}</div>
            <div className="label">Pontuação</div>
          </div>
          <div className="kpi">
            <div className="value" style={{ color: "var(--success)" }}>
              {attempt.correct_count}
            </div>
            <div className="label">Acertos</div>
          </div>
          <div className="kpi">
            <div className="value" style={{ color: "var(--danger)" }}>
              {attempt.incorrect_count}
            </div>
            <div className="label">Erros</div>
          </div>
          <div className="kpi">
            <div className="value">{attempt.unanswered_count}</div>
            <div className="label">Não respondidas</div>
          </div>
        </div>
        {pendingReview && (
          <div className="banner banner-empty">Questões discursivas aguardam avaliação do professor.</div>
        )}
        <Link to="/quizzes" className="btn btn-secondary">
          Voltar aos quizzes
        </Link>
      </div>

      <div className="grid" style={{ gridTemplateColumns: "1fr" }}>
        {quiz.questions.map((q) => {
          const a = byQuestion.get(q.id);
          const ok = a?.is_correct;
          return (
            <div className="question" key={q.id}>
              <div className="q-title">
                {q.position}. {q.prompt}
              </div>
              {ok === true && <span className="badge badge-real">Correta</span>}
              {ok === false && <span className="badge badge-mixed">Incorreta</span>}
              {ok === null && <span className="badge badge-empty">Aguardando avaliação</span>}
              {ok === undefined && <span className="badge badge-empty">Não respondida</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}


