import { request } from "../lib/http";
import type {
  Attempt,
  Dashboard,
  StudentQuiz,
  StudySession,
  Subject,
  TokenPair,
  User,
} from "../types";

export interface DashboardParams {
  start_date?: string;
  end_date?: string;
  subject_ids?: string;
  demo?: "true" | "false";
  compare?: boolean;
  student_id?: number;
}

function query(params: DashboardParams): string {
  const q = new URLSearchParams();
  if (params.start_date) q.set("start_date", params.start_date);
  if (params.end_date) q.set("end_date", params.end_date);
  if (params.subject_ids) q.set("subject_ids", params.subject_ids);
  if (params.demo) q.set("demo", params.demo);
  if (params.compare) q.set("compare", "true");
  if (params.student_id !== undefined) q.set("student_id", String(params.student_id));
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const api = {
  login(email: string, password: string): Promise<TokenPair> {
    return request<TokenPair>("/auth/login", { method: "POST", body: { email, password } });
  },

  me(token: string): Promise<User> {
    return request<User>("/auth/me", { token });
  },

  subjects(token: string): Promise<Subject[]> {
    return request<Subject[]>("/subjects", { token });
  },

  dashboard(token: string, params: DashboardParams = {}): Promise<Dashboard> {
    return request<Dashboard>(`/metrics/dashboard${query(params)}`, { token });
  },

  classOverview(token: string, params: DashboardParams = {}): Promise<Dashboard> {
    return request<Dashboard>(`/metrics/class-overview${query(params)}`, { token });
  },

  users(token: string): Promise<User[]> {
    return request<User[]>("/users", { token });
  },

  // Study sessions (server is the time authority)
  currentSession(token: string): Promise<StudySession> {
    return request<StudySession>("/study-sessions/current", { token });
  },

  startSession(token: string, subjectId: number, clientEventId: string): Promise<StudySession> {
    return request<StudySession>("/study-sessions/start", {
      method: "POST",
      token,
      body: { subject_id: subjectId, client_event_id: clientEventId, source: "web" },
    });
  },

  pauseSession(token: string, sessionId: number, clientEventId: string): Promise<StudySession> {
    return request<StudySession>(`/study-sessions/${sessionId}/pause`, {
      method: "POST",
      token,
      body: { client_event_id: clientEventId },
    });
  },

  resumeSession(token: string, sessionId: number, clientEventId: string): Promise<StudySession> {
    return request<StudySession>(`/study-sessions/${sessionId}/resume`, {
      method: "POST",
      token,
      body: { client_event_id: clientEventId },
    });
  },

  endSession(token: string, sessionId: number, clientEventId: string): Promise<StudySession> {
    return request<StudySession>(`/study-sessions/${sessionId}/end`, {
      method: "POST",
      token,
      body: { client_event_id: clientEventId, reason: "user_ended" },
    });
  },

  heartbeat(token: string, sessionId: number): Promise<StudySession> {
    return request<StudySession>(`/study-sessions/${sessionId}/heartbeat`, {
      method: "POST",
      token,
    });
  },

  // Quizzes and attempts
  quizzes(token: string): Promise<StudentQuiz[]> {
    return request<StudentQuiz[]>("/quizzes", { token });
  },

  quiz(token: string, quizId: number): Promise<StudentQuiz> {
    return request<StudentQuiz>(`/quizzes/${quizId}`, { token });
  },

  startAttempt(token: string, quizId: number): Promise<Attempt> {
    return request<Attempt>(`/quizzes/${quizId}/attempts`, { method: "POST", token });
  },

  submitAttempt(
    token: string,
    attemptId: number,
    answers: { question_id: number; answer: unknown }[],
    responseTimeSeconds?: number,
  ): Promise<Attempt> {
    return request<Attempt>(`/attempts/${attemptId}/submit`, {
      method: "POST",
      token,
      body: { answers, response_time_seconds: responseTimeSeconds },
    });
  },
};
