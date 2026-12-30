variable "aws_region" {
  type    = string
  default = "ap-south-1"
}
variable "project" {
  type    = string
  default = "opspilot"
}
variable "kubernetes_version" {
  type        = string
  default     = "1.37"
  description = "EKS Kubernetes minor version. Check AWS regional support before applying."
}
