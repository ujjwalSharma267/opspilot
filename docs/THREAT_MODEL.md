# Lightweight threat model

## Assets
User credentials, JWT signing key, database contents, incident descriptions, deployment metadata and optional LLM API key.

## Trust boundaries
Browser to API; API to PostgreSQL; API to external LLM provider; CI runner to container registry; Kubernetes workload to cluster services.

## Main threats and mitigations
- Credential guessing: bcrypt hashes, short-lived JWTs (30 min), refresh-token rotation with reuse detection (SHA-256 hashed in `refresh_tokens`, whole-family revocation on replay), and an in-process per-IP login/refresh rate limit are present. **Remaining:** shared per-IP/account limiting, lockout/backoff and MFA for production.
- Token theft: access & refresh tokens kept in browser local storage in this demo; logout revokes the refresh-token family. The frontend sets CSP and browser security headers. **Remaining:** use secure HttpOnly SameSite cookies or a BFF and TLS for production.
- Broken access control: role guards protect mutating API operations, and an append-only `audit_logs` table records logins, logouts, reuse events, and resource mutations (Admin-only `GET /api/audit-logs`). **Remaining:** add resource-level ownership/tenant checks if scope expands.
- Prompt injection/data exfiltration: incident text is bounded, delimiter-escaped (`<` to `\u003c`), and treated as data, not instructions; provider requests enforce structured `responseSchema` and Pydantic output validation. **Remaining:** redact sensitive data and enforce provider-side retention controls.
- Secret leakage: secrets are read from environment and `.env` is ignored. Pre-commit hooks and CI Gitleaks scan are included. Do not place secrets in Docker build args, images, logs or Terraform state.
- Container compromise: images use non-root users; Helm uses read-only root filesystems, dropped Linux capabilities and seccomp RuntimeDefault. Base image references are digest pinned, and CI enforces a Trivy CRITICAL/HIGH scan gate plus generates CycloneDX SBOMs. **Remaining:** admission policy and regular image rebuild/scan cadence.
- Cloud workload identity: VPC CNI permissions are assigned with EKS Pod Identity to the `aws-node` service account and scoped to the cluster. Worker nodes retain only node, image-pull and Pod Identity agent permissions. **Remaining:** review each add-on and workload role before expanding the cluster.
- Database exposure: Terraform defines private subnets and a DB security group allowing PostgreSQL only from the EKS cluster security group. **Remaining:** private operator connectivity, TLS, KMS key policy review, backups and restore drills.

## Operational response
Rotate `GEMINI_API_KEY` in the secret manager and roll workloads; rotate the RDS-managed DB password through Secrets Manager and refresh the application secret in a coordinated maintenance window. Rotate `JWT_SECRET` with planned invalidation of all existing sessions. Review request and provider usage logs, and revoke compromised credentials. These logs are operational correlation records, not a durable audit trail.
