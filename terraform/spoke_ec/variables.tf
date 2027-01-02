variable "ec_project_id" {
  description = "GCP project ID for the EC spoke project"
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.ec_project_id))
    error_message = "ec_project_id must be a valid GCP project ID."
  }

  validation {
    condition     = var.ec_project_id != var.hub_project_id
    error_message = "ec_project_id must differ from hub_project_id."
  }
}

variable "hub_project_id" {
  description = "GCP project ID for the hub project"
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.hub_project_id))
    error_message = "hub_project_id must be a valid GCP project ID."
  }
}

variable "region" {
  description = "Default GCP region for EC spoke resources"
  type        = string
  default     = "us-central1"

  # knowledge_catalog/{glossary,knowledge}/deploy.py の LOCATION と一致させる。
  validation {
    condition     = var.region == "us-central1"
    error_message = "region must be us-central1 to match Knowledge Catalog deploy scripts."
  }
}

variable "table_deletion_protection" {
  description = "Whether to enable deletion protection on BigQuery tables"
  type        = bool
  default     = true
}
