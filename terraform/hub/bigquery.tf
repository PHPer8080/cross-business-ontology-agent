resource "google_bigquery_dataset" "analytics_logs" {
  project                    = var.hub_project_id
  dataset_id                 = var.analytics_dataset_id
  location                   = var.region
  description                = "ADK エージェントの行動ログ"
  delete_contents_on_destroy = false

  # 既存のデフォルト access エントリとの競合を避ける。
  lifecycle {
    ignore_changes = [access]
  }

  depends_on = [module.project_apis]
}
