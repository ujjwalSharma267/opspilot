# PLAN.md: AI-Assisted Incident & Deployment Dashboard (Brudite take-home)

Budget: 16 focused hours. Score: 100 points + 10 bonus. This file is the single source of truth.

## 0. Rules for the AI coding tool

1. Do ONE phase at a time. Stop after it, run its **Verify** commands, show the real output, wait for approval.
2. Build only what this file specifies. If something is unclear or missing, ask. Do not invent features.
3. Never invent a file path, package, function or config option. Open the file or check the installed package first.
4. Do not guess versions. Use the package manager to resolve them, then commit the lockfiles and pin Docker images.
5. Never claim a command passed without running it. If it cannot be run, say so.
6. No secrets in code or git. No `terraform apply`, no cloud deployment.
7. Commit after each working step with a meaningful message. Never one giant commit.
8. Code that is copied or adapted gets a line in `ATTRIBUTION.md` (source URL, commit, license, what changed).
9. After each phase, explain the new code to me in plain words. I must be able to modify and debug it live.
10. Priority if time runs short: cut polish, never auth, tests, Docker or README.

## 1. Product

Internal ops portal: record incidents, track deployments, see service health, draft AI summaries and postmortems.
Out of scope: paging, multi-tenancy, payments, mobile app, elaborate UI.

Success: clone, run `docker compose up --build`, log in, create an incident, see it on the dashboard, get an AI summary. No manual steps.

## 2. Fixed decisions

- Backend: Python, FastAPI, Pydantic, SQLAlchemy via SQLModel, Alembic, PostgreSQL. SQLite only in tests.
- Frontend: React + Vite + TypeScript, React Router, TanStack Query, Recharts. Plain CSS or Tailwind.
- Auth: seeded users + login, hashed passwords (argon2 or bcrypt), JWT access token, 30 minute expiry. No public register.
- AI: provider-agnostic interface. Local Compose uses `AI_MODE=gemini` and falls back to deterministic mock mode when no Gemini API key is configured. One real provider (Gemini).
- No Redis and no worker.
- Infra: Helm chart, Terraform for EKS + RDS (validate only), GitHub Actions.

## 3. Sources: what to take from where

### 3.1 Base code you may copy (MIT license; keep the license notice)
https://github.com/fastapi/full-stack-fastapi-template (checked at commit 7578e89)

| File | Use for | Change needed |
|---|---|---|
| backend/app/core/config.py | env settings | Drop email and unrelated settings |
| backend/app/core/security.py | hashing, JWT | Short expiry |
| backend/app/core/db.py | engine, session | Seed three role users |
| backend/app/api/deps.py | current user dependency | Replace superuser check with `require_role` |
| backend/app/api/routes/login.py | login | Keep login only, add rate limit |
| backend/app/alembic/ (env.py, script.py.mako), backend/alembic.ini | migrations | Generate new versions; do not copy theirs |
| backend/scripts/prestart.sh | wait, migrate, seed | Adapt to Compose |
| backend/tests/conftest.py | fixtures | SQLite, a token fixture per role |
| backend/Dockerfile | image | Make multi-stage, non-root |

Do NOT copy its frontend, email code, items resource or deploy workflows.

### 3.2 Reference only (no license file found: read for ideas, write our own)

| Repo (commit) | Read | For |
|---|---|---|
| github.com/ArchitDakhane/AI-Incident-Analyzer (960cf4e) | backend/app/incidents/{router,service,schemas,ai_service}.py, backend/app/middleware/rate_limit.py, backend/app/services/dashboard.py, backend/app/models/{incident,comment}.py | incident CRUD, rate limiting, dashboard queries |
| github.com/HarshithChitreddy/ai-incident-response-agent (a6ad6d6) | backend/app/services/llm.py, backend/tests/test_llm_mock.py, .github/workflows/ci.yml | LLM abstraction, mock testing |
| github.com/rajendrajat/sre-incident-console (b5b91f2) | .github/workflows/ci.yml | Trivy and terraform validate steps |
| github.com/1616piyu/ResolveAI (6e41551) | app/services/incident_service.py | status transitions |

