mock_provider "google" {}

variables {
  hub_project_id    = "example-hub-project"
  moving_project_id = "example-moving-project"
  region            = "us-central1"
}

run "moving_defaults" {
  command = plan

  assert {
    condition     = length(module.project_apis.enabled_services) == 3
    error_message = "Expected 3 enabled APIs in the moving spoke project."
  }

  assert {
    condition     = google_bigquery_dataset_iam_member.analyst_metadata_viewer.role == "roles/bigquery.metadataViewer"
    error_message = "Dataset role must be roles/bigquery.metadataViewer."
  }

  assert {
    condition     = google_bigquery_dataset_iam_member.analyst_metadata_viewer.member == "serviceAccount:kurashi-works-analyst@example-hub-project.iam.gserviceaccount.com"
    error_message = "Dataset IAM member must match deterministic analyst SA email."
  }

  assert {
    condition     = length(google_bigquery_table_iam_member.analyst_data_viewer) == 10
    error_message = "Expected 10 table IAM grants for moving spoke."
  }

  assert {
    condition = toset(keys(google_bigquery_table_iam_member.analyst_data_viewer)) == toset([
      "bridge_household_member",
      "dim_branch",
      "dim_date",
      "dim_household",
      "dim_member",
      "dim_plan",
      "dim_worker",
      "fact_assignment",
      "fact_contract",
      "fact_quote",
    ])
    error_message = "Moving table IAM keys do not match the 10 expected DDL tables."
  }

  assert {
    condition     = google_dataplex_glossary_iam_member.analyst_catalog_viewer.glossary_id == "kurashi-works-moving"
    error_message = "Moving glossary ID mismatch."
  }

  assert {
    condition     = google_dataplex_glossary_iam_member.analyst_catalog_viewer.role == "roles/dataplex.catalogViewer"
    error_message = "Moving glossary role must be roles/dataplex.catalogViewer."
  }

  assert {
    condition     = google_dataplex_entry_group_iam_member.analyst_content_user.entry_group_id == "kurashi-works-moving-spoke"
    error_message = "Moving Context Set Entry Group ID mismatch."
  }

  assert {
    condition     = google_dataplex_entry_group_iam_member.analyst_content_user.role == "roles/dataplex.contentUser"
    error_message = "Moving Context Set Entry Group role must be roles/dataplex.contentUser."
  }
}

run "moving_same_as_hub_project" {
  command = plan

  variables {
    moving_project_id = "example-hub-project"
  }

  expect_failures = [
    var.moving_project_id,
  ]
}

run "moving_invalid_project_id" {
  command = plan

  variables {
    moving_project_id = "BAD"
  }

  expect_failures = [
    var.moving_project_id,
  ]
}
