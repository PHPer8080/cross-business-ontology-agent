locals {
  apis = toset([
    "bigquery.googleapis.com",
    "dataplex.googleapis.com",
    "serviceusage.googleapis.com",
  ])

  analyst_member             = "serviceAccount:${var.analyst_service_account_id}@${var.hub_project_id}.iam.gserviceaccount.com"
  dataset_id                 = "kurashi_works_ec"
  glossary_id                = "kurashi-works-ec"
  context_set_entry_group_id = "kurashi-works-ec-spoke"

  iam_roles = {
    bigquery_dataset     = "roles/bigquery.metadataViewer"
    bigquery_table       = "roles/bigquery.dataViewer"
    dataplex_glossary    = "roles/dataplex.catalogViewer"
    dataplex_entry_group = "roles/dataplex.contentUser"
  }

  ddl_path = "${path.root}/../../bigquery/table/definitions/ec/kurashi_works_ec.sql"
  tables = toset([
    for match in regexall("(?m)^CREATE TABLE `[^`]+\\.(\\w+)`", file(local.ddl_path)) :
    match[0]
  ])
}
