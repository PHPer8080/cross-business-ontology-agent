locals {
  apis = toset([
    "bigquery.googleapis.com",
    "dataplex.googleapis.com",
    "serviceusage.googleapis.com",
  ])

  # Makefile の ANALYST_SERVICE_ACCOUNT_ID と一致させる。
  analyst_service_account_id = "kurashi-works-analyst"
  analyst_member             = "serviceAccount:${local.analyst_service_account_id}@${var.hub_project_id}.iam.gserviceaccount.com"
  glossary_id                = "kurashi-works-moving"
  context_set_entry_group_id = "kurashi-works-moving-spoke"

  iam_roles = {
    bigquery_dataset     = "roles/bigquery.metadataViewer"
    bigquery_table       = "roles/bigquery.dataViewer"
    dataplex_glossary    = "roles/dataplex.catalogViewer"
    dataplex_entry_group = "roles/dataplex.contentUser"
  }

  schema_dir          = "${path.module}/schemas"
  dataset_meta        = jsondecode(file("${local.schema_dir}/_dataset.json"))
  dataset_id          = local.dataset_meta.dataset_id
  dataset_description = local.dataset_meta.description
  tables              = local.dataset_meta.tables
  schema_files = toset([
    for f in fileset(local.schema_dir, "*.json") :
    trimsuffix(f, ".json") if f != "_dataset.json"
  ])
}