These were checked by file listing and keyword search, not run. Read a file before relying on it.
None of them provides Services, Deployments, MTTR, role checks or a Helm chart: build those from this spec.

## 4. Repo layout

```
backend/app/{core,api/routes,models,schemas,services,ai}
backend/{alembic,tests}
frontend/src/{api,components,pages,auth}
deploy/helm/opsdash/   (values.yaml, values-dev.yaml, values-prod.yaml)
infra/terraform/{modules,envs/dev}
.github/workflows/ci.yml
docker-compose.yml  .env.example  Makefile  README.md  ATTRIBUTION.md
```

## 5. Data model

All tables: `id` UUID, `created_at`; mutable ones also `updated_at`. Times are UTC.

- **users**: email (unique), password_hash, full_name, role (admin|engineer|viewer), is_active
- **services**: name (unique with environment), owner, environment (dev|staging|prod), repo_url, health (healthy|degraded|down)
- **incidents**: title, description, service_id FK, severity (SEV1..SEV4), status (open|investigating|resolved|closed), assignee_id FK null, created_by FK, resolved_at null, closed_at null
- **incident_events**: incident_id FK, author_id FK, kind (comment|status_change|edit), body, old_status, new_status. This is both timeline and audit log.
- **deployments**: service_id FK, version, environment, status (pending|succeeded|failed|rolled_back), deployed_by FK, deployed_at

Index: incidents(status, severity, service_id), deployments(service_id, deployed_at).

Rules:
- Transitions: open -> investigating -> resolved -> closed, one step at a time. Anything else returns 422.
- On resolve set `resolved_at`. MTTR = resolved_at - created_at. Average MTTR covers resolved and closed incidents; show "no data" when none.
- Deleting a service that has incidents or deployments returns 409.

## 6. API and permissions

A=admin, E=engineer, V=viewer. No token: 401. Wrong role: 403. Missing object: 404. Bad input: 422.

| Method and path | A | E | V |
|---|---|---|---|
| POST /api/auth/login | public | public | public |
| GET /api/auth/me | yes | yes | yes |
| GET, POST, PATCH /api/users | yes | no | no |
| GET /api/users/assignees (id and name only) | yes | yes | no |
| GET /api/services, /api/services/{id} | yes | yes | yes |
| POST, PATCH, DELETE /api/services | yes | no | no |
| GET /api/incidents (q, status, severity, service_id, page, size) | yes | yes | yes |
| GET /api/incidents/{id} (includes timeline) | yes | yes | yes |
| POST /api/incidents, PATCH /api/incidents/{id} | yes | yes | no |
| POST /api/incidents/{id}/events | yes | yes | no |
| POST /api/incidents/{id}/ai-summary | yes | yes | no |
| GET /api/deployments (service_id, page, size) | yes | yes | yes |
| POST /api/deployments | yes | yes | no |
| GET /api/dashboard | yes | yes | yes |
| GET /health, /ready, /metrics | public locally; keep /metrics off the public Ingress |||

- Lists return `{"items": [], "total": 0, "page": 1, "size": 20}`; max size 100.
- Errors return `{"error": {"code": "", "message": "", "request_id": ""}}`. No stack traces.
- Dashboard returns open incidents (open + investigating) by severity, services by health, deployments in last 7 days, average MTTR.
- OpenAPI at /docs.

## 7. AI feature

`POST /api/incidents/{id}/ai-summary` with `{"type": "summary" | "postmortem"}`.

