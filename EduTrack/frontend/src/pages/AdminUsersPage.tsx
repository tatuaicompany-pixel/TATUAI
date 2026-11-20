import { useEffect, useState } from "react";
import { api } from "../api";
import { EmptyState, ErrorState, LoadingState, roleBadgeLabel } from "../components/ui";
import { useAuth } from "../context/auth";
import { formatDateBR } from "../lib/format";
import type { User } from "../types";

export default function AdminUsersPage() {
  const { token } = useAuth();
  const [users, setUsers] = useState<User[] | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .users(token ?? "")
      .then(setUsers)
      .catch((e) => setError(e instanceof Error ? e.message : "Erro ao carregar usuários."))
      .finally(() => setLoading(false));
  }, [token]);

  return (
    <div>
      <div className="page-title">
        <h1>Usuários</h1>
        <div className="subtitle">Contas e perfis de acesso.</div>
      </div>

      {loading && <LoadingState />}
      {error && !loading && <ErrorState message={error} />}
      {!loading && !error && users?.length === 0 && <EmptyState title="Nenhum usuário" />}

      {users && users.length > 0 && (
        <div className="card">
          <table className="table">
            <thead>
              <tr>
                <th>Nome</th>
                <th>E-mail</th>
                <th>Perfil</th>
                <th>Status</th>
                <th>Dados</th>
                <th>Criado em</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>{u.display_name}</td>
                  <td>{u.email}</td>
                  <td>{roleBadgeLabel(u.role)}</td>
                  <td>{u.account_status}</td>
                  <td>{u.is_demo ? <span className="badge badge-demo">Simulado</span> : <span className="badge badge-real">Real</span>}</td>
                  <td>{formatDateBR(u.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
