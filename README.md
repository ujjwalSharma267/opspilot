# OpsPilot — AI-Assisted Incident & Deployment Dashboard

A local-first internal operations portal built for the Brudite Software Associate take-home assignment. OpsPilot lets engineers record and triage incidents, track deployments, inspect service health and draft incident summaries/postmortems with an optional LLM provider. The default AI mode is deterministic mock mode, so reviewers do not need an API key.

> **Scope and honesty:** This is an assignment implementation, not a hardened production service. The local demo credentials and fallback secrets are intentionally for local use only. Replace all secrets, add TLS/managed identity, configure production database backups, and complete the hardening items in `docs/THREAT_MODEL.md` before any real deployment.

## Quick start

Requirements: Docker Engine and Docker Compose v2.

```bash
cp .env.example .env
# Optional: change POSTGRES_PASSWORD and JWT_SECRET in .env
# Optional: change BACKEND_HOST_PORT or FRONTEND_HOST_PORT if local ports are occupied
docker compose up --build
```

In PowerShell, use `Copy-Item .env.example .env` for the first command. The Compose ports bind to loopback so the demo credentials and fallback secrets stay local to the machine.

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
  AI -->|optional GEMINI_API_KEY| L[Gemini generateContent API]
  A --> O[JSON logs + Prometheus metrics]
  C[GitHub Actions] --> I[Build + test + scan images]
  I --> H[Helm / Kubernetes]
  T[Terraform validation only] --> AWS[AWS VPC / ECR / EKS / RDS design]
