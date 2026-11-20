import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../context/auth";
import { initials } from "../lib/format";
import type { Role } from "../types";
import { BrandLockup } from "./Logo";
import { roleBadgeLabel } from "./ui";

const NAV: Record<Role, { to: string; label: string; end?: boolean }[]> = {
  student: [
    { to: "/dashboard", label: "Painel", end: true },
    { to: "/estudo", label: "Cronômetro" },
    { to: "/quizzes", label: "Quizzes" },
  ],
  teacher: [{ to: "/turmas", label: "Turmas", end: true }],
  admin: [
    { to: "/admin", label: "Usuários", end: true },
    { to: "/turmas", label: "Turmas" },
  ],
};

export default function AppLayout({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  function handleLogout() {
    logout();
    navigate("/login", { replace: true });
  }

  const nav = user ? NAV[user.role] ?? [] : [];

  return (
    <div className="app">
      <aside className="sidebar">
        <BrandLockup />
        <nav className="sidebar-nav">
          {nav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `nav-item${isActive ? " active" : ""}`}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="main">
        <div className="topbar">
          <div />
          {user && (
            <div className="user">
              <span className="role-badge">{roleBadgeLabel(user.role)}</span>
              <div className="avatar" aria-hidden>
                {initials(user.display_name)}
              </div>
              <div>
                <div style={{ fontWeight: 600, lineHeight: 1.1 }}>{user.display_name}</div>
                <button
                  className="btn btn-ghost"
                  onClick={handleLogout}
                  style={{ padding: "2px 4px", fontSize: "0.8rem" }}
                  type="button"
                >
                  Sair
                </button>
              </div>
            </div>
          )}
        </div>
        {children}
      </main>
    </div>
  );
}
