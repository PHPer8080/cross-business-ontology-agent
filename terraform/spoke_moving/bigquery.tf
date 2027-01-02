resource "google_bigquery_dataset" "main" {
  project                    = var.moving_project_id
  dataset_id                 = local.dataset_id
  location                   = var.region
  description                = local.dataset_description
  delete_contents_on_destroy = false

  lifecycle {
    # 権限は google_bigquery_dataset_iam_member で個別に管理する。
    ignore_changes = [access]

    precondition {
      condition = (
        length(local.tables) == 10 &&
        local.schema_files == toset(keys(local.tables)) &&
        local.dataset_meta.location == var.region
      )
      error_message = "Expected 10 moving BigQuery table schemas matching schemas/_dataset.json in region us-central1."
    }
  }

  depends_on = [module.project_apis]
}

resource "google_bigquery_table" "main" {
  for_each = local.tables

  project             = var.moving_project_id
  dataset_id          = google_bigquery_dataset.main.dataset_id
  table_id            = each.key
  description         = each.value.description
  schema              = file("${local.schema_dir}/${each.key}.json")
  clustering          = each.value.clustering
  deletion_protection = var.table_deletion_protection

  dynamic "time_partitioning" {
    for_each = each.value.partition_field != null ? [each.value.partition_field] : []
    content {
      type  = "MONTH"
      field = time_partitioning.value
    }
  }
}
