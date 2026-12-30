variable "project" {
  type = string
}
variable "private_subnet_ids" {
  type = list(string)
}
variable "app_security_group_id" {
  type = string
}
variable "backend_image" {
  type = string
}
variable "frontend_image" {
  type = string
}
variable "database_url" {
  type      = string
  sensitive = true
}
variable "jwt_secret" {
  type      = string
  sensitive = true
}

variable "backend_repository_arn" {
  type = string
}
variable "frontend_repository_arn" {
  type = string
}
