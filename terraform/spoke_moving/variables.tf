variable "analyst_service_account_id" {
  description = "Account ID of the analyst service account in the hub project"
  type        = string
  default     = "kurashi-works-analyst"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.analyst_service_account_id))
    error_message = "analyst_service_account_id must be 6-30 chars, start with a lowercase letter, and use lowercase letters, digits, or hyphens."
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

variable "moving_project_id" {
  description = "GCP project ID for the moving spoke project"
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.moving_project_id))
    error_message = "moving_project_id must be a valid GCP project ID."
  }

  validation {
    condition     = var.moving_project_id != var.hub_project_id
    error_message = "moving_project_id must differ from hub_project_id."
  }
}

variable "region" {
  description = "Default GCP region for moving spoke resources"
  type        = string
  default     = "us-central1"
}
