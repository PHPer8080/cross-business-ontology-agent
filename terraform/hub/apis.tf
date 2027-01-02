module "project_apis" {
  source = "../modules/project_apis"

  project_id = var.hub_project_id
  services   = local.apis
}
