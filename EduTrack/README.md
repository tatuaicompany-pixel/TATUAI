# TATU — Plataforma Educacional Inteligente (MVP)

> Repositório/projeto interno originalmente nomeado "EduTrack"; a **marca do produto é
> TATU** e o frontend carrega essa identidade. O `app_name` do backend permanece
> "EduTrack" (nome interno, sem impacto funcional) para evitar mudanças amplas.

Protótipo de plataforma educacional inspirada no Moodle, com identidade própria,
voltada ao Ensino Médio brasileiro. Acompanha a evolução acadêmica dos alunos
(tempo de estudo, frequência, quizzes, tendências), oferece exercícios gerados por
IA e um módulo de legendagem automática de aulas.

> **Status atual:** Fases 1 (Fundação), 2 (Registro de aprendizagem) e 3
> (Dashboard) concluídas e testadas; **frontend funcional (TATU)** finalizado.
> As demais fases (IA, legendagem) serão adicionadas incrementalmente.
> ⚠️ **Pendência registrada:** PostgreSQL validado apenas em renderização de SQL
> (offline); ainda não executado contra um servidor real antes da produção.

## Identidade visual (TATU)

A identidade visual agora é conduzida pelos assets oficiais do ecossistema TATU
(`logo_tatu_azul.png`) e por uma paleta azul "TATU Premium", consolidada em
tokens compartilhados no `frontend/src/index.css`:

- **Marca:** mascote oficial `logo_tatu_azul.png` (nunca redesenhado em CSS/SVG),
  usado com `object-fit: contain` e referenciado a partir de `/public`.
- **Cores:** azul principal `#35b6f5`, hover `#159fe8`, azul profundo `#147cb8`;
  texto `#172033` / `#667085`; fundo `#f5f8fc`; superfícies `#ffffff`; bordas
  `#e3eaf2`; sucesso `#0f6a48`, atenção `#9a6212`, erro `#c23b3b`.
- **Tipografia:** stack de sistema (sem fontes externas), títulos com peso forte.
- **Princípios:** hierarquia clara, espaçamento equilibrado, estados de interação
  definidos, responsivo desktop/mobile, contraste acessível e `prefers-reduced-motion`.

---

## 1. Arquitetura

```
EduTrack/
├── backend/                 # FastAPI (Python 3.13)
│   ├── app/
│   │   ├── core/            # config (env), security (bcrypt + JWT)
│   │   ├── db/              # engine, session, get_db
│   │   ├── models/          # SQLAlchemy 2.0 — 20 tabelas (seção 4 do escopo)
│   │   ├── schemas/         # Pydantic v2 (validação de entrada)
│   │   ├── api/             # deps (auth/RBAC) + routers v1
│   │   ├── services/        # camada de serviço (cronômetro, quizzes, métricas, acesso)
│   │   └── seed/            # matérias padrão + admin + dados sintéticos
│   ├── alembic/             # migrações versionadas
│   └── tests/               # pytest
├── frontend/                # React + TypeScript + Recharts (painel de evolução)
├── docker-compose.yml       # PostgreSQL dedicado (opcional)
├── .env.example             # sem credenciais reais
└── README.md
```

- **Backend:** FastAPI + SQLAlchemy 2.0 + Alembic + Pydantic v2.
- **Banco:** plugável. Padrão local = **SQLite** (arquivo `.db` — base independente).
  Produção = **PostgreSQL dedicado** via `DATABASE_URL` ou `docker-compose.yml`.
- **Autenticação:** JWT (access + refresh) no header `Authorization: Bearer` (mitiga CSRF),
  senha com `bcrypt`, papéis `admin` / `teacher` / `student`.
- **Frontend:** React + TypeScript + Recharts (painel de evolução, fase 3).
- **IA textual:** API Qwen (fase 4). **ASR:** camada separada (fase 5).

## 2. Modelo de dados (20 tabelas)

`users`, `teachers`, `students`, `subjects`, `teacher_subjects`, `classes`,
`class_members`, `class_subjects`, `study_sessions`, `study_session_events`,
`learning_events`, `quizzes`, `quiz_questions`, `quiz_attempts`,
`attempt_answers`, `lectures`, `transcripts`, `transcript_segments`,
`audit_logs`, `app_settings`.

Campos de status usam `VARCHAR` (portável entre SQLite e PostgreSQL); integridade
referencial via chaves estrangeiras em todas as tabelas; coluna `is_demo` isola
dados sintéticos de registros reais.

## 3. Pré-requisitos

- Python **3.13+**
- (opcional, produção) PostgreSQL 16 ou Docker

## 4. Instalação e configuração

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# Copiar e ajustar variáveis de ambiente (sem credenciais reais):
Copy-Item ..\.env.example .env
```

Variáveis principais (ver `.env.example`): `DATABASE_URL`, `SECRET_KEY`,
`QWEN_API_KEY`, `QWEN_MODEL_ID`, `ASR_*`, `SESSION_*`.

> ⚠️ **"Qwen 27B" é um nome comercial.** O identificador real do modelo e o
> endpoint **devem ser confirmados com o provedor** antes de habilitar a geração.
> O valor padrão em `.env.example` é um placeholder.

## 5. Banco de dados

SQLite (padrão, já funcional):

```powershell
$env:DATABASE_URL="sqlite:///./edutrack.db"   # já é o default
.\.venv\Scripts\python.exe -m alembic upgrade head
```

PostgreSQL dedicado (opcional):

```powershell
docker compose up -d db
$env:DATABASE_URL="postgresql+psycopg://edutrack:edutrack@localhost:5432/edutrack"
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Criar nova migração após alterar modelos:
`.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "descricao"`

