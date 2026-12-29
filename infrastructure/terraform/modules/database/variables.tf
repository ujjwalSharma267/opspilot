variable "project" {
  type = string
}
variable "db_password" {
  type      = string
  sensitive = true
}
variable "private_subnet_ids" {
  type = list(string)
}
variable "db_security_group" {
  type = string
}
