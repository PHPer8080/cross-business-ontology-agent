output "agent_registry_service_names" {
  description = "Map of Data Agent IDs to Agent Registry service resource names"
  value       = { for id, svc in google_agent_registry_service.data_agent : id => svc.id }
}

output "analyst_service_account_email" {
  description = "Email address of the analyst service account"
  value       = google_service_account.analyst.email
}

output "analytics_dataset_id" {
  description = "BigQuery dataset ID for ADK agent analytics logs"
  value       = google_bigquery_dataset.analytics_logs.dataset_id
}

output "model_armor_template_name" {
  description = "Resource ID of the Model Armor template"
  value       = google_model_armor_template.main.id
}
