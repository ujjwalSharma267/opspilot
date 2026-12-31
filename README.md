# OpsPilot — AI-Assisted Incident & Deployment Dashboard

A local-first internal operations portal built for the Brudite Software Associate take-home assignment. **OpsPilot** gives engineering teams one place to register services, record and triage incidents, track deployments, measure **MTTR** (*Mean Time To Resolution*), enforce role-based access control (**Admin / Engineer / Viewer**), and generate human-reviewed incident summaries and postmortems using either deterministic **mock mode** (default, no API key required) or **Google Gemini**.

> **Scope & honesty:** This is an assignment implementation, not a hardened production service. Local demo credentials and Compose fallback secrets are intentionally for local use only. Replace all secrets, add TLS/managed identity, configure production database backups, and complete the hardening items in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) before any real deployment.

---

## Table of Contents

1. [Key Features](#key-features)
2. [Architecture](#architecture)
3. [Quick Start (Docker Compose)](#quick-start-docker-compose)
4. [How to Use OpsPilot](#how-to-use-opspilot)
5. [Directory Structure](#directory-structure)
6. [Tech Stack & Why Each Tool Is Used](#tech-stack--why-each-tool-is-used)
7. [Application Workflows](#application-workflows)
8. [Data Model & Migrations](#data-model--migrations)
9. [API Overview](#api-overview)
10. [AI Behaviour & Safety](#ai-behaviour--safety)
11. [Development, Build & Tests](#development-build--tests)
12. [Containers, Kubernetes (Helm) & Terraform](#containers-kubernetes-helm--terraform)
13. [CI/CD Pipeline](#cicd-pipeline)
14. [Observability, SLOs & Alert Proposal](#observability-slos--alert-proposal)
15. [Security Notes, Key Rotation & Known Limits](#security-notes-key-rotation--known-limits)
16. [Demo Walkthrough](#demo-walkthrough)
17. [AI-Use Disclosure](#ai-use-disclosure)
18. [License](#license)

---

## Key Features

- **Operations Overview Dashboard** — Live KPI cards (open incidents, healthy services, 7-day deployments, average MTTR), severity bar chart, service health pie chart, and recent incidents table.
- **Incident Management & Timeline** — Create, search, filter (`status`, `severity`, `service_id`), paginate, edit details, assign owners, and advance incidents through a strict lifecycle (`open` → `investigating` → `resolved` → `closed`). Every status change, edit, and comment is appended to an immutable `incident_events` timeline.
- **Automatic MTTR Calculation** — `resolved_at` is stamped when an incident transitions to `resolved`; average MTTR is computed across resolved and closed incidents and displays `No data` when none exist yet.
- **Service Inventory Protection** — Track services by team owner, environment (`dev` / `staging` / `prod`), repository URL, and health (`healthy` / `degraded` / `down`). Service names are unique *per environment*. Services cannot be deleted while incidents or deployments reference them (`409 Conflict`).
- **Deployment History** — Record releases with version/commit SHA, environment, status (`pending` / `succeeded` / `failed` / `rolled_back`), and actor, filterable by service.
- **Server-Side RBAC, Refresh-Token Rotation & Audit Log** — JWT authentication (30-minute expiry), bcrypt password hashing, SHA-256 hashed rotating refresh tokens with **whole-family revocation on reuse detection**, append-only `audit_logs` across logins/logouts/mutations (Admin `/audit` UI), and Admin user management (`/users`) with safety locks preventing self-lockout or removing the last active admin.
- **Dashboard Caching & Async AI Jobs** — 10-second in-process TTL cache on `GET /api/dashboard` (`X-Cache: hit|miss`, invalidated on mutations) and an optional async AI draft job API (`202 Accepted` via FastAPI `BackgroundTasks`).
- **AI Summary & Postmortem Drafts** — Deterministic mock mode out of the box or optional Google Gemini REST integration with structured JSON schema validation, prompt-injection delimiter escaping, timeouts, and explicit `HUMAN REVIEW REQUIRED` labeling.
- **Production-Ready Delivery Artifacts** — Multi-stage non-root Dockerfiles, GitHub Actions CI with Trivy CVE gate, CycloneDX SBOMs & Gitleaks, `.pre-commit-config.yaml`, Helm chart for dev/prod Kubernetes (+ blue-green/canary guide), Prometheus metrics/alert rule, ADRs, AWS cost estimate, and plan/validate-only AWS Terraform modules.

---

## Architecture

```mermaid
flowchart LR
  B["Browser"] --> F["React + Vite UI (Nginx :8080)"]
  F -->|"/api/* reverse proxy"| A["FastAPI API (:8000)"]
  A --> DB[("PostgreSQL 16")]
  A --> AI["AI Service Layer (service.py)"]
  AI -->|"AI_MODE=mock (default)"| M["Deterministic Draft"]
  AI -->|"AI_MODE=gemini + API key"| L["Gemini generateContent API"]
  A --> O["JSON Logs + /metrics + /health + /ready"]
  C["GitHub Actions CI"] --> I["Test + Lint + Build + Trivy/Gitleaks"]
  I --> H["Helm / Kubernetes"]
  T["Terraform (validate/plan only)"] --> AWS["AWS VPC / ECR / EKS / RDS Design"]
```

**Why Nginx sits in front of FastAPI:** Nginx serves the compiled React static files and silently forwards `/api/*` requests to `http://backend:8000` over Docker's private network. The browser talks to a single origin (`http://localhost:8080`), simplifying CORS in container deployments while adding strict CSP and security headers.

**Why React (Vite) instead of HTMX/Jinja:** The portal relies on interactive filtering/pagination, inline role-aware controls across dashboard cards and charts, modal AI draft previews, and client-side cache invalidation after mutations (via TanStack Query). React + TypeScript with Vite gives compile-time type safety matching the FastAPI contract, clean Nginx static serving, and clear separation between API and UI.

---

## Quick Start (Docker Compose)

**Requirements:** Docker Engine and Docker Compose v2.

### 1. Create your local `.env` file

**macOS / Linux:**
```bash
cp .env.example .env
```

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

*(Optional)* Edit `.env` to change `POSTGRES_PASSWORD`, `JWT_SECRET`, `BACKEND_HOST_PORT`, `FRONTEND_HOST_PORT`, or add a `GEMINI_API_KEY`.

### 2. Build and start the stack

```bash
docker compose up --build
```

Services start in strict health-gated order:
1. `db` (PostgreSQL 16) starts and passes `pg_isready`.
2. `backend` runs `alembic upgrade head`, seeds demo data (because `SEED_DEMO_DATA="true"` in Compose), starts Uvicorn, and passes `/ready`.
3. `frontend` builds the React app, starts Nginx, and passes its healthcheck.

All Compose ports bind to loopback (`127.0.0.1`) so demo credentials and fallback secrets stay local to your machine.

### 3. Open the application

| Resource | URL |
|---|---|
| Web UI | http://localhost:8080 |
| Interactive API Docs (Swagger) | http://localhost:8000/docs |
| Liveness Probe | http://localhost:8000/health |
| Readiness Probe (includes DB check) | http://localhost:8000/ready |
| Prometheus Metrics | http://localhost:8000/metrics |

### 4. Sign in with a local demo account

| Role | Email | Password | Permissions |
|---|---|---|---|
| **Admin** | `admin@opspilot.dev` | `AdminDemo!2026` | Full access: manage services & users, plus all Engineer actions |
| **Engineer** | `engineer@opspilot.dev` | `EngineerDemo!2026` | Create/edit/resolve incidents, post comments, run AI drafts, record deployments |
| **Viewer** | `viewer@opspilot.dev` | `ViewerDemo!2026` | Read-only access to dashboard, incidents, services, and deployments |

These credentials are for this local demo only—never reuse them outside the assignment.

### 5. Stop or reset data

```bash
docker compose down      # Stops containers, preserves PostgreSQL volume (postgres_data)
docker compose down -v   # Stops containers AND deletes local database contents for a fresh reset
```

---

## How to Use OpsPilot

1. **Overview (`/dashboard`)** — Check open incident counts by severity, healthy/degraded/down services, recent 7-day deployments, average MTTR, and the 5 most recent incidents. Click **Refresh** to refetch live aggregates.
2. **Services (`/services`)** — *(Admin)* Register services with name, owner, environment (`dev` / `staging` / `prod`), optional repo URL, and health status. Change health inline using the dropdown to immediately update dashboard charts. Services with existing incidents or deployments cannot be deleted.
3. **Incidents (`/incidents`)** — Search by text, filter by status, severity, or service, and paginate through results. *(Engineer/Admin)* Use **Record an incident** at the bottom to create a new incident and optionally assign an active user.
4. **Incident Detail (`/incidents/:id`)** — View metadata, MTTR, and the append-only timeline. *(Engineer/Admin)*:
   - Click **Edit details** to update title, severity, assignee, or description (logs an `edit` event).
   - Click **Move to investigating / resolved / closed** to advance status sequentially (logs a `status_change` event; resolving computes MTTR).
   - Submit **Add update** to append a timeline comment.
   - Click **Draft summary** or **Draft postmortem** to open the AI modal explicitly labeled `HUMAN REVIEW REQUIRED`.
5. **Deployments (`/deployments`)** — *(Engineer/Admin)* Record a deployment (service, version/SHA, environment, status). Filter deployment history by service to correlate releases with incidents.
6. **Users (`/users`)** — *(Admin only)* Create accounts (12+ character password), switch roles, or activate/deactivate users. Deactivated users cannot log in or use existing tokens.
7. **Audit Log (`/audit`)** — *(Admin only)* Inspect the paginated append-only trail of logins, logouts, token-reuse detections, and user/service/incident/AI/deployment mutations correlated by `request_id`.

### Role-Based Access Matrix

| Action | Viewer | Engineer | Admin |
|---|:---:|:---:|:---:|
| Read dashboard, services, incidents, deployments | ✅ | ✅ | ✅ |
| Create/edit incidents, advance status, add comments | ❌ (403) | ✅ | ✅ |
| Record deployments | ❌ (403) | ✅ | ✅ |
| Generate AI summary / postmortem drafts (sync & async) | ❌ (403) | ✅ | ✅ |
| Create / update / delete services | ❌ (403) | ❌ (403) | ✅ |
| List / create / edit / deactivate users & roles | ❌ (403) | ❌ (403) | ✅ |
| View security & mutation audit logs | ❌ (403) | ❌ (403) | ✅ |

Role checks are enforced server-side via FastAPI dependencies—never only by hiding frontend buttons.

---

## Directory Structure

```text
opspilot/
├── README.md                        # Project guide (this file)
├── docker-compose.yml               # Local stack: db, backend, frontend, backend-test (profile)
├── Makefile                         # Convenience commands (up, build, test, down)
├── .env.example                     # Sample environment variables (copy to .env)
├── .pre-commit-config.yaml          # Pre-commit hooks (ruff, black, gitleaks, hygiene checks)
├── LICENSE                          # MIT License
│
├── backend/                         # Python 3.12 + FastAPI API
│   ├── Dockerfile                   # 3-stage build: builder -> test -> runtime (non-root UID 10001)
│   ├── requirements.txt             # Runtime Python dependencies
│   ├── requirements-dev.txt         # Dev/test dependencies (pytest, ruff, black)
│   ├── alembic.ini                  # Alembic configuration
│   ├── alembic/
│   │   ├── env.py                   # Migration runner wired to DATABASE_URL & SQLModel metadata
│   │   └── versions/                # 0001_initial -> 0002 -> 0003 -> 0004_uuid -> 0005_audit_and_refresh_tokens
│   ├── app/
│   │   ├── main.py                  # REST routes, middleware, rate limiter, cache, AI jobs, audit, metrics
│   │   ├── models.py                # SQLModel tables: User, Service, Incident, IncidentEvent, Deployment, AuditLog, RefreshToken
│   │   ├── database.py              # SQLAlchemy engine (pool_pre_ping) & get_db() session generator
│   │   ├── security.py              # bcrypt hashing, 30-min HS256 JWT, SHA-256 refresh tokens, RBAC guards
│   │   ├── bootstrap_admin.py       # Interactive CLI to create the first admin when seeding is disabled
│   │   ├── seed_demo.py             # Idempotent CLI to seed demo users, services, incidents & deployments
│   │   └── ai/
│   │       └── service.py           # LLMProvider protocol, MockProvider, GeminiProvider, safety checks
│   └── tests/                       # Isolated pytest suite (33 tests; SQLite + reset rate buckets/cache/jobs)
│       ├── conftest.py              # Per-test DB, rate-limiter, cache & AI job fixture
│       ├── test_smoke.py            # /health, login, /metrics, X-Request-ID, seed guard
│       ├── test_auth.py             # Auth flows & 13-endpoint Viewer 403 RBAC matrix
│       ├── test_api.py              # Incident lifecycle, MTTR, services, deployments, users, PATCH
│       ├── test_core_api.py         # Filters, pagination, timelines, env-scoped uniqueness
│       ├── test_ai.py               # Mock/Gemini adapters, truncation, prompt escaping, 429 & timeout 502
│       ├── test_uuid_migration.py   # Verifies Alembic 0003 -> 0004 preserves data
│       └── test_bonus_features.py   # Refresh rotation/reuse, audit RBAC, cache, async AI jobs, migration 0005
│
├── frontend/                        # React 18 + TypeScript + Vite SPA
│   ├── Dockerfile                   # 2-stage build: Node build -> Nginx Alpine (non-root USER nginx)
│   ├── nginx.conf                   # SPA fallback, /api/ proxy, CSP & security headers, /tmp paths
│   ├── package.json                 # Dependencies & scripts (dev, lint, typecheck, build)
│   ├── vite.config.ts               # Build config & manual vendor chunk splitting
│   ├── tsconfig.json                # TypeScript compiler settings
│   ├── eslint.config.js             # ESLint rules
│   ├── index.html                   # SPA entry HTML
│   └── src/
│       ├── main.tsx                 # Routing, auth context, api() client, all pages, charts & AI modal
│       └── style.css                # Portal styling
│
├── .github/workflows/ci.yml         # CI: backend, frontend, Helm/TF validate, Gitleaks, Docker + Trivy + SBOM
├── helm/opspilot/                   # Kubernetes Helm chart
│   ├── Chart.yaml                   # Chart metadata
│   ├── DEPLOYMENT_STRATEGIES.md     # Blue-green & canary rollout guide (Argo Rollouts + Helm rollback)
│   ├── values.yaml                  # Shared defaults
│   ├── values-dev.yaml              # Dev overrides (1 replica, no HPA)
│   ├── values-prod.yaml             # Prod overrides (3 replicas, HPA 3-12, TLS secret)
│   └── templates/                   # Namespace/NetworkPolicy, ConfigMap, Migration Job, Deployments, Ingress/HPA
├── infrastructure/terraform/        # AWS blueprint (validate/plan ONLY — not applied)
│   ├── main.tf / variables.tf / outputs.tf / versions.tf
│   └── modules/
│       ├── network/                 # VPC (10.40.0.0/16), 2 public + 2 private subnets, IGW, NAT Gateway
│       ├── registry/                # Encrypted ECR repos with scan_on_push
│       ├── compute/                 # Private EKS cluster, managed node group, Pod Identity for VPC CNI
│       └── database/                # Encrypted private RDS PostgreSQL 16 + Secrets Manager password
├── monitoring/alerts.yml            # Proposed Prometheus 5xx alert rule
└── docs/                            # Supporting documentation
    ├── adr/                         # 4 Architecture Decision Records (0001–0004)
    ├── ARCHITECTURE.md              # Request path, decisions & SLO proposals
    ├── AWS_COST_ESTIMATE.md         # Rough monthly ap-south-1 cost estimate & optimization tips
    ├── THREAT_MODEL.md              # Assets, trust boundaries, threats & mitigations
    ├── DEMO_SCRIPT.md               # 10-minute reviewer walkthrough script
    └── secret.example.yaml          # Kubernetes Secret template (fill out of band)
```

---

## Tech Stack & Why Each Tool Is Used

### Backend
| Tool | Purpose & Benefit |
|---|---|
| **Python 3.12** | Readable, async-friendly runtime with a mature API and AI ecosystem. |
| **FastAPI + Uvicorn** | High-speed async REST API with automatic Pydantic validation, dependency-injected auth/DB sessions, and auto-generated Swagger docs at `/docs`. |
| **SQLModel + SQLAlchemy 2.0** | Typed ORM models that map Python classes to SQL tables and prevent SQL injection. |
| **PostgreSQL 16 (`psycopg`)** | Reliable runtime database with UUID primary keys, timezone-aware UTC timestamps, unique constraints, and composite indexes. |
| **Alembic** | Versioned database schema migrations (`0001`–`0005`) for repeatable, auditable upgrades and rollbacks. |
| **python-jose + passlib (`bcrypt`)** | Short-lived HS256 JWT tokens and salted bcrypt password hashes (72-byte limit enforced). |
| **httpx** | Async HTTP client for Gemini REST calls with strict timeout handling. |
| **prometheus-client** | Exposes request counters and latency histograms at `/metrics` with route templates (avoiding high-cardinality UUID labels). |
| **pytest / ruff / black** | Automated unit/integration tests, static lint checks, and consistent code formatting. |

### Frontend
| Tool | Purpose & Benefit |
|---|---|
| **React 18 + TypeScript** | Reusable UI components with compile-time type safety matching the backend API contract. |
| **Vite** | Fast local dev server and optimized production bundles split into cacheable vendor chunks (`charts`, `query`, `router`, `react`). |
| **TanStack Query v5** | Manages loading/error states, caching (15s `staleTime`), and automatic refresh after mutations via `invalidateQueries()`. |
| **React Router v7** | Client-side navigation across protected pages with automatic `/login` redirects. |
| **Recharts + Lucide React** | Interactive severity/health charts and lightweight SVG icons. |
| **Nginx (Alpine)** | Serves compiled static assets as non-root, proxies `/api/`, and sets strict CSP/browser security headers. |

### DevOps, Cloud & Security
| Tool | Purpose & Benefit |
|---|---|
| **Docker & Docker Compose** | Reproducible, digest-pinned multi-stage containers running as non-root users; single-command local stack. |
| **GitHub Actions** | Automates linting, tests, builds, Helm/Terraform validation, secret scanning, and container image builds on every push/PR. |
| **Trivy & Gitleaks** | Fails CI on fixable `HIGH`/`CRITICAL` container vulnerabilities or accidentally committed secrets. |
| **Helm / Kubernetes** | Environment-aware manifests (`dev` vs `prod`), pre-upgrade migration Job, NetworkPolicies, read-only root filesystems, probes, and HPA. |
| **Terraform** | Modular AWS infrastructure definition (VPC, ECR, private EKS with Pod Identity, encrypted private RDS) kept strictly validate/plan-only. |

---

## Application Workflows

### 1. Authentication & Request Lifecycle
```mermaid
sequenceDiagram
  participant U as Browser (React)
  participant N as Nginx (:8080)
  participant A as FastAPI (:8000)
  participant D as PostgreSQL

  U->>N: POST /api/auth/login (email, password)
  N->>A: Proxy request (+ X-Real-IP / X-Forwarded-For)
  A->>A: Assign X-Request-ID & check rate limit (10/min/IP)
  A->>D: Fetch user by email
  D-->>A: User row (bcrypt hash, is_active)
  A->>A: Verify bcrypt password
  A-->>U: 200 { access_token (30m JWT), user }
  U->>N: GET /api/dashboard (Authorization: Bearer JWT)
  N->>A: Proxy request
  A->>A: Verify JWT, active user & role guard; log JSON + metrics
  A->>D: Aggregate KPIs + 5 recent incidents
  D-->>A: Results
  A-->>U: 200 JSON -> Recharts renders dashboard
```

On any `401` response for an authenticated session, the frontend dispatches `opspilot:unauthorized`, clears `localStorage` and the React Query cache, and redirects back to `/login`.

### 2. Incident State Machine
```mermaid
flowchart LR
  Open["open"] --> Inv["investigating"]
  Inv --> Res["resolved (sets resolved_at -> MTTR)"]
  Res --> Clo["closed (sets closed_at)"]
```
Transitions are strictly sequential—skipping a state (e.g., `open` → `closed`) returns HTTP `422`. Every transition appends a `status_change` row to `incident_events`.

### 3. AI Draft Workflow
```mermaid
sequenceDiagram
  participant U as Browser (Engineer/Admin)
  participant A as FastAPI
  participant AI as app/ai/service.py
  participant P as Mock or Gemini API

  U->>A: POST /api/incidents/{id}/ai-summary { type }
  A->>A: Verify JWT, role & rate limit (20/min/IP)
  A->>AI: generate_incident_draft(incident + timeline, type)
  AI->>AI: Cap <=12,000 chars, escape < to \u003c, wrap <incident_data>
  AI->>P: Async call (12s timeout, JSON responseSchema if Gemini)
  P-->>AI: JSON + token counts
  AI->>AI: Pydantic validate (Summary / Postmortem); log tokens & cost (no prompt)
  AI-->>U: 200 draft -> Modal labeled "HUMAN REVIEW REQUIRED"
```

---

## Data Model & Migrations

All primary identifiers are **UUIDs** and all database timestamps are **UTC**:

- `users`: identity, `full_name`, bcrypt `password_hash`, `role`, `is_active`, timestamps.
- `services`: `name`, `owner`, `environment`, `repo_url`, `health_status`, timestamps. Unique constraint on `(name, environment)`.
- `incidents`: `title`, `description`, `severity`, `status`, `service_id` FK, `assignee_id` FK, `assignee_label`, `created_by` FK, `resolved_at` (used for MTTR), `closed_at`, timestamps. Composite index on `(status, severity, service_id)`.
- `incident_events`: append-only timeline entries (`comment`, `status_change`, `edit`) linked to `incident_id` (`ON DELETE CASCADE`) and `author_id`.
- `deployments`: `service_id` FK, `version`, `environment`, `status`, `deployed_by_id` FK, `deployed_by_label`, `deployed_at`, timestamps. Composite index on `(service_id, deployed_at)`.
- `audit_logs`: append-only security & mutation records (`actor_id`, `actor_email`, `action`, `resource_type`, `resource_id`, `details_json`, `request_id`, `created_at`). Indexed on `action`, `(resource_type, resource_id)`, and `created_at`.
- `refresh_tokens`: SHA-256 token hashes only (`token_hash` unique), `user_id` FK (`ON DELETE CASCADE`), `family_id` (for reuse-detection revocation), `expires_at`, `revoked_at`, `replaced_by_id`.

**Alembic migration evolution (`backend/alembic/versions/`):**
1. `0001_initial` — Initial integer-key schema (`users`, `services`, `incidents`, `incident_updates`, `deployments`).
2. `0002_user_is_active` — Added `is_active` flag to `users`.
3. `0003_core_api` — Added `incident_events`, `updated_at`, `closed_at`, composite indexes, normalized `production` → `prod`, and copied `incident_updates` into `incident_events`.
4. `0004_uuid_data_model` — Migrated all primary/foreign keys to UUIDs, linked assignee/deployer user FKs, normalized deployment statuses (`success` → `succeeded`, `in_progress` → `pending`), and dropped legacy `incident_updates`. **Intentionally irreversible** without restoring a pre-migration backup.
5. `0005_audit_and_refresh_tokens` — Added append-only `audit_logs` and `refresh_tokens` tables with clean `downgrade()` support.

---

## API Overview

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Liveness probe |
| `GET` | `/ready` | Public | Readiness probe (`SELECT 1` DB check; `503` if unavailable) |
| `GET` | `/metrics` | Public | Prometheus request & latency metrics |
| `POST` | `/api/auth/login` | Public | Obtain short-lived JWT (rate-limited: 10/min/IP) |
| `GET` | `/api/auth/me` | Authenticated | Current user profile |
| `GET` / `POST` | `/api/services` | Auth / Admin | Paginated list / create service |
| `GET` / `PUT` / `PATCH` / `DELETE` | `/api/services/{id}` | Auth / Admin | Inspect, replace, partially update, or delete service |
| `GET` / `POST` | `/api/incidents` | Auth / Engineer+ | Search/filter/paginate (`q`/`search`, `status`, `severity`, `service_id`, `page`, `size`/`page_size`) / create incident |
| `GET` | `/api/incidents/{id}` | Authenticated | Incident detail + timeline |
| `PATCH` | `/api/incidents/{id}` | Engineer+ | Partially edit title, description, severity, assignee, or status |
| `PATCH` | `/api/incidents/{id}/status` | Engineer+ | Advance incident status sequentially |
| `POST` | `/api/incidents/{id}/comments` | Engineer+ | Append timeline comment (also aliased at `/events`) |
| `POST` | `/api/incidents/{id}/ai-summary` | Engineer+ | Generate `summary` or `postmortem` draft (rate-limited: 20/min/IP) |
| `POST` | `/api/incidents/{id}/ai-summary/jobs` | Engineer+ | Enqueue async AI draft job (`202 Accepted`, FastAPI `BackgroundTasks`) |
| `GET` | `/api/ai-jobs/{job_id}` | Engineer+ | Poll background AI draft job status/result |
| `POST` | `/api/auth/refresh` | Public | Rotate refresh token and issue a new access token (reuse revokes family) |
| `POST` | `/api/auth/logout` | Public | Revoke refresh-token family and record audit event |
| `GET` / `POST` | `/api/deployments` | Auth / Engineer+ | Paginated list (filter by `service_id`) / record deployment |
| `GET` | `/api/users/assignees` | Engineer+ | List active users for incident assignment |
| `GET` / `POST` | `/api/users` | Admin | Paginated list / create user |
| `PATCH` | `/api/users/{id}` | Admin | Update user name, role, or `is_active` state (also `/role` alias) |
| `GET` | `/api/audit-logs` | Admin | Paginated append-only security & mutation audit log |
| `GET` | `/api/dashboard` | Authenticated | KPI aggregates & 5 most recent incidents (10s TTL cache with `X-Cache`) |

All error responses share a consistent JSON envelope containing `error.code`, `error.message`, and `error.request_id` (plus `details` on `422` validation errors).

---

## AI Behaviour & Safety

- **Default modes:** `docker-compose.yml` defaults to `AI_MODE=mock`, so a clean clone runs deterministically without an API key. `.env.example` sets `AI_MODE=gemini` with an empty `GEMINI_API_KEY`, which also safely falls back to mock mode until a real key is supplied.
- **Gemini configuration:** Uses `AI_MODE=gemini`, `GEMINI_API_KEY`, `AI_MODEL` (default `gemini-3.5-flash-lite`), `AI_TIMEOUT_SECONDS` (`12`), `AI_INPUT_USD_PER_1M`, and `AI_OUTPUT_USD_PER_1M` via the REST `generateContent` API with structured `responseSchema`.
- **Mock output:** Deterministically constructs summary or postmortem drafts from incident fields and timeline events; explicitly notes root cause is undetermined until verified against telemetry.
- **Prompt-injection & boundary controls:** Incident text is treated as untrusted data inside `<incident_data>` delimiters (`<` escaped to `\u003c`), input payloads are bounded to `12,000` characters, output length is capped, and responses are strictly Pydantic-validated (`Summary` / `Postmortem`).
- **Error handling & cost visibility:** Calls enforce a 12-second timeout. Provider failures (HTTP `401`/`403`, `404`, `429`, timeout, invalid JSON) return HTTP `502` with safe, actionable messages—never leaking keys or stack traces. Logs record `mode`, `model`, token counts, and estimated cost without logging prompts.
- **Human-in-the-loop UI:** Drafts render as plain text labeled `HUMAN REVIEW REQUIRED`. Never paste secrets or sensitive personal data into incident descriptions. Logged estimated cost is not a billing-grade measurement; reconcile against provider billing data.

Example optional `.env` settings for Gemini mode (create `GEMINI_API_KEY` in Google AI Studio / Google Cloud):

```dotenv
AI_MODE=gemini
GEMINI_API_KEY=replace_me
AI_MODEL=gemini-3.5-flash-lite
AI_TIMEOUT_SECONDS=12
AI_INPUT_USD_PER_1M=0.1
AI_OUTPUT_USD_PER_1M=0.5
```

---

## Development, Build & Tests

### Using Docker Compose / Make (recommended)

```bash
# macOS / Linux (with GNU Make)
make test
```

`make test` runs the backend `pytest` suite against the `backend-test` container target and builds the frontend image using `npm ci`.

**Windows (without GNU Make):**
```powershell
docker compose run --rm backend-test
docker compose build frontend
```

Other handy Make targets: `make build`, `make up`, `make down`.

### Running checks locally without Docker

**Backend (Python 3.12 recommended):**
```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate
pip install -r requirements-dev.txt
ruff check --select F app tests
black --check app tests
pytest -q
```

**Frontend (Node 22):**
```bash
cd frontend
npm ci
npm run build   # Runs eslint (--max-warnings 0), tsc --noEmit, and vite build
```

**What the automated suite covers (33 tests):** `/health`, `/ready`, `/metrics`, `X-Request-ID`, disabled demo seeding, seeded logins, a 13-endpoint Viewer RBAC `403` matrix, refresh-token rotation + reuse-detection family revocation + logout, Admin-only audit logs, dashboard cache hit/invalidation (`X-Cache`), async AI background jobs (`202` → poll), incident creation/editing/lifecycle/comments, invalid transitions (`422`), MTTR calculation (and empty `None` state), service delete protection (`409`), environment-scoped service uniqueness, user creation/pagination/patching, AI mock determinism, input truncation, `<incident_data>` delimiter escaping, mocked Gemini HTTP calls (`200`, `429`, timeout → `502`), and Alembic migrations `0003` → `0004` (UUID) and `0005` (audit + refresh tokens upgrade/downgrade).

---

## Containers, Kubernetes (Helm) & Terraform

### Containers
- Multi-stage backend (`builder` → `test` → `runtime`) and frontend (`build` → `nginx`) Dockerfiles.
- Digest-pinned base images; containers run as non-root users (`10001` backend, `nginx` frontend).
- Backend container starts with `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000` in Compose.

### Kubernetes / Helm (`helm/opspilot`)
- Includes Deployments, ClusterIP Services, Ingress, ConfigMap, pre-install/pre-upgrade Alembic migration Job, HPA (`values-prod.yaml`: 3–12 replicas at 70% CPU), and NetworkPolicies.
- Hardened pod security contexts: `runAsNonRoot`, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `capabilities: drop: [ALL]`, `seccompProfile: RuntimeDefault`.
- Expects an external PostgreSQL database, a pre-created `opspilot-secrets` Secret (`DATABASE_URL`, `JWT_SECRET`, and optional `GEMINI_API_KEY` — see [docs/secret.example.yaml](docs/secret.example.yaml)), and in prod an existing `opspilot-tls` TLS Secret, Ingress NGINX controller, and metrics server. Secret values are never stored in Helm values.
- Demo seeding is disabled (`SEED_DEMO_DATA: "false"`). After first install, bootstrap the first admin interactively:
  ```bash
  kubectl exec -it deploy/opspilot-backend -n opspilot -- python -m app.bootstrap_admin admin@example.com "Ops Admin"
  ```
  It prompts for a 12+ character password and refuses to run if an admin already exists. (Use `opspilot-dev` for dev.)

Validate locally:
```bash
helm lint helm/opspilot
helm template opspilot helm/opspilot -f helm/opspilot/values-dev.yaml
```

Install into a cluster (after publishing versioned images and creating required secrets):
```bash
helm upgrade --install opspilot helm/opspilot --namespace opspilot --create-namespace \
  -f helm/opspilot/values-prod.yaml \
  --set-string image.backend=ghcr.io/ORG/opspilot-backend:VERSION \
  --set-string image.frontend=ghcr.io/ORG/opspilot-frontend:VERSION \
  --set ingress.host=opspilot.example.com
```

The chart is validated but has not been installed on a cluster. Production API docs are not exposed via Ingress; use a private port-forward if needed.

### Terraform (`infrastructure/terraform` — plan/validate only)
Describes a VPC (`10.40.0.0/16`), public/private subnets with NAT egress, private EKS control plane and managed `t3.medium` workers, encrypted ECR repositories (`scan_on_push = true`), and encrypted private RDS PostgreSQL 16 (Secrets Manager master password, 7-day backups, deletion protection, ingress on `5432` only from the EKS cluster security group). The VPC CNI uses an **EKS Pod Identity** role scoped to `aws-node` with network policies enabled.

This configuration is validated but **intentionally not applied to AWS**.
```bash
cd infrastructure/terraform
terraform fmt -check -recursive
terraform init -backend=false
terraform validate
terraform plan   # Requires AWS credentials; inspects account without applying
```

Before a real apply, configure an encrypted versioned S3 backend with public access blocked and DynamoDB state locking, plus an external-secrets integration to sync RDS credentials into Kubernetes. Never commit `.tfstate`, `.tfvars`, or credentials.

---

## CI/CD Pipeline

[.github/workflows/ci.yml](.github/workflows/ci.yml) runs 5 jobs on push (`main` / `master`) and pull requests:
1. **`backend`** — `ruff check --select F`, `black --check`, `pytest -q`.
2. **`frontend`** — `npm ci`, `npm run build` (ESLint + TypeScript check + Vite build).
3. **`infrastructure`** — `helm lint` + `helm template` (dev & prod) and `terraform fmt -check`, `init -backend=false`, `validate`.
4. **`secrets`** — `gitleaks` full-history secret scan.
5. **`images`** *(runs after all 4 pass)* — Builds backend & frontend images, runs **Trivy** scans failing on fixable `HIGH`/`CRITICAL` CVEs, generates **CycloneDX SBOMs** (`backend-sbom.cdx.json`, `frontend-sbom.cdx.json`), and uploads the image tarball (7d) and SBOMs (14d) as CI artifacts (**does not push** to a registry).

For local guardrails, [.pre-commit-config.yaml](.pre-commit-config.yaml) runs whitespace/YAML/JSON/private-key checks, `ruff`, `black`, and `gitleaks` before commit (`pre-commit install`). See also [docs/adr/](docs/adr/), [helm/opspilot/DEPLOYMENT_STRATEGIES.md](helm/opspilot/DEPLOYMENT_STRATEGIES.md) (blue-green & canary rollouts), [docs/AWS_COST_ESTIMATE.md](docs/AWS_COST_ESTIMATE.md), and `python -m app.seed_demo` for idempotent walkthrough seeding.

For automated publishing, add a protected release workflow using GitHub OIDC to assume a narrowly scoped AWS/GHCR role rather than storing long-lived keys in workflow YAML.

---

## Observability, SLOs & Alert Proposal

- Structured single-line JSON logs include `event`, `request_id`, `user_id`, `incident_id`, `method`, `route`, and `status`—never passwords, tokens, or full AI prompts.
- Prometheus exposes `opspilot_http_requests_total` and `opspilot_http_request_duration_seconds` at `/metrics`.
- **Proposed initial SLOs** *(to be measured in production, not claims of achieved performance)*:
  - Availability: `99.5%` successful API requests over rolling 30 days (excluding planned maintenance).
  - Latency: p95 non-AI API latency under `300 ms` over 30 days.
  - Error rate: `< 1%` of non-4xx API responses over 30 days.
- **Alert proposal ([monitoring/alerts.yml](monitoring/alerts.yml)):** `OpsPilotHigh5xxRate` triggers a warning when the 5-minute 5xx error ratio exceeds `5%` for 5 consecutive minutes. Prometheus must scrape `/metrics` and load the rule file for the alert to fire.

---

## Security Notes, Key Rotation & Known Limits

- **Current protections:** bcrypt passwords, 30-minute JWTs, **SHA-256 refresh-token rotation with reuse detection**, **append-only `audit_logs` table** (Admin-only `GET /api/audit-logs`), server-side RBAC, strict CORS origins, Nginx CSP & security headers, in-process login/refresh/AI rate limits, non-root containers, read-only root filesystems in Helm, digest-pinned base images, pre-commit hooks, Gitleaks, Trivy scan gate, **CycloneDX SBOMs**, and environment-based secrets (`.env` git-ignored).

### Lightweight Threat Model (Summary)

Full version: [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

- **Assets:** user credentials, JWT signing key, refresh-token hashes, PostgreSQL data (incidents, services, deployments, audit logs), and optional Gemini API key.
- **Trust boundaries:** Browser ↔ Nginx/API; API ↔ PostgreSQL; API ↔ Gemini API; CI runner ↔ container registry; K8s pods ↔ cluster services.
- **Key risks & mitigations:**
  - *Credential guessing / token replay:* bcrypt hashes, 30-min JWTs, per-IP rate limiting, and rotating refresh tokens whose whole family is revoked on reuse.
  - *Broken access control / tampering:* FastAPI `require_roles(...)` guards on every mutation, last-admin protection, and immutable `audit_logs` recording logins, logouts, reuse events, and resource changes.
  - *Prompt injection / secret leak:* bounded inputs (`12k` chars), `<` delimiter escaping, strict `responseSchema` + Pydantic validation, plain-text UI modal, Gitleaks pre-commit/CI scans, and key passed only via header.
  - *Container / network compromise:* non-root UIDs, `readOnlyRootFilesystem`, dropped capabilities, `seccomp RuntimeDefault`, NetworkPolicies, Trivy `HIGH`/`CRITICAL` gate, CycloneDX SBOMs, private EKS/RDS, and Pod Identity IAM.
- **Key & password rotation:**
  - **Gemini API key:** create a replacement key in Google AI Studio / Google Cloud, update `.env` or secret manager, restart/roll backend, verify an AI draft, then revoke the old key. Never pass it in Terraform vars or Docker build args.
  - **JWT secret:** generate a random 32+ character value, update `.env` or secret manager, and roll all backend replicas together. Existing tokens become invalid immediately and users must sign in again.
  - **Database password:** in Compose, stop the app and update `POSTGRES_PASSWORD` together with the Postgres role password, then restart. On AWS, rotate the RDS-managed secret in Secrets Manager, sync the Kubernetes `DATABASE_URL` secret, roll backend pods, and verify `/ready`.
- **Known limits & next steps:**
  - In-process rate limiter, 10s dashboard TTL cache, and `BackgroundTasks` AI job store are per-process and reset on restart (use Redis/shared queue for multi-replica production).
  - Browser stores access/refresh tokens in `localStorage` for this local demo (move to secure `HttpOnly` `SameSite` cookies or a BFF, TLS, and MFA for production).
  - Global ownership model (no multi-tenant or object-level ownership policy yet).
  - Terraform does not provision an Ingress controller, external-secrets controller, public TLS certificate, or remote state backend.
  - Add coverage reporting, Grafana dashboards, measured SLO reports, and OIDC image publishing.

---

## Demo Walkthrough

See [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) for the full 10-minute walkthrough script, [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for design decisions, and [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) for the threat model.

1. Sign in as Admin; show dashboard KPI cards and charts.
2. Open Incidents; create a SEV2 incident for a seeded service, edit details, and filter/search.
3. Generate AI summary and postmortem drafts; explain `HUMAN REVIEW REQUIRED` and prompt-injection safeguards.
4. Advance status `open` → `investigating` → `resolved`; show computed MTTR and append-only timeline.
5. Show Services (including delete protection `409`), Deployments, and Admin Users; verify Viewer RBAC returns `403`.
6. Show `/docs`, `/health`, `/ready`, `/metrics`, `docker-compose.yml`, CI workflow, Helm chart, and plan-only Terraform.

---

## AI-Use Disclosure

AI coding assistants (ChatGPT / Antigravity) were used to help scaffold and iterate on the FastAPI backend, React frontend, Helm/Terraform configs, tests, and documentation, as well as to audit the repository against the assignment specification. I ran and verified the Docker Compose stack, test suite (33 tests), linters, Helm chart, Terraform validation, and GitHub Actions CI locally and remotely, reviewed all security and architecture decisions (including Gemini integration with mock fallback, backend hardening, refresh-token rotation, audit logging, dashboard caching, async AI jobs, CycloneDX SBOMs, ADRs, AWS cost estimate, Admin Users/Audit UI, and Incident Edit UI), and take ownership of explaining and modifying every file during the walkthrough.

## License

OpsPilot is distributed under the MIT License. See [LICENSE](LICENSE).
