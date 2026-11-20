import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import { AuthProvider } from "../context/auth";
import LoginPage from "./LoginPage";

vi.mock("../api", () => ({
  api: {
    login: vi.fn(),
    me: vi.fn(),
    subjects: vi.fn(),
    dashboard: vi.fn(),
    classOverview: vi.fn(),
    users: vi.fn(),
    currentSession: vi.fn(),
    startSession: vi.fn(),
    pauseSession: vi.fn(),
    resumeSession: vi.fn(),
    endSession: vi.fn(),
    heartbeat: vi.fn(),
    quizzes: vi.fn(),
    quiz: vi.fn(),
    startAttempt: vi.fn(),
    submitAttempt: vi.fn(),
  },
}));

function renderLogin() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("LoginPage", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.mocked(api.login).mockReset();
  });

  it("shows validation error when fields are empty", async () => {
    renderLogin();
    fireEvent.click(screen.getByRole("button", { name: /entrar/i }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Preencha e-mail e senha");
    });
  });

  it("shows a friendly message when login fails", async () => {
    vi.mocked(api.login).mockRejectedValue(new Error("Credenciais inválidas"));
    renderLogin();

    fireEvent.change(screen.getByLabelText(/e-mail/i), { target: { value: "a@b.com" } });
    fireEvent.change(screen.getByLabelText(/senha/i), { target: { value: "12345678" } });
    fireEvent.click(screen.getByRole("button", { name: /entrar/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Credenciais inválidas");
    });
  });
});
