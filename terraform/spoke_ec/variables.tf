variable "analyst_service_account_id" {
  description = "Account ID of the analyst service account in the hub project"
  type        = string
  default     = "kurashi-works-analyst"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.analyst_service_account_id))
    error_message = "analyst_service_account_id must be 6-30 chars, start with a lowercase letter, and use lowercase letters, digits, or hyphens."
  }
}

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
}
