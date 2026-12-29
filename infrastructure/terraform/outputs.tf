output "vpc_id" {
  value = module.network.vpc_id
}
output "private_db_endpoint" {
  value = module.database.endpoint
}
output "backend_ecr_url" {
  value = module.registry.backend_url
}
output "frontend_ecr_url" {
  value = module.registry.frontend_url
}
