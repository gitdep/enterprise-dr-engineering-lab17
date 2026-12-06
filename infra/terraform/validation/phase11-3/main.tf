module "region_hosts" {
  source = "../../modules/region-host-bootstrap"

  project_id  = "dr-production-2"
  environment = "nonprod"

  bootstrap = {
    admin_user = "dr-bootstrap"
    # Validation-only placeholder. Replace with a real public key only in a protected, target-specific provisioning root.
    ssh_authorized_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHZhbGlkYXRpb24tb25seS1ub3QtYS1yZWFsLWtleQ phase11-3-validation-only"
  }

  hosts = var.hosts
}
