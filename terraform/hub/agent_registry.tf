resource "google_agent_registry_service" "data_agent" {
  for_each = local.business_data_agents

  project      = var.hub_project_id
  location     = "global"
  service_id   = each.key
  display_name = each.key
  description  = each.value.description

  agent_spec {
    type = "NO_SPEC"
  }

  interfaces {
    protocol_binding = "HTTP_JSON"
    url              = "https://geminidataanalytics.googleapis.com/v1/projects/${var.hub_project_id}/locations/global/dataAgents/${each.key}"
  }

  depends_on = [module.project_apis]
}
