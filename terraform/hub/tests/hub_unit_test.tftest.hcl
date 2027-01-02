mock_provider "google" {}

variables {
  analyst_impersonators          = []
  enable_analytics_log_table_iam = false
  hub_project_id                 = "example-hub-project"
  region                         = "us-central1"
}

run "hub_defaults" {
  command = plan

  assert {
    condition     = length(module.project_apis.enabled_services) == 11
    error_message = "Expected 11 enabled APIs in the hub project."
  }

  assert {
    condition = alltrue([
      for svc in module.project_apis.enabled_services :
      contains([
        "agentregistry.googleapis.com",
        "aiplatform.googleapis.com",
        "bigquery.googleapis.com",
        "cloudresourcemanager.googleapis.com",
        "dataplex.googleapis.com",
        "geminidataanalytics.googleapis.com",
        "iam.googleapis.com",
        "iamcredentials.googleapis.com",
        "modelarmor.googleapis.com",
        "serviceusage.googleapis.com",
        "storage.googleapis.com",
      ], svc)
    ])
    error_message = "Hub enabled APIs do not match the expected set."
  }

  assert {
    condition     = google_service_account.analyst.account_id == "kurashi-works-analyst"
    error_message = "Analyst service account ID must default to kurashi-works-analyst."
  }

  assert {
    condition     = length(google_service_account_iam_member.analyst_token_creator) == 0
    error_message = "No impersonators should be granted by default."
  }

  assert {
    condition = toset(keys(google_project_iam_member.analyst_project_roles)) == toset([
      "roles/aiplatform.expressUser",
      "roles/bigquery.jobUser",
      "roles/mcp.toolUser",
      "roles/modelarmor.user",
      "roles/serviceusage.serviceUsageConsumer",
    ])
    error_message = "Analyst project IAM roles do not match the expected 5 roles."
  }

  assert {
    condition     = google_project_iam_member.analyst_agent_registry_viewer.role == "roles/agentregistry.viewer"
    error_message = "Expected conditional roles/agentregistry.viewer binding."
  }

  assert {
    condition     = google_project_iam_member.analyst_agent_registry_viewer.condition[0].expression == "!(resource.type in ['agentregistry.googleapis.com/Skill', 'agentregistry.googleapis.com/SkillRevision'])"
    error_message = "Conditional Agent Registry viewer expression must exclude Skill and SkillRevision."
  }

  assert {
    condition     = google_model_armor_template.main.template_id == "kurashi-works-analysis"
    error_message = "Model Armor template ID must match default."
  }

  assert {
    condition     = length(google_model_armor_template.main.filter_config[0].rai_settings[0].rai_filters) == 4
    error_message = "Expected 4 RAI filters in Model Armor template."
  }

  assert {
    condition     = google_model_armor_template.main.filter_config[0].pi_and_jailbreak_filter_settings[0].filter_enforcement == "ENABLED"
    error_message = "PI and jailbreak filter must be ENABLED."
  }

  assert {
    condition     = google_model_armor_template.main.filter_config[0].malicious_uri_filter_settings[0].filter_enforcement == "ENABLED"
    error_message = "Malicious URI filter must be ENABLED."
  }

  assert {
    condition     = google_model_armor_template.main.filter_config[0].sdp_settings[0].basic_config[0].filter_enforcement == "ENABLED"
    error_message = "SDP basic filter must be ENABLED."
  }

  assert {
    condition     = google_model_armor_template.main.template_metadata[0].enforcement_type == "INSPECT_AND_BLOCK"
    error_message = "Model Armor enforcement_type must be INSPECT_AND_BLOCK."
  }

  assert {
    condition     = google_model_armor_template.main.template_metadata[0].log_sanitize_operations == true
    error_message = "Model Armor log_sanitize_operations must be true."
  }

  assert {
    condition     = google_model_armor_template.main.template_metadata[0].log_template_operations == true
    error_message = "Model Armor log_template_operations must be true."
  }

  assert {
    condition     = google_model_armor_template.main.template_metadata[0].ignore_partial_invocation_failures == false
    error_message = "Model Armor ignore_partial_invocation_failures must be false."
  }

  assert {
    condition = toset(keys(google_agent_registry_service.data_agent)) == toset([
      "kurashi-works-analysis",
      "kurashi-works-ec",
      "kurashi-works-moving",
    ])
    error_message = "Expected exactly the 3 business Data Agent Registry services."
  }

  assert {
    condition = alltrue([
      for id, svc in google_agent_registry_service.data_agent :
      svc.location == "global" &&
      svc.display_name == id &&
      svc.agent_spec[0].type == "NO_SPEC" &&
      svc.interfaces[0].protocol_binding == "HTTP_JSON" &&
      svc.interfaces[0].url == "https://geminidataanalytics.googleapis.com/v1/projects/example-hub-project/locations/global/dataAgents/${id}"
    ])
    error_message = "Agent Registry service spec or interface URL does not match contract."
  }

  assert {
    condition = toset(keys(google_gemini_data_analytics_data_agent_iam_member.analyst_user)) == toset([
      "kurashi-works-analysis",
      "kurashi-works-ec",
      "kurashi-works-moving",
    ])
    error_message = "Expected Data Agent IAM grants for exactly the 3 business Data Agents."
  }

  assert {
    condition     = google_bigquery_dataset.analytics_logs.delete_contents_on_destroy == false
    error_message = "Analytics logs dataset must not delete contents on destroy."
  }

  assert {
    condition     = length(google_bigquery_table_iam_member.analyst_analytics_logs_editor) == 0
    error_message = "Analytics log table IAM must be disabled by default."
  }
}

run "hub_optional_grants" {
  command = plan

  variables {
    analyst_impersonators          = ["user:deployer@example.com"]
    enable_analytics_log_table_iam = true
  }

  assert {
    condition     = length(google_service_account_iam_member.analyst_token_creator) == 1
    error_message = "Expected 1 impersonator IAM member."
  }

  assert {
    condition     = google_service_account_iam_member.analyst_token_creator["user:deployer@example.com"].role == "roles/iam.serviceAccountTokenCreator"
    error_message = "Impersonator role must be roles/iam.serviceAccountTokenCreator."
  }

  assert {
    condition     = length(google_bigquery_table_iam_member.analyst_analytics_logs_editor) == 1
    error_message = "Expected analytics log table IAM member when enabled."
  }

  assert {
    condition     = google_bigquery_table_iam_member.analyst_analytics_logs_editor[0].role == "roles/bigquery.dataEditor"
    error_message = "Analytics log table role must be roles/bigquery.dataEditor."
  }

  assert {
    condition     = google_bigquery_table_iam_member.analyst_analytics_logs_editor[0].table_id == "agent_events"
    error_message = "Analytics log table ID must default to agent_events."
  }
}

run "hub_invalid_project_id" {
  command = plan

  variables {
    hub_project_id = "INVALID_PROJECT"
  }

  expect_failures = [
    var.hub_project_id,
  ]
}

run "hub_invalid_impersonator" {
  command = plan

  variables {
    analyst_impersonators = ["deployer@example.com"]
  }

  expect_failures = [
    var.analyst_impersonators,
  ]
}
