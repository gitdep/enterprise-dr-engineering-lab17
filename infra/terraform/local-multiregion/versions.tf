terraform {
  required_version = ">= 1.17.0, < 2.0.0"

  required_providers {
    kind = {
      source  = "tehcyx/kind"
      version = "= 0.13.0"
    }
  }
}

provider "kind" {}
