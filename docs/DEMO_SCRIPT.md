# 10-minute reviewer walkthrough

1. **Start (1 min):** From a clean clone run `cp .env.example .env` and `docker compose up --build`. Open `http://localhost:8080` and explain Compose service health dependencies.
2. **Dashboard (1 min):** Sign in as Admin. Explain incident severity counts, service health, seven-day deployments, average MTTR, and the 10-second TTL cache (`X-Cache: miss` → `hit`).
3. **Service administration (1 min):** Create a test service, change its health state, and show that only Admin can manage services. Attempt deletion after recording a deployment to show history protection (`409`).
4. **Incident workflow (2 min):** Create a SEV2 incident, search/filter it, open its detail, use **Edit details**, and add a timeline comment. Advance Open -> Investigating -> Resolved and show computed MTTR.
5. **AI draft (1 min):** Generate summary and postmortem in default mock mode (or Gemini if configured). Show the `HUMAN REVIEW REQUIRED` label, explain prompt-injection defenses, timeout/cost logging, and mention the async `ai-summary/jobs` (`202`) endpoint.
6. **RBAC, Users & Audit Log (1 min):** Show `/users` and `/audit` as Admin (showing login and mutation records correlated by `request_id`). Log out (revoking refresh-token family) and sign in as Viewer; show read access and confirm mutations return HTTP `403`.
7. **Operations (1 min):** Open `/health`, `/ready`, `/metrics` and `/docs`. Explain sanitized request IDs, structured JSON logs (`user_id`/`incident_id`), route-templated Prometheus metrics, and `monitoring/alerts.yml`.
8. **Delivery & ADRs (2 min):** Walk through multi-stage Dockerfiles, `.pre-commit-config.yaml`, GitHub Actions (Trivy gate, CycloneDX SBOMs, Gitleaks), Helm chart (+ `DEPLOYMENT_STRATEGIES.md`), ADRs (`docs/adr/`), `docs/AWS_COST_ESTIMATE.md`, and plan-only Terraform. State clearly that Terraform has not been applied to AWS.

## Demo credentials

Use the three local-only accounts documented in the root README. Never use these passwords outside this disposable local demo.

## Live change suggestion

Change the default service health from `healthy` to `degraded` in the service edit flow, refresh the dashboard and explain how the health distribution changes. Revert it after the demo.
