terraform {
  required_version = ">= 1.7.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }
  # Configure an encrypted/versioned S3 backend and DynamoDB lock table before real use.
}
provider "aws" {
  region = var.aws_region
}
