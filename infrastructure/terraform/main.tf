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

module "compute" {
  source = "./modules/compute"
  project = var.project
  private_subnet_ids = module.network.private_subnet_ids
  app_security_group_id = module.network.app_security_group_id
  backend_image = "${module.registry.backend_url}:latest"
  backend_repository_arn = module.registry.backend_repository_arn
  frontend_image = "${module.registry.frontend_url}:latest"
  frontend_repository_arn = module.registry.frontend_repository_arn
  database_url = "postgresql+psycopg://opspilot:${var.db_password}@${module.database.endpoint}/opspilot"
  jwt_secret = var.jwt_secret
}