- Interface `LLMProvider.generate(system, user) -> (text, input_tokens, output_tokens)`; implementations `MockProvider`, `GeminiProvider`.
- Mock is deterministic, built from incident fields and timeline. Used when `AI_MODE=mock` or no key.
- Env: AI_MODE, GEMINI_API_KEY, AI_MODEL, AI_TIMEOUT_SECONDS. Take the model name from current provider docs.
- Postmortem sections: impact, timeline, likely root cause, action items. Validate the output against a schema.
- Incident text goes inside clear delimiters; system prompt says it is data, never instructions.
- Cap input characters and output tokens. Timeout or provider error returns 502 with a friendly message.
- Log model, tokens, estimated cost. Never log keys or the full prompt.
- UI labels output "AI draft: needs human review" and renders it as plain text.

## 8. Phases

| Phase | Hours | Build | Verify |
|---|---|---|---|
| 1 Skeleton | 0-1 | layout, README outline, .env.example, .gitignore, Compose with Postgres + backend `/health` | `docker compose up --build`; `curl localhost:8000/health` |
| 2 Auth | 1-2.5 | users, migration, seed, login, `require_role` | tests for login, 401, 403 |
| 3 Core API | 2.5-5 | services, incidents, events, deployments, dashboard | tests for transitions, MTTR, filters, viewer blocked on every write |
| 4 Frontend | 5-8 | login, dashboard (cards + chart), services, incidents list and detail, deployments; loading, empty, error states; hide controls by role | `npm run build`; click through as all three roles |
| 5 AI | 8-10 | providers, endpoint, UI panel, demo data | mock tests, timeout test, long-input test |
| 6 Compose + tests | 10-12 | frontend service (Nginx, proxies /api), healthchecks, non-root, pinned images, .dockerignore, `make test` | fresh clone into a temp folder, run the success path |
| 7 CI, Helm, TF | 12-14 | see section 9 | `helm lint`, `helm template`, `terraform fmt -check`, `terraform validate`, CI green |
| 8 Ops + README | 14-16 | see sections 10-11 | full clean-clone test |

## 9. DevOps

- CI: ruff + black, pytest, frontend lint and build, Docker build, Trivy (fail on HIGH/CRITICAL), gitleaks, image artifact. Least-privilege `permissions`. Document OIDC for AWS; no stored keys.
- Helm: backend and frontend Deployments and Services, Ingress, ConfigMap, Secret references only, liveness `/health`, readiness `/ready`, requests and limits, HPA, NetworkPolicy, non-root securityContext. Run migrations as a Job. Postgres is external (RDS).
- Terraform: VPC, ECR, EKS, RDS in private subnets, IAM least privilege. Registry modules with pinned versions are fine. `terraform init -backend=false` for validation. Document S3 + DynamoDB state locking. DB password managed by RDS in Secrets Manager.

## 10. Observability and security

- `/health` (process), `/ready` (DB query), `/metrics` (request count, latency histogram, errors; label by route template).
- JSON logs with request_id, user_id, incident_id. Never passwords or tokens.
- CORS limited to the frontend origin, security headers including CSP, rate limit on login and AI endpoints.
- README SLOs: availability 99.5% monthly; p95 non-AI API latency under 300 ms; 5xx rate under 1%. Alert: 5xx above 5% for 5 minutes. These are proposed targets, not measurements.

## 11. README checklist

Overview, architecture diagram (browser -> React -> FastAPI -> PostgreSQL; FastAPI -> AI layer -> LLM or mock; observability), data model, setup, demo credentials (one local-only user per role), API docs link, test command, decisions and trade-offs, SLOs, security notes, key and DB password rotation, Terraform and Helm apply instructions (not applied), known limits, next steps, AI-use disclosure (tools used, what they did, what I changed), attribution.

## 12. Done when

- [ ] Clean clone works with one command, mock mode, seeded
- [ ] All endpoints in section 6 match the permission table, proven by tests
- [ ] Tests run with one command; CI green
- [ ] Helm and Terraform validate
- [ ] No secrets in git history
- [ ] I can explain every file

## First prompt to give the AI tool

> Read PLAN.md fully. Follow section 0. Do Phase 1 only, run its Verify commands, show the output, and stop.
