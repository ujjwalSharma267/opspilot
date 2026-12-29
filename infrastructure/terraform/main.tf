module "network" {
  source  = "./modules/network"
  project = var.project
}
module "database" {
  source             = "./modules/database"
  project            = var.project
  db_password        = var.db_password
  private_subnet_ids = module.network.private_subnet_ids
  db_security_group  = module.network.db_security_group_id
}
module "registry" {
  source  = "./modules/registry"
  project = var.project
}
