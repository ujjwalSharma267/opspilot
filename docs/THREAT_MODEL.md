# Lightweight threat model

## Assets
User credentials, JWT signing key, database contents, incident descriptions, deployment metadata and optional LLM API key.

## Trust boundaries
Browser to API; API to PostgreSQL; API to external LLM provider; CI runner to container registry; Kubernetes workload to cluster services.

## Main threats and mitigations
- Credential guessing: bcrypt hashes and short-lived JWTs are present. **Remaining:** add per-IP/account login rate limiting, lockout/backoff and MFA for production.
- Token theft: bearer token kept in browser local storage in this demo. **Remaining:** use secure HttpOnly SameSite cookies or a BFF, TLS, CSP and refresh-token rotation for production.
- Broken access control: role guards protect mutating API operations. **Remaining:** add resource-level ownership/tenant checks if scope expands.
- Prompt injection/data exfiltration: incident text is bounded and treated as data, not instructions. **Remaining:** redact sensitive data, use provider-side retention controls, and validate a strict structured output schema.
- Secret leakage: secrets are read from environment and `.env` is ignored. CI Gitleaks scan is included. Do not place secrets in Docker build args, images, logs or Terraform state.
- Container compromise: images use non-root users and dropped Linux capabilities in Helm. **Remaining:** enforce read-only root filesystem compatibility, seccomp RuntimeDefault, image digest pinning and admission policy.
- Database exposure: Terraform defines private subnets and a DB security group allowing PostgreSQL only from the app security group. **Remaining:** private connectivity, TLS, KMS, backups and restore drills.

## Operational response
Rotate `LLM_API_KEY` in the secret manager and roll workloads; rotate the DB password by updating the managed DB and application secret in a coordinated maintenance window. Rotate `JWT_SECRET` with planned invalidation of all existing sessions. Review audit logs and revoke compromised credentials.
