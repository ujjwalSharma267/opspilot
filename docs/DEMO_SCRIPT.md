# 10-minute reviewer walkthrough

1. **0:00–1:00 — Product and architecture.** Explain the night-shift handover problem, React/FastAPI/PostgreSQL split, JWT/RBAC and why mock AI is default.
2. **1:00–2:00 — Login/RBAC.** Sign in as Admin, then show the Viewer account cannot mutate service or incident resources (HTTP 403).
3. **2:00–4:00 — Incident workflow.** Create a SEV2 incident, find it through search, open detail, advance Open → Investigating → Resolved and point out the resolution timestamp/MTTR.
4. **4:00–5:00 — AI draft.** Generate the mock summary and postmortem. Explain that root cause is explicitly undetermined until telemetry verifies it.
5. **5:00–6:00 — Service/deployment views.** Show health states and record a version/commit deployment as Engineer.
6. **6:00–7:00 — API and persistence.** Open `/docs`, `/health`, `/ready`, `/metrics`; restart containers and confirm database volume persistence.
7. **7:00–8:30 — Delivery.** Explain multi-stage non-root images, Compose health gating, CI test/build/Trivy/Gitleaks, Helm probes/HPA/NetworkPolicy.
8. **8:30–10:00 — IaC and trade-offs.** Show Terraform modules and explain plan-only boundary. Discuss remaining work: production auth hardening, deeper tests, full AWS runtime, and observability dashboards.

Suggested live change: update the incident description or add a new service as Admin, then refresh the dashboard. Suggested debug scenario: deliberately stop PostgreSQL and show `/ready` failing while `/health` remains healthy.
