terraform {
  required_version = ">= 1.14"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 7.20.0"
    }
  }

  backend "gcs" {
    prefix = "terraform/state/spoke_moving"
  }
}
