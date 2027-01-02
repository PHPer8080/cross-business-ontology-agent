variable "project_id" {
  description = "GCP project ID where APIs are enabled"
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "project_id must be a valid GCP project ID."
  }
}

variable "services" {
  description = "Set of Google Cloud API service names to enable"
  type        = set(string)

  validation {
    condition     = length(var.services) > 0
    error_message = "services must not be empty."
  }
}
