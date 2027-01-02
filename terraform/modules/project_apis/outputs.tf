output "enabled_services" {
  description = "List of enabled Google Cloud API service names"
  value       = sort(keys(google_project_service.main))
}
