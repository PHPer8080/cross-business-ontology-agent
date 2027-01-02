resource "google_bigquery_dataset_iam_member" "analyst_metadata_viewer" {
  project    = var.ec_project_id
  dataset_id = local.dataset_id
  role       = local.iam_roles.bigquery_dataset
  member     = local.analyst_member

  lifecycle {
    precondition {
      condition     = length(local.tables) == 9
      error_message = "Expected exactly 9 tables in bigquery/table/definitions/ec/kurashi_works_ec.sql."
    }
  }

  depends_on = [module.project_apis]
}

resource "google_bigquery_table_iam_member" "analyst_data_viewer" {
  for_each = local.tables

  project    = var.ec_project_id
  dataset_id = local.dataset_id
  table_id   = each.value
  role       = local.iam_roles.bigquery_table
  member     = local.analyst_member

  depends_on = [module.project_apis]
}

resource "google_dataplex_glossary_iam_member" "analyst_catalog_viewer" {
  project     = var.ec_project_id
  location    = var.region
  glossary_id = local.glossary_id
  role        = local.iam_roles.dataplex_glossary
  member      = local.analyst_member

  depends_on = [module.project_apis]
}

resource "google_dataplex_entry_group_iam_member" "analyst_content_user" {
  project        = var.ec_project_id
  location       = var.region
  entry_group_id = local.context_set_entry_group_id
  role           = local.iam_roles.dataplex_entry_group
  member         = local.analyst_member

  depends_on = [module.project_apis]
}