> Nota (Windows): o launcher `.exe` do Alembic pode reportar falso erro de
> stderr no PowerShell. Use `python -m alembic ...` para evitar isso.

## 6. Seed inicial

```powershell
# 15 matérias padrão do Ensino Médio (idempotente):
.\.venv\Scripts\python.exe -m app.seed.subjects

# Usuário administrador inicial:
.\.venv\Scripts\python.exe -m app.seed.admin --email admin@edutrack.com --name Administrador --password "troque-esta-senha"

# Dados sintéticos de demonstração (reprodutíveis, is_demo=True):
.\.venv\Scripts\python.exe -m app.seed.demo            # alunos/professor fictícios, sessões, quizzes
.\.venv\Scripts\python.exe -m app.seed.demo --remove   # remove apenas dados simulados (não apaga dados reais)
```

## 7. Executar

Backend:

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

- Documentação interativa (Swagger): <http://127.0.0.1:8000/docs>
- Health: `GET /api/v1/health`

Frontend (painel de evolução — TATU):

```powershell
cd frontend
npm install
npm run dev        # http://localhost:5173
npm run build      # typecheck (tsc) + build de produção (Vite)
npm test           # testes do frontend (Vitest + Testing Library)
```

O frontend consome `http://localhost:8000/api/v1` (configurável via `VITE_API_URL`).

Telas: **login**, **painel do aluno** (KPIs + 5 gráficos + filtros + comparação),
**cronômetro de estudo** (iniciar/pausar/retomar/encerrar — servidor é a autoridade
do tempo), **quizzes** (listar, responder, submeter, resultado), **painel docente**
(`/metrics/class-overview`) e **administração** (lista de usuários). Navegação por
perfil: aluno (Painel/Cronômetro/Quizzes), professor (Turmas), admin (Usuários/Turmas).

## 8. Testes

Backend:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

Frontend:

```powershell
cd frontend
npm test   # Vitest (format, cliente HTTP, formulário de login)
```

Cobertura das Fases 1–3: autenticação, separação de permissões, CRUD de matérias,
turmas/matrículas, **cronômetro** (ciclo de vida, idempotência, transições
inválidas, isolamento de propriedade, acúmulo de tempo, abandono, concorrência e
índice único parcial), **quizzes/tentativas** (criação, publicação, pontuação no
servidor, isolamento do gabarito, submissão duplicada, isolamento entre turmas),
**dados sintéticos** (flags `is_demo`, reprodutibilidade e remoção) e **métricas**
(fuso horário no agrupamento por dia, filtros de período/matéria, sessões
pausadas/abandonadas/canceladas, questões discursivas, estados vazios, isolamento
demo×real, comparação de períodos e permissões).

## 9. API (Fases 1–3)

| Método | Rota | Acesso |
|---|---|---|
| GET | `/api/v1/health` | público |
| POST | `/api/v1/auth/register` | público (cria aluno) |
| POST | `/api/v1/auth/login` | público |
| POST | `/api/v1/auth/refresh` | público (com refresh token) |
| GET | `/api/v1/auth/me` | autenticado |
| GET/POST/PATCH | `/api/v1/users`, `/users/{id}` | admin |
| POST | `/api/v1/users/{id}/deactivate` | admin |
| GET | `/api/v1/subjects` | autenticado (aluno vê só ativas) |
| POST/PATCH | `/api/v1/subjects`, `/subjects/{id}` | admin/teacher |
| POST | `/api/v1/subjects/{id}/deactivate` | admin/teacher |
| GET/POST/PATCH | `/api/v1/classes`, `/classes/{id}` | admin/teacher |
| POST | `/api/v1/classes/{id}/members` | admin/teacher |
| POST | `/api/v1/classes/{id}/subjects` | admin/teacher |
| POST | `/api/v1/study-sessions/start` | student |
| GET | `/api/v1/study-sessions/current` | student |
| POST | `/api/v1/study-sessions/{id}/pause` · `/resume` · `/end` · `/heartbeat` | student (dono) |
| POST | `/api/v1/study-sessions/reconcile` | admin |
| GET/POST | `/api/v1/quizzes`, `/quizzes/{id}` | autenticado (gabarito só para admin/teacher) |
| POST | `/api/v1/quizzes/{id}/publish` | admin/teacher |
| POST | `/api/v1/quizzes/{id}/attempts` | student |
| POST | `/api/v1/attempts/{id}/submit` | student (dono) |
| GET | `/api/v1/metrics/dashboard` | aluno (próprio); professor (aluno da turma); admin (qualquer) |
| GET | `/api/v1/metrics/class-overview` | professor (turmas próprias); admin |

