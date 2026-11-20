export type Role = "student" | "teacher" | "admin";

export interface User {
  id: number;
  email: string;
  display_name: string;
  role: Role;
  account_status: string;
  is_demo: boolean;
  created_at: string;
}

export interface Subject {
  id: number;
  name: string;
  description?: string | null;
  knowledge_area?: string | null;
  teacher_id?: number | null;
  is_active: boolean;
  is_demo: boolean;
  created_at: string;
}

export interface StudySession {
  id: number;
  subject_id: number;
  status: string;
  started_at: string;
  ended_at?: string | null;
  effective_duration_seconds: number;
  live_duration_seconds: number;
  paused_seconds: number;
  pause_count: number;
  end_reason?: string | null;
  is_demo: boolean;
}

export type QuestionType =
  | "multiple_choice"
  | "true_false"
  | "short_answer"
  | "essay"
  | "calculation"
  | "text_interpretation"
  | "problem_solving"
  | "contextualized";

export interface Option {
  key: string;
  text: string;
}

export interface StudentQuestion {
  id: number;
  position: number;
  prompt: string;
  question_type: QuestionType;
  options?: Option[] | null;
  difficulty: string;
}

export interface StudentQuiz {
  id: number;
  subject_id: number;
  title: string;
  description?: string | null;
  difficulty: string;
  status: string;
  questions: StudentQuestion[];
}

export interface AttemptAnswerOut {
  question_id: number;
  is_correct: boolean | null;
  score: number | null;
}

export interface Attempt {
  id: number;
  quiz_id: number;
  attempt_number: number;
  status: string;
  score: number | null;
  correct_count: number;
  incorrect_count: number;
  unanswered_count: number;
  questions_answered: number;
  started_at: string;
  submitted_at?: string | null;
  answers: AttemptAnswerOut[];
}

export interface Summary {
  total_study_seconds: number;
  total_study_hours: number;
  days_studied: number;
  sessions: number;
  avg_session_seconds: number;
  quizzes_completed: number;
  correct: number;
  incorrect: number;
  unanswered: number;
  accuracy_rate: number | null;
}

export interface DayPoint {
  date: string;
  seconds: number;
  hours: number;
}

export interface SubjectMetric {
  subject_id: number;
  name: string;
  study_seconds: number;
  study_hours: number;
  sessions: number;
  correct: number;
  incorrect: number;
  unanswered: number;
  attempts: number;
  accuracy_rate: number | null;
}

export interface AccuracyPoint {
  date: string;
  accuracy: number | null;
  correct: number;
  total: number;
  attempts: number;
}

export interface Trend {
  subject_id: number;
  name: string;
  attempts: number;
  trend: string;
  slope: number | null;
  scores: number[];
}

export interface DataSource {
  has_demo: boolean;
  has_real: boolean;
  source: string;
}

export interface Comparison {
  current: Summary;
  previous: Summary;
  delta: Record<string, number | null>;
}

export interface Dashboard {
  summary: Summary;
  study_per_day: DayPoint[];
  by_subject: SubjectMetric[];
  accuracy_over_time: AccuracyPoint[];
  trends: Trend[];
  data_source: DataSource;
  comparison?: Comparison;
  student_count?: number;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export const TREND_LABELS: Record<string, string> = {
  improvement: "Melhora observada",
  stable: "Estabilidade observada",
  decline: "Queda observada",
  insufficient_data: "Dados insuficientes",
};

export const QUESTION_TYPE_LABELS: Record<QuestionType, string> = {
  multiple_choice: "Múltipla escolha",
  true_false: "Verdadeiro ou falso",
  short_answer: "Resposta curta",
  essay: "Discursiva",
  calculation: "Cálculo",
  text_interpretation: "Interpretação de texto",
  problem_solving: "Resolução de problemas",
  contextualized: "Questão contextualizada",
};

export const ROLE_LABELS: Record<Role, string> = {
  student: "Aluno",
  teacher: "Professor",
  admin: "Administrador",
};
