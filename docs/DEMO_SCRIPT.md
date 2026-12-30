# 10-minute reviewer walkthrough

1. **Start (1 min):** From a clean clone run `cp .env.example .env` and `docker compose up --build`. Open `http://localhost:8080` and explain Compose service health dependencies.
2. **Dashboard (1 min):** Sign in as Admin. Explain incident severity counts, service health, seven-day deployments and average MTTR.
3. **Service administration (1 min):** Create a test service, change its health state, and show that only Admin can manage services. Attempt deletion after recording a deployment to show history protection.
4. **Incident workflow (2 min):** Create a SEV2 incident, search/filter it, open its detail and add a timeline comment. Advance Open -> Investigating -> Resolved and show computed MTTR.
5. **AI draft (1 min):** Generate summary and postmortem in default mock mode. Explain that likely root cause is explicitly unverified. If an LLM key is configured, explain timeout, token accounting and cost estimate.
6. **RBAC (1 min):** Log out and sign in as Viewer. Show dashboard and incident read access; attempt a mutation through `/docs` and show HTTP 403.
7. **Operations (1 min):** Open `/health`, `/ready`, `/metrics` and `/docs`. Explain request IDs, counters, latency histogram and alert rule.
8. **Delivery (2 min):** Walk through multi-stage Dockerfiles, GitHub Actions, Trivy/Gitleaks, Helm chart and Terraform. State clearly that Terraform is validation/plan-only and has not been applied to AWS.

## Demo credentials

Use the three local-only accounts documented in the root README. Never use these passwords outside this disposable local demo.

## Live change suggestion

Change the default service health from `healthy` to `degraded` in the service edit flow, refresh the dashboard and explain how the health distribution changes. Revert it after the demo.
