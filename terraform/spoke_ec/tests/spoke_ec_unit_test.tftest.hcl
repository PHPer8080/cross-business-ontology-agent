mock_provider "google" {}

variables {
  ec_project_id  = "example-ec-project"
  hub_project_id = "example-hub-project"
  region         = "us-central1"
}

run "ec_defaults" {
  command = plan

  assert {
    condition     = length(module.project_apis.enabled_services) == 3
    error_message = "Expected 3 enabled APIs in the EC spoke project."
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
    condition     = length(google_bigquery_table_iam_member.analyst_data_viewer) == 9
    error_message = "Expected 9 table IAM grants for EC spoke."
  }

  assert {
    condition = toset(keys(google_bigquery_table_iam_member.analyst_data_viewer)) == toset([
      "bridge_account_merge",
      "dim_account",
      "dim_coupon",
      "dim_date",
      "dim_product",
      "fact_order",
      "fact_order_line",
      "fact_return",
      "fact_shipment_line",
    ])
    error_message = "EC table IAM keys do not match the 9 expected DDL tables."
  }

  assert {
    condition     = google_dataplex_glossary_iam_member.analyst_catalog_viewer.glossary_id == "kurashi-works-ec"
    error_message = "EC glossary ID mismatch."
  }

  assert {
    condition     = google_dataplex_glossary_iam_member.analyst_catalog_viewer.role == "roles/dataplex.catalogViewer"
    error_message = "EC glossary role must be roles/dataplex.catalogViewer."
  }

  assert {
    condition     = google_dataplex_entry_group_iam_member.analyst_content_user.entry_group_id == "kurashi-works-ec-spoke"
    error_message = "EC Context Set Entry Group ID mismatch."
  }

  assert {
    condition     = google_dataplex_entry_group_iam_member.analyst_content_user.role == "roles/dataplex.contentUser"
    error_message = "EC Context Set Entry Group role must be roles/dataplex.contentUser."
  }
}

run "ec_same_as_hub_project" {
  command = plan

  variables {
    ec_project_id = "example-hub-project"
  }

  expect_failures = [
    var.ec_project_id,
  ]
}

run "ec_invalid_project_id" {
  command = plan

  variables {
    ec_project_id = "BAD"
  }

  expect_failures = [
    var.ec_project_id,
  ]
}
