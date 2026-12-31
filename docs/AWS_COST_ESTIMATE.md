# AWS Infrastructure Cost Estimate (Rough, Plan-Only)

> **Estimate disclaimer:** Numbers below are indicative **on-demand monthly USD estimates** for `ap-south-1` (Mumbai) based on the resources declared in [infrastructure/terraform](file:///d:/opspilot/infrastructure/terraform). Terraform has **not** been applied; actual billing depends on AWS pricing changes, data transfer, log volume, and tax.

## Baseline Architecture Cost (`ap-south-1`, 730 hrs/month)

| Resource | Spec in Terraform | Unit Basis | Est. Monthly (USD) |
|---|---|---|---:|
| Amazon EKS control plane | 1 cluster (`opspilot-cluster`) | \$0.10/hr | ~\$73 |
| EKS worker nodes | 2 × `t3.medium` (On-Demand, `desired_size = 2`) | ~\$0.045/hr each | ~\$66 |
| NAT Gateway (single AZ) | 1 × NAT GW + ~10 GB processed | \$0.045/hr + \$0.045/GB | ~\$33 |
| RDS PostgreSQL 16 | 1 × `db.t4g.micro`, Single-AZ, `20 GB` gp3 encrypted | ~\$0.018/hr + storage | ~\$16 |
| Amazon ECR | 2 private repos (~2 GB stored images) | \$0.10/GB-month | ~\$0.20 |
| AWS Secrets Manager | 1 RDS-managed master secret + API calls | \$0.40/secret | ~\$0.50 |
| Public IPv4 (NAT EIP) | 1 × Elastic IP attached | \$0.005/hr | ~\$3.65 |
| Ingress ALB (external prerequisite) | 1 × ALB + minimal LCUs | ~\$0.0225/hr + LCUs | ~\$18–25 |
| CloudWatch / Prometheus storage | Low demo volume (5–10 GB logs) | ~\$0.50–\$1/GB | ~\$5 |
| **Estimated Baseline Total** | **Dev/Staging-like cluster** | | **~\$215–\$225 / mo** |

## Production Scaling Delta (Optional)

| Upgrade | Incremental Impact |
|---|---:|
| Multi-AZ RDS (`db.t4g.small` + Multi-AZ) | +~\$45–60 / mo |
| Second NAT Gateway (HA across 2 AZs) | +~\$36 / mo |
| Backend HPA scaling 3→6 pods (extra `t3.medium` node) | +~\$33 / mo |
| **Production-hardened estimate** | **~\$330–\$360 / mo** |

## Cost-Optimization Options

1. **Non-prod:** Use **Spot instances** for dev worker nodes (60–70% compute savings) and scale down outside working hours.
2. **Egress:** Add **S3/ECR VPC Gateway & Interface endpoints** if container pull volume grows, to reduce NAT per-GB charges.
3. **Commitments:** Use 1-year Compute Savings Plans & RDS Reserved Instances once traffic stabilizes (~30–40% savings).
4. **Local/Demo:** Keep using Docker Compose locally (**\$0 AWS cost**).
