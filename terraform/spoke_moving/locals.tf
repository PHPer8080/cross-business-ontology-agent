locals {
  apis = toset([
    "bigquery.googleapis.com",
    "dataplex.googleapis.com",
    "serviceusage.googleapis.com",
  ])

  analyst_member             = "serviceAccount:${var.analyst_service_account_id}@${var.hub_project_id}.iam.gserviceaccount.com"
  dataset_id                 = "kurashi_works_moving"
  glossary_id                = "kurashi-works-moving"
  context_set_entry_group_id = "kurashi-works-moving-spoke"

  iam_roles = {
    bigquery_dataset     = "roles/bigquery.metadataViewer"
    bigquery_table       = "roles/bigquery.dataViewer"
    dataplex_glossary    = "roles/dataplex.catalogViewer"
    dataplex_entry_group = "roles/dataplex.contentUser"
  }

  ddl_path = "${path.root}/../../bigquery/table/definitions/moving/kurashi_works_moving.sql"
  tables = toset([
    for match in regexall("(?m)^CREATE TABLE `[^`]+\\.(\\w+)`", file(local.ddl_path)) :
    match[0]
  ])
}
