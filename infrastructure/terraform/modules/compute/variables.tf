variable "project" {
  type = string
}
variable "private_subnet_ids" {
  type = list(string)
}
variable "kubernetes_version" {
  type = string
}
variable "backend_repository_arn" {
  type = string
}
variable "frontend_repository_arn" {
  type = string
}
