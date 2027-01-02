variable "agent_registry_viewer_condition_description" {
  description = "IAM condition description for project-level roles/agentregistry.viewer"
  type        = string
  default     = null
}

variable "agent_registry_viewer_condition_title" {
  description = "IAM condition title for project-level roles/agentregistry.viewer"
  type        = string
  default     = "Registry discovery excluding skills"
}

variable "analyst_impersonators" {
  description = "Principals allowed to impersonate the analyst service account (user:... or serviceAccount:...)"
  type        = set(string)

  validation {
    condition = alltrue([
      for member in var.analyst_impersonators :
      can(regex("^(user|serviceAccount):[^\\s@]+@[^\\s@]+\\.[^\\s@]+$", member))
    ])
    error_message = "Each analyst_impersonators entry must start with user: or serviceAccount: and contain a valid email address."
  }
}

variable "analyst_service_account_id" {
  description = "Account ID of the analyst service account in the hub project"
  type        = string
  default     = "kurashi-works-analyst"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.analyst_service_account_id))
    error_message = "analyst_service_account_id must be 6-30 chars, start with a lowercase letter, and use lowercase letters, digits, or hyphens."
  }
}

variable "analytics_dataset_id" {
  description = "BigQuery dataset ID for ADK agent analytics logs"
  type        = string
  default     = "cross_business_ontology_agent_logs"
}

variable "analytics_table_id" {
  description = "BigQuery table ID for ADK agent analytics events"
  type        = string
  default     = "agent_events"
}

variable "enable_analytics_log_table_iam" {
  description = "Whether to manage roles/bigquery.dataEditor on the analytics log table (enable after ADK creates the table)"
  type        = bool
}

variable "hub_project_id" {
  description = "GCP project ID for the hub project"
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.hub_project_id))
    error_message = "hub_project_id must be a valid GCP project ID."
  }
}

variable "model_armor_template_id" {
  description = "Model Armor template ID"
  type        = string
  default     = "kurashi-works-analysis"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,62}$", var.model_armor_template_id))
    error_message = "model_armor_template_id must be a valid Model Armor template ID."
  }
}

variable "region" {
  description = "Default GCP region for regional resources in the hub project"
  type        = string
  default     = "us-central1"
}
