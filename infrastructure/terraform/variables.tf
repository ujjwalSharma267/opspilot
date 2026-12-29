variable "aws_region" {
  type    = string
  default = "ap-south-1"
}
variable "project" {
  type    = string
  default = "opspilot"
}
variable "db_password" {
  type        = string
  sensitive   = true
  description = "Supply through TF_VAR_db_password; never commit a value."
}
