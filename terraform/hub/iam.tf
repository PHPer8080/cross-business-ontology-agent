resource "google_service_account" "analyst" {
  project      = var.hub_project_id
  account_id   = local.analyst_service_account_id
  display_name = local.analyst_service_account_id
  description  = "Phase 0 cross-business analysis runtime"

  lifecycle {
    precondition {
      condition     = length(local.business_data_agents) == 3 && !contains(keys(local.business_data_agents), "agent-log-investigator")
      error_message = "Expected exactly 3 business Data Agent definitions and no operations Data Agent (agent-log-investigator)."
    }
  }

  depends_on = [module.project_apis]
}

resource "google_service_account_iam_member" "analyst_token_creator" {
  for_each = var.analyst_impersonators

  service_account_id = google_service_account.analyst.name
  role               = local.iam_roles.analyst_impersonator
  member             = each.value
}

resource "google_project_iam_member" "analyst_project_roles" {
  for_each = local.iam_roles.analyst_project

  project = var.hub_project_id
  role    = each.value
  member  = local.analyst_member
}

# Skill 4 件の個別 roles/agentregistry.viewer は専用リソース未提供のため、プロジェクト付与から除外する。
resource "google_project_iam_member" "analyst_agent_registry_viewer" {
  project = var.hub_project_id
  role    = local.iam_roles.analyst_agent_registry_viewer
  member  = local.analyst_member

  condition {
    title       = var.agent_registry_viewer_condition_title
    description = var.agent_registry_viewer_condition_description
    expression  = "!(resource.type in ['agentregistry.googleapis.com/Skill', 'agentregistry.googleapis.com/SkillRevision'])"
  }
}

resource "google_gemini_data_analytics_data_agent_iam_member" "analyst_user" {
  for_each = local.business_data_agents

  project       = var.hub_project_id
  location      = "global"
  data_agent_id = each.key
  role          = local.iam_roles.analyst_data_agent_user
  member        = local.analyst_member

  depends_on = [module.project_apis]
}

resource "google_bigquery_table_iam_member" "analyst_analytics_logs_editor" {
  count = var.enable_analytics_log_table_iam ? 1 : 0

  project    = var.hub_project_id
  dataset_id = google_bigquery_dataset.analytics_logs.dataset_id
  table_id   = var.analytics_table_id
  role       = local.iam_roles.analyst_analytics_logs_editor
  member     = local.analyst_member
}