```

### Data model

- `users`: identity, bcrypt password hash and role.
- `services`: name, owner, environment, repository URL and health status.
- `incidents`: service, severity, status, assignee, creator, timestamps; `resolved_at` is set when the incident transitions to resolved and is used for MTTR.
- `incident_events`: append-only timeline messages and status changes associated with an incident and user.
- `deployments`: service, version/commit, environment, status, deployer and timestamp.

All primary identifiers are UUIDs. Database timestamps are UTC. `incident_events` is the incident timeline; status changes, field edits and comments are represented there. Services cannot be deleted while incidents or deployments refer to them. Incident transitions are sequential (`open` → `investigating` → `resolved` → `closed`); average MTTR uses resolved and closed incidents and is unavailable when there is no resolved data.

### Why React (Vite) instead of HTMX/Jinja

The portal relies on interactive filtering/pagination, inline role-aware controls across dashboard cards/charts, modal AI draft previews, and client-side cache invalidation after mutations (via TanStack Query). Using React + TypeScript with Vite gives compile-time type safety matching the FastAPI API contract, clean Nginx static serving with strict CSP, and clear separation between API and UI.

## API overview

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| POST | `/api/auth/login` | Public | Obtain short-lived JWT |
| GET | `/api/auth/me` | Authenticated | Current user |
| GET/POST | `/api/services` | Auth / Admin | List / create service |
| PATCH/PUT/DELETE | `/api/services/{id}` | Admin | Partially update, replace or delete service |
| GET/POST | `/api/incidents` | Auth / Engineer+ | Search/list / create incident |
| GET | `/api/incidents/{id}` | Authenticated | Incident detail + timeline |
| PATCH | `/api/incidents/{id}` | Engineer+ | Edit incident title, description, severity or assignee |
| PATCH | `/api/incidents/{id}/status` | Engineer+ | Advance incident status |
| POST | `/api/incidents/{id}/comments` | Engineer+ | Append a timeline comment |
| POST | `/api/incidents/{id}/ai-summary` | Engineer+ | Generate summary/postmortem draft |
| GET/POST | `/api/deployments` | Auth / Engineer+ | Paginated list / record deployments |
| GET/POST | `/api/users` | Admin | List / create users |
| PATCH | `/api/users/{id}` | Admin | Update a user's name, role or active state |
| GET | `/api/dashboard` | Authenticated | KPI aggregates |

List endpoints support pagination. Incidents support `search`, `status`, `severity`, `service_id`, `page` and `page_size` query parameters. FastAPI provides interactive OpenAPI documentation at `/docs`.

## AI behaviour and safety

- `docker-compose.yml` defaults to `AI_MODE=mock`, so a clean clone without an API key runs deterministically out of the box. `.env.example` configures `AI_MODE=gemini` with an empty `GEMINI_API_KEY`, which also falls back to mock mode until a real key is supplied.
- Gemini mode uses `AI_MODE=gemini`, `GEMINI_API_KEY`, `AI_MODEL` (default `gemini-3.5-flash-lite`), `AI_TIMEOUT_SECONDS`, `AI_INPUT_USD_PER_1M`, and `AI_OUTPUT_USD_PER_1M` via the REST `generateContent` API with structured `responseSchema`.
- Mock mode creates deterministic summary or postmortem drafts from incident fields and timeline events.
- The provider call has a 12-second timeout. Provider failures (HTTP 401/403, 404, 429, timeout, invalid JSON) return HTTP 502 with safe, actionable messages without leaking keys or internal stack traces.
- Incident text is treated as untrusted data inside `<incident_data>` delimiters (`<` escaped to `\u003c`), input fields are bounded to 12,000 characters, output is capped and Pydantic-validated, and the UI renders drafts as plain text labeled `HUMAN REVIEW REQUIRED`.
- Never paste secrets or personal data into incident descriptions. Provider usage/cost reconciliation must use provider billing data; the logged estimated cost is not a billing-grade measurement.

When `AI_MODE=gemini` is selected without `GEMINI_API_KEY`, the app intentionally falls back to mock mode. AI requests are rate-limited in process; this limit is not shared between replicas. Gemini mode sends the bounded incident description and timeline to the Google Gemini API; do not include secrets or sensitive personal data in incidents.

Example optional `.env` settings:

```dotenv
AI_MODE=gemini
GEMINI_API_KEY=replace_me
AI_MODEL=gemini-3.5-flash-lite
AI_TIMEOUT_SECONDS=12
```

Create `GEMINI_API_KEY` from Google AI Studio / Google Cloud with Gemini API access enabled.

## Development and tests

Backend (Python 3.12 recommended):

```bash
make test
```

`make test` runs the backend suite and builds the frontend image with `npm ci` from the committed lockfile. To run the checks separately:

On Windows without GNU Make, run `docker compose run --rm backend-test` and `docker compose build frontend`.

```bash
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
source .venv/bin/activate
pip install -r requirements-dev.txt
ruff check --select F app tests
black --check app tests
pytest -q
```

Frontend:

```bash
cd frontend
npm ci
npm run build
```

The automated tests cover health, seeded login, Viewer RBAC denial, incident creation and lifecycle, AI mock output, timeline comments, MTTR, invalid input and Admin user creation. The service and deployment APIs are also available for interactive testing through `/docs`.

## Container and Kubernetes

- Multi-stage backend and frontend Dockerfiles; containers run as non-root users.
- Compose includes PostgreSQL and backend health gating, an Nginx `/api` proxy, frontend health checks and persistent storage.
- Helm chart under `helm/opspilot` contains frontend/backend Deployments and Services, Ingress, ConfigMap, Secret reference example, probes, resource requests/limits, HPA and a basic NetworkPolicy.
- The chart expects a managed/external PostgreSQL database and a pre-created `opspilot-secrets` Secret containing `DATABASE_URL` and `JWT_SECRET`; include `GEMINI_API_KEY` only when real-provider mode is enabled. Populate it through an approved Secrets Manager integration. Secret values are not stored in Helm values. Its pre-install/pre-upgrade Job runs Alembic before the backend rollout; install a metrics server for HPA metrics.
- Helm disables local demo account seeding. After the first install, create the first admin interactively from a private operator session: `kubectl exec -it deploy/opspilot-backend -n opspilot -- python -m app.bootstrap_admin admin@example.com "Ops Admin"`. The command prompts for a 12+ character password and refuses to run when an admin already exists. For dev, use the `opspilot-dev` namespace.
- Production values reference the pre-created `opspilot-tls` TLS Secret. Create it before installing the chart and replace the example hostname with the real frontend hostname.

Validate locally when tools are installed:

```bash
helm lint helm/opspilot
helm template opspilot helm/opspilot -f helm/opspilot/values-dev.yaml
```

For a real install, first build and publish versioned backend/frontend images and set the values to those tags. Create the `opspilot-secrets` Kubernetes Secret out of band from `docs/secret.example.yaml` after filling its placeholders in a private working copy. The production values also require an existing `opspilot-tls` Secret, an Ingress NGINX controller and a metrics server. Then install with:

```bash
helm upgrade --install opspilot helm/opspilot --namespace opspilot --create-namespace \
  -f helm/opspilot/values-prod.yaml \
  --set-string image.backend=ghcr.io/ORG/opspilot-backend:VERSION \
  --set-string image.frontend=ghcr.io/ORG/opspilot-frontend:VERSION \
  --set ingress.host=opspilot.example.com
