output "vpc_id" {
  value = module.network.vpc_id
}
output "rds_master_secret_arn" { value = module.database.master_user_secret_arn }
output "eks_cluster_name" { value = module.compute.cluster_name }
output "eks_cluster_security_group_id" { value = module.compute.cluster_security_group_id }
output "backend_ecr_url" {
  value = module.registry.backend_url
}
output "frontend_ecr_url" {
  value = module.registry.frontend_url
}
