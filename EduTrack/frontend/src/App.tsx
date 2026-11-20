import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { WhisperSidebar } from "@tatu-whisper";
import AppLayout from "./components/layout";
import { Spinner } from "./components/ui";
import { AuthProvider, useAuth } from "./context/auth";
import { API_BASE } from "./lib/http";
import AdminUsersPage from "./pages/AdminUsersPage";
import LoginPage from "./pages/LoginPage";
import QuizAttemptPage from "./pages/QuizAttemptPage";
import QuizzesPage from "./pages/QuizzesPage";
import StudentDashboardPage from "./pages/StudentDashboardPage";
import StudyTimerPage from "./pages/StudyTimerPage";
import TeacherOverviewPage from "./pages/TeacherOverviewPage";
import type { Role } from "./types";

function HomeRedirect() {
  const { user } = useAuth();
  if (user?.role === "teacher") return <Navigate to="/turmas" replace />;
  if (user?.role === "admin") return <Navigate to="/admin" replace />;
  return <Navigate to="/dashboard" replace />;
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { token, loading } = useAuth();
  if (loading) {
    return (
      <div className="state">
        <Spinner />
      </div>
    );
  }
  if (!token) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function RequireRole({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user } = useAuth();
  if (!user || !roles.includes(user.role)) return <Navigate to="/" replace />;
  return <>{children}</>;
}

/** Mounted once, outside the routes: navigating between pages never interrupts captioning. */
function WhisperDock() {
  const { token, user, logout } = useAuth();
  if (!token || !user) return null;
  return <WhisperSidebar token={token} apiBase={API_BASE} role={user.role} onUnauthorized={logout} />;
}

function withLayout(children: ReactNode) {
  return (
    <RequireAuth>
      <AppLayout>{children}</AppLayout>
    </RequireAuth>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/" element={<RequireAuth><HomeRedirect /></RequireAuth>} />
          <Route path="/dashboard" element={withLayout(<RequireRole roles={["student"]}><StudentDashboardPage /></RequireRole>)} />
          <Route path="/estudo" element={withLayout(<RequireRole roles={["student"]}><StudyTimerPage /></RequireRole>)} />
          <Route path="/quizzes" element={withLayout(<RequireRole roles={["student"]}><QuizzesPage /></RequireRole>)} />
          <Route path="/quizzes/:id" element={withLayout(<RequireRole roles={["student"]}><QuizAttemptPage /></RequireRole>)} />
          <Route path="/turmas" element={withLayout(<RequireRole roles={["teacher", "admin"]}><TeacherOverviewPage /></RequireRole>)} />
          <Route path="/admin" element={withLayout(<RequireRole roles={["admin"]}><AdminUsersPage /></RequireRole>)} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <WhisperDock />
      </BrowserRouter>
    </AuthProvider>
  );
}
