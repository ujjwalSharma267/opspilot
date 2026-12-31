# Blue-Green & Canary Deployment Strategies for OpsPilot (Helm)

The default Helm chart uses Kubernetes' built-in `RollingUpdate` strategy across `replicas.backend` and `replicas.frontend`, gated by the pre-upgrade Alembic migration Job (`migration-job.yaml`) and `/ready` probes.

Because `alembic upgrade head` runs **before** new pods replace old pods, always use **expand-and-contract** schema migrations (add nullable columns/tables first; drop old columns only in a later release) before enabling blue-green or canary traffic splitting.

---

## Option A — Blue-Green Deployment (Instant Cutover + Fast Rollback)

Run two full replica sets (`blue` = active, `green` = candidate) and switch the `opspilot-backend` Service selector once `/ready` passes:

1. Deploy the new release with a slot label (e.g., `--set podLabels.slot=green`).
2. Smoke-test the candidate internally via port-forward or a preview Service (`opspilot-backend-preview`).
3. Flip the production `Service.spec.selector.slot` from `blue` → `green`.
4. Keep `blue` scaled warm for 10–15 minutes so rollback is an instant selector flip (or `helm rollback opspilot`).

With **Argo Rollouts**:
```yaml
strategy:
  blueGreen:
    activeService: opspilot-backend
    previewService: opspilot-backend-preview
    autoPromotionEnabled: false   # Manual gate after smoke test
```

## Option B — Canary Deployment (Progressive Traffic Shifting)

Shift a small percentage of traffic to the new version while watching `OpsPilotHigh5xxRate` and p95 latency from `/metrics`:

1. **5% traffic for 5 minutes** → verify `5xx` ratio `< 1%` and `/ready` stays green.
2. **25% traffic for 5 minutes** → verify latency histogram stays `< 300 ms` p95.
3. **50% → 100%** → promote; abort automatically if Prometheus alerts fire.

With **Argo Rollouts**:
```yaml
strategy:
  canary:
    steps:
      - setWeight: 5
      - pause: { duration: 5m }
      - setWeight: 25
      - pause: { duration: 5m }
      - setWeight: 50
      - pause: { duration: 5m }
    analysis:
      templates:
        - templateName: opspilot-5xx-check   # Queries opspilot_http_requests_total
```

## Quick Rollback Commands

```bash
# Check release history
helm history opspilot -n opspilot

# Roll back application manifests immediately
helm rollback opspilot <PREVIOUS_REVISION> -n opspilot
```

> **Database note:** Helm rollback reverts container images and configs, **not** Alembic migrations. Forward-compatible migrations ensure the previous image continues working against the upgraded schema.
