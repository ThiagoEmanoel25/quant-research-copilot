terraform {
  required_version = ">= 1.9"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
  # Remote state for a real deploy (create the bucket first, outside this stack):
  # backend "s3" { bucket = "<state-bucket>", key = "qrc/terraform.tfstate", region = "us-east-1", use_lockfile = true }
}

provider "aws" {
  region = var.region
  default_tags { tags = { project = "quant-research-copilot", env = var.env } }
}
