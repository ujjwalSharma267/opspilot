# ADR 0004: EKS Pod Identity, NetworkPolicy, and External RDS PostgreSQL

- **Status:** Accepted (Plan/Validate Only — Not Applied)
- **Date:** 2026-12-30

## Context
Production workloads require least-privilege IAM, encrypted managed Postgres, Pod-level network segmentation, and reproducible deployment manifests without coupling Kubernetes pods to database lifecycle.

## Decision
Keep PostgreSQL external to the cluster (encrypted RDS PG16 in private subnets with Secrets Manager password management). Deploy backend/frontend via Helm with `NetworkPolicy` and a pre-upgrade migration `Job`. In Terraform, configure private-only EKS with `vpc-cni` `enableNetworkPolicy = "true"` and scope CNI IAM via **EKS Pod Identity** (`aws-node` service account only).

## Consequences
- **Positive:** Worker nodes carry no CNI IAM policy; ECR pull is restricted to the 2 OpsPilot repo ARNs; `/metrics` stays `ClusterIP`-only; replicas never race DB migrations.
- **Negative:** Private EKS API requires VPN/bastion/runner network access; external-secrets operator and Ingress controller must be installed separately.
