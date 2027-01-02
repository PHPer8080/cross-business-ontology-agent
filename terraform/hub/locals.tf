locals {
  apis = toset([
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
  ])

  business_data_agent_dir   = "${path.root}/../../data_agents/definitions/business"
  business_data_agent_files = fileset(local.business_data_agent_dir, "*.json")
  business_data_agents = {
    for file in local.business_data_agent_files :
    trimsuffix(file, ".json") => jsondecode(file("${local.business_data_agent_dir}/${file}"))
  }

  iam_roles = {
    analyst_project = toset([
      "roles/aiplatform.expressUser",
      "roles/bigquery.jobUser",
      "roles/mcp.toolUser",
      "roles/modelarmor.user",
      "roles/serviceusage.serviceUsageConsumer",
    ])
    analyst_agent_registry_viewer = "roles/agentregistry.viewer"
    analyst_data_agent_user       = "roles/geminidataanalytics.dataAgentUser"
    analyst_analytics_logs_editor = "roles/bigquery.dataEditor"
    analyst_impersonator          = "roles/iam.serviceAccountTokenCreator"
  }

  # Makefile の ANALYST_SERVICE_ACCOUNT_ID と一致させる。
  analyst_service_account_id = "kurashi-works-analyst"
  analyst_member             = "serviceAccount:${google_service_account.analyst.email}"
}
