module "project_apis" {
  source = "../modules/project_apis"

  project_id = var.moving_project_id
  services   = local.apis
}