Parâmetros de `/metrics/dashboard`: `start_date`, `end_date`, `subject_ids`
(vírgulas), `demo` (`true`/`false`), `compare` (bool), `student_id`.

### Regras de contabilização do tempo (autoridade no servidor)

- O **backend** calcula toda duração a partir de timestamps do servidor; o relógio
  do navegador nunca é usado.
- `start`/`pause`/`resume`/`end` são **idempotentes** via `client_event_id`.
- Índice **único parcial** impede mais de uma sessão ativa/pausada por aluno+matéria.
- **Abandono:** sessão ativa sem atividade é encerrada como `abandoned`, contando
  tempo ativo apenas até a última atividade.
- **Teto:** sessões que excedem `SESSION_MAX_DURATION_HOURS` são limitadas.

### Regras de métricas e agregação

- Métricas calculadas **somente no backend**; o frontend apenas exibe.
- Agrupamento por dia no fuso `APP_TIMEZONE` (padrão `America/Sao_Paulo`), evitando
  erros na virada da meia-noite UTC.
- Tempo de estudo conta apenas sessões `completed`/`abandoned` (pausas já descontadas);
  `active`/`paused`/`cancelled` são ignoradas.
- Taxa de acerto usa apenas questões objetivas efetivamente corrigidas; questões
  discursivas não avaliadas **não** contam como erros.
- **Isolamento demo×real:** filtro `demo` + campo `data_source` (`demo`/`real`/`mixed`).
- **Comparação:** períodos de duração equivalente (delta = atual − anterior).
- **Tendência longitudinal** (critério explícito): mínimo de 4 tentativas; melhora se
  inclinação ≥ +0,02, queda se ≤ −0,02, caso contrário estabilidade; abaixo disso,
  "dados insuficientes".

## 10. Segurança e privacidade (LGPD)

- Senhas armazenadas apenas com hash `bcrypt`; nunca em texto puro.
- Autorização por papéis + vínculos com turmas; dados de alunos só para usuários autorizados.
- Validação de entrada no backend (Pydantic); ORM previne SQL injection; tokens no header evitam CSRF.
- Segredos exclusivamente via ambiente (nunca no código, Git, logs ou frontend).
- Registro de auditoria (`audit_logs`) para ações sensíveis, sem segredos/PII.
- Política de retenção aplicável a áudio/transcrições (fase 5).
- Dados coletados, finalidade, base legal e controles de acesso serão documentados
  na fase de implantação, conforme validação do responsável legal.
- **Nenhuma** análise comportamental gera classificação psicológica ou rótulo pessoal.

## 11. Fases e estado

| Fase | Escopo | Estado |
|---|---|---|
| 1. Fundação | estrutura, banco, migrações, auth/RBAC, usuários/matérias/turmas | ✅ concluída e testada |
| 2. Registro de aprendizagem | cronômetro, sessões, quizzes, tentativas, dados sintéticos | ✅ concluída e testada |
| 3. Dashboard | métricas, 5 gráficos, filtros, tendências | ✅ concluída e testada |
| 4. IA educacional | integração Qwen, geração validada, revisão docente | ⏳ próxima |
| 5. Legendagem | ASR, captura autorizada, SRT/VTT | ⏳ planejada |
| 6. Validação final | testes integrados, auditoria, implantação | ⏳ planejada |

## 12. Limitações conhecidas

- **Qwen:** não conectado (sem chave/identificador validados). O sistema permanece
  útil sem ele.
- **ASR:** camada planejada; ainda sem implementação de captura/transcrição.
- **Refresh tokens:** stateless (JWT). Produção deve considerar armazenamento
  server-side para revogação.
- **SQLite** é o padrão local por não haver PostgreSQL neste ambiente; PostgreSQL
  dedicado é suportado e recomendado para produção. **Pendente:** validar as
  migrações contra um servidor PostgreSQL real (hoje validado apenas em renderização
  de SQL offline).
- **Frontend:** telas e fluxos validados por build (`tsc` + Vite) e testes
  (Vitest) + smoke test dos contratos da API; **sem validação em navegador real**
  neste ambiente (não há browser disponível). Bundle sem segredos reais (verificado).
- **Dependências (npm):** `npm audit` reporta 8 vulnerabilidades transitivas
  (2 moderadas, 4 altas, 2 críticas) em dependências do React/Vite/Recharts — não
  ocultadas; revisar antes de produção.
- **Bundle grande:** o JS de produção (~582 kB) excede 500 kB; considerar
  code-splitting em produção.
- **Tempo de estudo por dia:** sessões são atribuídas ao dia de início (no fuso
  configurado); sessões que cruzam a meia-noite não são divididas entre dias.

## 13. Solução de problemas

- **`ModuleNotFoundError: app`** → rode a partir de `backend/` e ative o venv.
- **`alembic` falha no PowerShell** → use `python -m alembic ...`.
- **422 ao registrar e-mail** → o `email-validator` rejeita domínios reservados
  (ex.: `.local`); use um domínio válido.
- **Login 401** → confirme conta ativa e senha correta (crie o admin via seed).