```

The chart is validated but has not been installed. The backend service is ClusterIP-only; use an operator network path for the private EKS API. Production API docs are not exposed by Ingress; use a private port-forward if needed.

## Terraform (plan/validate only)

`infrastructure/terraform` describes a VPC, public/private subnets with NAT egress, private EKS control plane and managed workers, ECR repositories, and encrypted private RDS PostgreSQL. The VPC CNI uses an EKS Pod Identity role scoped to the `aws-node` service account; the worker role does not receive the CNI policy. RDS manages its master password in AWS Secrets Manager; the database security group accepts PostgreSQL only from the EKS cluster security group. The Kubernetes API endpoint is private. The configuration is validated but intentionally not applied to AWS. A real deployment requires a network path to the private cluster endpoint and an Ingress controller with TLS.

```bash
cd infrastructure/terraform
terraform fmt -check -recursive
terraform init -backend=false
terraform validate
terraform plan
```

The plan command requires AWS credentials and inspects the configured account; it does not apply changes. The EKS managed node group, NAT gateway, and RDS instance incur cost if applied. Before a real apply, configure an encrypted and versioned S3 backend with public access blocked and DynamoDB state locking; bootstrap and secure that backend separately. Populate the chart's existing Kubernetes Secret from AWS Secrets Manager through an approved external-secrets integration. Never commit `.tfstate`, `.tfvars`, or credentials.

## CI/CD

`.github/workflows/ci.yml` runs backend lint/format/tests, frontend install/build, Helm lint/template, Terraform format/validation, Docker image builds, Trivy HIGH/CRITICAL scans, and Gitleaks. The scanned images are uploaded as a short-lived CI artifact; builds do not push to a registry. To publish, add a protected release workflow using GitHub OIDC to assume a narrowly scoped AWS role (or GHCR permissions); do not put long-lived AWS keys in workflow YAML.

## SLOs and alert proposal

Proposed initial objectives (to be measured, not claims of achieved production performance):

- Availability: 99.5% successful API requests over a rolling 30-day window, excluding planned maintenance.
- Latency: p95 non-AI API latency under 300 ms over 30 days.
- Error rate: fewer than 1% of non-4xx API responses over 30 days.

Alert proposal: `monitoring/alerts.yml` triggers a warning when the 5-minute server-side 5xx ratio exceeds 5% for five minutes. Request counters and latency histograms are exposed at `/metrics`; labels use route templates rather than raw IDs to avoid high cardinality. These are proposed objectives and an alert rule, not measured service results. Prometheus must scrape `/metrics` and load the rule file for the alert to fire.

## Security notes and trade-offs

- Passwords are bcrypt-hashed; JWTs expire after 30 minutes; RBAC checks are enforced server-side.
- CORS is restricted to configured frontend origins; the frontend Nginx server sets CSP and browser security headers; basic in-process auth/AI rate limits are added; secrets are environment variables and `.env` is ignored.
- Never log passwords, bearer tokens or full AI prompts. HTTP logs include request IDs and route/status data; AI logs include model and token counts without prompts. The current rate limiter is in-process and intended for a single local instance; use a shared limiter for multiple replicas. Add persistent audit events for every mutation, refresh-token rotation, CSRF protection if cookie auth is introduced, and per-object authorization before production.
- The demo's service ownership model is global (not multi-tenant), as requested. A Viewer can read all incident detail and cannot mutate resources.
- Service CRUD and user administration are admin-only. Incident state transitions are sequential; engineers can edit incident details and append comments. MTTR is captured on resolution.
- Database migrations are supplied in `backend/alembic`; Compose runs `alembic upgrade head` before starting the API and Helm runs it as a pre-deployment Job. SQLAlchemy metadata creation remains available for local tests and bootstrap.

### Key and database password rotation

- **Gemini API key:** create a replacement key in Google AI Studio / Google Cloud, update the local `.env` or production secret-manager entry, restart/roll the backend, verify an AI draft, then revoke the old key. Never put the key in Terraform variables or image build args.
- **JWT secret:** generate a new random value of at least 32 characters, update the local `.env` or production secret-manager entry and roll the backend. All existing access tokens become invalid and users must sign in again. Coordinate all replicas so they use the same value.
- **Database password:** for the Compose demo, stop the app, update `POSTGRES_PASSWORD` and the PostgreSQL role password together, then restart. For AWS, rotate the RDS-managed credential through Secrets Manager and update/reload the Kubernetes `DATABASE_URL` secret via the chosen external-secrets integration. Verify `/ready` after rollout. Do not print secret values in shell history or logs.

### Known limits and next steps

- Local demo credentials and Compose fallback secrets are public examples for local use only. They are not suitable for shared environments.
- Rate limits and process state are local to each backend process. There is no distributed limiter, persistent audit trail, refresh token, MFA, or per-object ownership policy.
- The chart expects external PostgreSQL and an existing Kubernetes Secret. Terraform does not provision an Ingress controller, external-secrets controller, or public TLS certificate. The EKS endpoint is private, so operators need private network access to administer it.
- The SLOs are proposals; there is no production traffic or measured SLO report.
- Next: add production identity and shared rate limiting, durable audit events, restore-tested backups, monitoring scrape/rule deployment, and a protected OIDC-based image release workflow.

## AI-use disclosure

AI coding assistants (ChatGPT / Antigravity) were used to help scaffold and iterate on the FastAPI backend, React frontend, Helm/Terraform configs, tests, and documentation, as well as to audit the repository against the assignment specification. I ran and verified the Docker Compose stack, test suite, linters, Helm chart, and Terraform validation locally, reviewed security and configuration decisions (including switching the LLM adapter from OpenAI to Gemini with mock fallback and structured schema validation, restoring backend hardening, and adding the Admin Users and Incident Edit UI flows), and take ownership of explaining and modifying every file during the walkthrough.

## Further production work

1. Add comprehensive unit/API/integration tests and test coverage reporting.
2. Add durable audit logging, shared auth/AI rate limiting and refresh-token rotation.
3. Deploy Prometheus scraping and alert rules, then add a Grafana dashboard and measured SLO reporting.
4. Complete Terraform runtime/IAM modules and OIDC-based image publishing/deployment.
5. Add background AI jobs, retries, provider token accounting and persisted AI draft history.
6. Add object-level ownership rules and accessibility review.

## Demo walkthrough

See [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) for the full 10-minute walkthrough script, and [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) for the lightweight threat model.

1. Sign in as Admin; show dashboard cards and charts.
2. Open Incidents; create a SEV2 incident for a seeded service, edit its details, and filter/search.
3. Generate AI summary and postmortem drafts; explain why output is explicitly labeled for human review.
4. Advance status to Investigating, then Resolved; show computed MTTR and append-only timeline.
5. Show Services, Deployments, and Admin Users management; explain the RBAC difference using Viewer credentials.
6. Show `/docs`, `/health`, `/ready`, `/metrics`, Compose, CI workflow, Helm and Terraform plan-only boundary.

## License

OpsPilot is distributed under the MIT License. See [LICENSE](LICENSE).
