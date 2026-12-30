module "network" {
  source  = "./modules/network"
  project = var.project
}
module "registry" {
  source  = "./modules/registry"
  project = var.project
}
module "compute" {
  source                  = "./modules/compute"
  project                 = var.project
  kubernetes_version      = var.kubernetes_version
  private_subnet_ids      = module.network.private_subnet_ids
  backend_repository_arn  = module.registry.backend_repository_arn
  frontend_repository_arn = module.registry.frontend_repository_arn
}
module "database" {
  source                     = "./modules/database"
  project                    = var.project
  private_subnet_ids         = module.network.private_subnet_ids
  vpc_id                     = module.network.vpc_id
  eks_cluster_security_group = module.compute.cluster_security_group_id
}
