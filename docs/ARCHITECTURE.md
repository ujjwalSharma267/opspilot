# Architecture and operational decisions

## Request path
Browser -> React/Vite served by Nginx -> FastAPI -> SQLAlchemy -> PostgreSQL. FastAPI exposes REST resources and OpenAPI at `/docs`. The AI adapter uses Anthropic when configured, otherwise deterministic mock mode.

## Data model
- `users`: identity, bcrypt password hash and role.
- `services`: owner, environment, repository and health state.
- `incidents`: service, severity, lifecycle state, assignee and timestamps.
- `incident_events`: append-only comments/status notes that form the incident timeline.
- `deployments`: service, version, environment, result and actor.

## Operational decisions
- PostgreSQL is the runtime database; SQLite is only used in isolated tests.
- JWTs expire after 30 minutes. RBAC is enforced by FastAPI dependencies.
- AI text is a draft and must be reviewed by an engineer. Incident text is treated as untrusted data.
- Terraform is plan/validate only for this assignment; no AWS resources are created.
- Compose is the primary reviewer path. Helm provides Kubernetes manifests for backend and frontend.

## SLO proposals
- Availability: 99.5% successful API requests per rolling 30 days, excluding planned maintenance.
- Latency: p95 non-AI API latency under 300 ms over 30 days.
- Error rate: fewer than 1% of non-4xx API responses over 30 days.

Alert proposal: `monitoring/alerts.yml` fires when the 5xx ratio exceeds 5% for five minutes.
