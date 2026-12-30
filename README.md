# OpsPilot — AI-Assisted Incident & Deployment Dashboard

A local-first internal operations portal built for the Brudite Software Associate take-home assignment. OpsPilot lets engineers record and triage incidents, track deployments, inspect service health and draft incident summaries/postmortems with an optional LLM provider. The default AI mode is deterministic mock mode, so reviewers do not need an API key.

> **Scope and honesty:** This is an assignment implementation, not a hardened production service. The local demo credentials and fallback secrets are intentionally for local use only. Replace all secrets, add TLS/managed identity, configure production database backups, and complete the hardening items in `docs/THREAT_MODEL.md` before any real deployment.

## Quick start

Requirements: Docker Engine and Docker Compose v2.

```bash
cp .env.example .env
# Optional: change POSTGRES_PASSWORD and JWT_SECRET in .env
docker compose up --build
```

Open:
- UI: http://localhost:8080
- API docs: http://localhost:8000/docs
- Liveness: http://localhost:8000/health
- Readiness (includes DB check): http://localhost:8000/ready
- Prometheus metrics: http://localhost:8000/metrics

The database is persisted in the `postgres_data` named volume. To reset demo data, run `docker compose down -v` and start again. **This deletes local database contents.**

### Local demo accounts

| Role | Email | Password |
|---|---|---|
| Admin | `admin@opspilot.dev` | `AdminDemo!2026` |
| Engineer | `engineer@opspilot.dev` | `EngineerDemo!2026` |
| Viewer | `viewer@opspilot.dev` | `ViewerDemo!2026` |

These credentials are for this local demo only. Do not reuse them outside the assignment. Admin can manage services; engineers can create/update/resolve incidents and record deployments; viewers have read-only access. Role checks are enforced by API dependencies, not only by frontend visibility.

## Architecture

```mermaid
flowchart LR
  B[Browser] --> F[React + Vite UI]
  F -->|JWT REST| A[FastAPI API]
  A --> DB[(PostgreSQL)]
  A --> AI[AI service layer]
  AI -->|AI_MODE=mock| M[Deterministic draft]
  AI -->|optional API key| L[OpenAI-compatible LLM]
  A --> O[JSON logs + Prometheus metrics]
  C[GitHub Actions] --> I[Build + test + scan images]
  I --> H[Helm / Kubernetes]
  T[Terraform plan only] --> AWS[AWS VPC / ECR / RDS design]
```

### Data model

- `users`: identity, bcrypt password hash and role.
- `services`: name, owner, environment, repository URL and health status.
- `incidents`: service, severity, status, assignee, creator, timestamps; `resolved_at` is set when the incident transitions to resolved and is used for MTTR.
- `incident_updates`: append-only timeline messages associated with an incident and user.
- `deployments`: service, version/commit, environment, status, deployer and timestamp.

## API overview

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| POST | `/api/auth/login` | Public | Obtain short-lived JWT |
| GET | `/api/auth/me` | Authenticated | Current user |
| GET/POST | `/api/services` | Auth / Admin | List / create service |
| PUT/DELETE | `/api/services/{id}` | Admin | Update / delete service |
| GET/POST | `/api/incidents` | Auth / Engineer+ | Search/list / create incident |
| GET | `/api/incidents/{id}` | Authenticated | Incident detail + timeline |
| PATCH | `/api/incidents/{id}` | Engineer+ | Edit incident title, description, severity or assignee |
| PATCH | `/api/incidents/{id}/status` | Engineer+ | Advance incident status |
| POST | `/api/incidents/{id}/comments` | Engineer+ | Append a timeline comment |
| POST | `/api/incidents/{id}/ai-summary` | Engineer+ | Generate summary/postmortem draft |
| GET/POST | `/api/deployments` | Auth / Engineer+ | Paginated list / record deployments |
| GET/POST | `/api/users` | Admin | List / create users |
| PATCH | `/api/users/{id}/role` | Admin | Change a user role |
| GET | `/api/dashboard` | Authenticated | KPI aggregates |

List endpoints support pagination. Incidents support `search`, `status`, `severity`, `service_id`, `page` and `page_size` query parameters. FastAPI provides interactive OpenAPI documentation at `/docs`.

## AI behaviour and safety

- `AI_MODE=mock` is the default and creates deterministic summary or postmortem drafts from incident fields and timeline events.
- Optional Anthropic mode uses `ANTHROPIC_API_KEY`, `AI_MODEL` and `AI_TIMEOUT_SECONDS`. Drafts are bounded, validated and labeled for human review.
- The provider call has a 12-second timeout. Provider failures return HTTP 503 without exposing provider internals.
- Incident text is treated as untrusted data, input fields are bounded, and generated output is capped. UI labels the result as a draft requiring human review.
- Never paste secrets or personal data into incident descriptions. Provider usage/cost reconciliation must use provider billing data; the sample's estimated cost is not a billing-grade measurement.

Example optional `.env` settings:

```dotenv
AI_MODE=anthropic
ANTHROPIC_API_KEY=replace_me
AI_MODEL=claude-sonnet-5-6
AI_TIMEOUT_SECONDS=12
```

## Development and tests

Backend (Python 3.12 recommended):

```bash
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
source .venv/bin/activate
pip install -r requirements.txt
ruff check app tests
pytest -q
```

Frontend:

```bash
cd frontend
npm install
npm run build
```

The direct frontend dependency versions are pinned in `package.json`. Generate and commit `frontend/package-lock.json` with `npm install` on a network-enabled machine before treating dependency resolution as fully reproducible; this build environment could not reach the npm registry.

