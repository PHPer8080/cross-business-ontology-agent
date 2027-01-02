resource "google_bigquery_dataset_iam_member" "analyst_metadata_viewer" {
  project    = var.moving_project_id
  dataset_id = google_bigquery_dataset.main.dataset_id
  role       = local.iam_roles.bigquery_dataset
  member     = local.analyst_member

  depends_on = [module.project_apis]
}

resource "google_bigquery_table_iam_member" "analyst_data_viewer" {
  for_each = google_bigquery_table.main

  project    = var.moving_project_id
  dataset_id = google_bigquery_dataset.main.dataset_id
  table_id   = each.key
  role       = local.iam_roles.bigquery_table
  member     = local.analyst_member

  depends_on = [module.project_apis]
}

resource "google_dataplex_glossary_iam_member" "analyst_catalog_viewer" {
  project     = var.moving_project_id
  location    = var.region
  glossary_id = local.glossary_id
  role        = local.iam_roles.dataplex_glossary
  member      = local.analyst_member

  depends_on = [module.project_apis]
}

resource "google_dataplex_entry_group_iam_member" "analyst_content_user" {
  project        = var.moving_project_id
  location       = var.region
  entry_group_id = local.context_set_entry_group_id
  role           = local.iam_roles.dataplex_entry_group
  member         = local.analyst_member

  depends_on = [module.project_apis]
}
