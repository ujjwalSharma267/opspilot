# Architecture and operational decisions

## Request path
Browser -> React/Vite served by Nginx -> FastAPI -> SQLAlchemy -> PostgreSQL. FastAPI exposes REST resources and OpenAPI at `/docs`. The AI adapter uses Gemini when configured, otherwise deterministic mock mode.

## Data model
- `users`: identity, bcrypt password hash, role, and active state.
- `services`: owner, environment, repository and health state (unique per environment).
- `incidents`: service, severity, lifecycle state, assignee and timestamps.
- `incident_events`: append-only comments/edits/status notes that form the incident timeline.
- `deployments`: service, version, environment, result and actor.
- `audit_logs`: append-only security and mutation log correlated by `request_id` (Admin-only read).
- `refresh_tokens`: SHA-256 hashed rotating refresh tokens with family-based reuse revocation.

## Operational decisions
- PostgreSQL is the runtime database; SQLite is only used in isolated tests.
- JWT access tokens expire after 30 minutes; refresh tokens rotate on use and revoke the whole family on reuse. RBAC is enforced by FastAPI dependencies.
- `GET /api/dashboard` uses a 10-second in-process TTL cache (`X-Cache: hit|miss`), invalidated on service, incident, and deployment mutations.
- AI text is a draft and must be reviewed by an engineer. Incident text is treated as untrusted data. Optional async drafts run via FastAPI `BackgroundTasks` (`202` + polling).
- Terraform is plan/validate only for this assignment; no AWS resources are created. See [AWS_COST_ESTIMATE.md](AWS_COST_ESTIMATE.md) and [adr/](adr/) for recorded decisions.
- Compose is the primary reviewer path. Helm provides Kubernetes manifests (see [../helm/opspilot/DEPLOYMENT_STRATEGIES.md](../helm/opspilot/DEPLOYMENT_STRATEGIES.md) for blue-green/canary rollouts).

## SLO proposals
- Availability: 99.5% successful API requests per rolling 30 days, excluding planned maintenance.
- Latency: p95 non-AI API latency under 300 ms over 30 days.
- Error rate: fewer than 1% of non-4xx API responses over 30 days.

Alert proposal: `monitoring/alerts.yml` fires when the 5xx ratio exceeds 5% for five minutes.
