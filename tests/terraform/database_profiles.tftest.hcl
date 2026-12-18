mock_provider "aws" {}
mock_provider "helm" {}
mock_provider "kubernetes" {}
mock_provider "tls" {}

override_module {
  target  = module.vpc
  outputs = { private_subnets = ["subnet-12345678"], vpc_id = "vpc-12345678" }
}
override_module {
  target  = module.eks
  outputs = { cluster_name = "test", node_security_group_id = "sg-12345678" }
}
override_module { target = module.irsa_efs_csi }
override_module { target = module.aws_load_balancer_controller_irsa }
override_data {
  target = data.aws_availability_zones.available
  values = { names = ["us-east-1a", "us-east-1b", "us-east-1c"] }
}

variables {
  ingress_class    = "nginx"
  gpu_enabled      = false
  image_repository = "example.com/fortiaigate-v803"
  database_profile = "fortinet"
}

run "fresh_0075" {
  command = plan
  variables { image_tag = "V8.0.3-build0075" }

  assert {
    condition = (
      length(kubernetes_storage_class.efs_postgresql) == 0 &&
      yamldecode(local.fortinet_database_values[1]).postgresql.primary.persistence.storageClass == "efs-sc" &&
      yamldecode(local.fortinet_database_values[1]).postgresql.primary.containerSecurityContext.runAsUser == 1001 &&
      yamldecode(local.fortinet_database_values[1]).postgresql.primary.podSecurityContext.fsGroup == 1001 &&
      alltrue([for name in ["postgresql", "redis"] :
        yamldecode(local.fortinet_database_values[1])[name].image.tag == "V8.0.3-build0075-amd64"
      ])
    )
    error_message = "Interim databases require the 0075 images and EFS identity 1001."
  }
}

run "fresh_6238" {
  command = plan
  variables { image_tag = "V8.0.3-build6238" }

  assert {
    condition = (
      length(kubernetes_storage_class.efs_postgresql) == 1 &&
      yamldecode(local.fortinet_database_values[1]).postgresql.primary.persistence.storageClass == "efs-postgresql-sc" &&
      yamldecode(local.fortinet_database_values[1]).postgresql.primary.containerSecurityContext.runAsUser == 70 &&
      yamldecode(local.fortinet_database_values[1]).postgresql.image.tag == "V8.0.3-build6238-amd64"
    )
    error_message = "Build 6238 requires the original PostgreSQL storage class and UID 70."
  }
}
