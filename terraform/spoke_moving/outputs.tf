output "context_set_entry_group_id" {
  description = "Dataplex Entry Group ID for the moving Context Set"
  value       = google_dataplex_entry_group_iam_member.analyst_content_user.entry_group_id
}

output "dataset_id" {
  description = "BigQuery dataset ID for the moving spoke"
  value       = google_bigquery_dataset_iam_member.analyst_metadata_viewer.dataset_id
}

output "glossary_id" {
  description = "Dataplex glossary ID for the moving spoke"
  value       = google_dataplex_glossary_iam_member.analyst_catalog_viewer.glossary_id
}

output "granted_tables" {
  description = "Sorted list of moving BigQuery table IDs granted roles/bigquery.dataViewer"
  value       = sort(keys(google_bigquery_table_iam_member.analyst_data_viewer))
}
