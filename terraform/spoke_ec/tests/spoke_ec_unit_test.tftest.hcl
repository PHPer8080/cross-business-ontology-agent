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
    condition     = google_bigquery_dataset.main.dataset_id == "kurashi_works_ec"
    error_message = "EC dataset ID must be kurashi_works_ec."
  }

  assert {
    condition     = google_bigquery_dataset.main.location == "us-central1"
    error_message = "EC dataset location must be us-central1."
  }

  assert {
    condition     = google_bigquery_dataset.main.delete_contents_on_destroy == false
    error_message = "EC dataset must not delete contents on destroy."
  }

  assert {
    condition     = google_bigquery_dataset.main.default_table_expiration_ms == null
    error_message = "EC dataset must not set default_table_expiration_ms."
  }

  assert {
    condition     = google_bigquery_dataset.main.default_partition_expiration_ms == null
    error_message = "EC dataset must not set default_partition_expiration_ms."
  }

  assert {
    condition     = length(google_bigquery_table.main) == 9
    error_message = "Expected 9 BigQuery tables for EC spoke."
  }

  assert {
    condition = alltrue([
      for tbl in values(google_bigquery_table.main) :
      tbl.deletion_protection == true
    ])
    error_message = "All EC BigQuery tables must enable deletion_protection."
  }

  assert {
    condition = {
      for id, tbl in google_bigquery_table.main :
      id => {
        type  = tbl.time_partitioning[0].type
        field = tbl.time_partitioning[0].field
      }
      if length(tbl.time_partitioning) > 0
      } == {
      fact_order         = { type = "MONTH", field = "order_date" }
      fact_order_line    = { type = "MONTH", field = "order_date" }
      fact_shipment_line = { type = "MONTH", field = "shipment_date" }
    }
    error_message = "EC BigQuery MONTH partitioning mismatch."
  }

  assert {
    condition = {
      for id, tbl in google_bigquery_table.main :
      id => tbl.clustering
      if tbl.clustering != null
      } == {
      fact_order         = tolist(["account_sk"])
      fact_order_line    = tolist(["order_id"])
      fact_shipment_line = tolist(["product_sk", "order_id"])
    }
    error_message = "EC BigQuery clustering mismatch."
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

run "ec_invalid_region" {
  command = plan

  variables {
    region = "us-east1"
  }

  expect_failures = [
    var.region,
  ]
}
