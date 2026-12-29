terraform {
  required_version = "~> 1.17"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  # State stays local (git-ignored). eks_teardown.sh needs it, so do not delete
  # terraform.tfstate while the environment is up.
}

provider "aws" {
  region              = var.region
  profile             = var.profile
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = local.tags
  }
}