The automated tests cover health, seeded login, Viewer RBAC denial, incident creation and lifecycle, AI mock output, timeline comments, MTTR, invalid input and Admin user creation. The service and deployment APIs are also available for interactive testing through `/docs`.

## Container and Kubernetes

- Multi-stage backend and frontend Dockerfiles; containers run as non-root users.
- Compose includes PostgreSQL health gating and persistent storage.
- Helm chart under `helm/opspilot` contains frontend/backend Deployments and Services, Ingress, ConfigMap, Secret reference example, probes, resource requests/limits, HPA and a basic NetworkPolicy.
- The chart expects a managed/external PostgreSQL database and a pre-created `opspilot-secrets` Secret. Do not apply `secret.example.yaml` with placeholder values.

Validate locally when tools are installed:

```bash
helm lint helm/opspilot
helm template opspilot helm/opspilot -f helm/opspilot/values-dev.yaml
```

## Terraform (plan/validate only)

`infrastructure/terraform` describes a VPC, public/private subnets, NAT egress, security groups, private encrypted RDS PostgreSQL, ECR repositories and an ECS Fargate cluster with backend/frontend task definitions and services. ECS execution IAM is scoped to the two ECR repositories and CloudWatch log groups; the application task role has no extra permissions by default. It is intentionally not applied to AWS, per the assignment ground rules. The database is private and permits 5432 only from the app security group. Before any real apply, replace task-definition environment secrets with AWS Secrets Manager references, add an internet-facing ALB and TLS certificate, validate private subnet egress costs, and scope deployment permissions to the release workflow. The NAT gateway is included in the plan and would incur cost if applied.

```bash
cd infrastructure/terraform
terraform fmt -check -recursive
terraform init -backend=false
terraform validate
terraform plan -var='db_password=temporary-plan-only-value' -var='jwt_secret=temporary-plan-only-secret'
```

Remote-state design for a real environment: encrypted/versioned S3 backend with public access blocked and DynamoDB state locking; bootstrap and secure the backend separately. Never commit `.tfstate`, `.tfvars` or credentials.

## CI/CD

`.github/workflows/ci.yml` runs backend lint/tests, frontend build, Docker image builds, Trivy HIGH/CRITICAL scan gate and Gitleaks secret scanning. Image builds are push-disabled in this assignment workflow. To publish, add a protected release workflow using GitHub OIDC to assume a narrowly scoped AWS role (or GHCR permissions); do not put long-lived AWS keys in workflow YAML.

## SLOs and alert proposal

Proposed initial objectives (to be measured, not claims of achieved production performance):

- Availability: 99.5% successful API requests over a rolling 30-day window, excluding planned maintenance.
- Latency: 95% of read API requests under 500 ms over 30 days.
- Error rate: fewer than 1% of non-4xx API responses over 30 days.

Alert proposal: `monitoring/alerts.yml` triggers a warning when the 5-minute server-side 5xx ratio exceeds 5% for five minutes. Request counters and latency histograms are exposed at `/metrics`; labels use route templates rather than raw IDs to avoid high cardinality.

## Security notes and trade-offs

- Passwords are bcrypt-hashed; JWTs expire after 30 minutes; RBAC checks are enforced server-side.
- CORS is restricted to configured frontend origins; security headers and basic in-process auth/AI rate limits are added; secrets are environment variables and `.env` is ignored.
- Never log passwords, bearer tokens or full AI prompts. The current rate limiter is in-process and intended for a single local instance; use a shared limiter for multiple replicas. Add persistent audit events for every mutation, refresh-token rotation, CSRF protection if cookie auth is introduced, and per-object authorization before production.
- The demo's service ownership model is global (not multi-tenant), as requested. A Viewer can read all incident detail and cannot mutate resources.
- Service CRUD and user administration are admin-only. Incident state transitions are sequential; engineers can edit incident details and append comments. MTTR is captured on resolution.
- Database migrations are supplied in `backend/alembic`; Compose startup currently creates tables from SQLAlchemy metadata for a frictionless local bootstrap. Run Alembic migrations as the deployment migration step for managed environments.

## AI-use disclosure

ChatGPT was used as an implementation assistant to help structure the repository, draft initial code/configuration, identify requirement coverage and prepare documentation. The candidate must review, run, understand, modify and be able to explain every submitted line. Any changes made after generation should be reflected honestly in this section before submission.

## What I would do next with another week

1. Add comprehensive unit/API/integration tests and test coverage reporting.
2. Add append-only audit logging, auth/AI rate limiting, refresh-token rotation and CSP.
3. Add request metrics middleware, alert rules, Grafana dashboard and structured request/user correlation.
4. Complete Terraform runtime/IAM modules and OIDC-based image publishing/deployment.
5. Add background AI jobs, retries, provider token accounting and persisted AI draft history.
6. Add object-level ownership rules and accessibility review.

## Demo walkthrough

1. Sign in as Admin; show dashboard cards and chart.
2. Open Incidents; create a SEV2 incident for a seeded service.
3. Generate AI summary in mock mode; explain why output is explicitly a draft.
4. Advance status to Investigating, then Resolved; show MTTR.
5. Show services and deployment history; explain the RBAC difference using Viewer credentials.
6. Show `/docs`, `/health`, `/ready`, `/metrics`, Compose, CI workflow, Helm and Terraform plan-only boundary.

## License

OpsPilot is distributed under the MIT License. See [LICENSE](LICENSE).
