terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Terraform's record of what it created. It lives in S3 and not in the codespace, because without
  # this record you can't run "terraform destroy", and the bill keeps going.
  backend "s3" {
    key          = "note-chat/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true # stops two runs from changing things at the same time
  }
}

provider "aws" {
  region = "us-east-1"
  default_tags {
    tags = { Project = "note-chat" }
  }
}
