output "cluster_name" {
  value = module.eks.cluster_name
}

output "vpc_id" {
  value = module.vpc.vpc_id
}

output "efs_id" {
  # Pods cannot mount until the mount targets exist.
  value      = aws_efs_file_system.shared.id
  depends_on = [aws_efs_mount_target.shared]
}

output "staging_bucket" {
  value = aws_s3_bucket.staging.id
}

output "ecr_urls" {
  value = { for k, repo in aws_ecr_repository.app : k => repo.repository_url }
}

output "namespace" {
  value = var.namespace
}

output "seed_service_account" {
  value = var.seed_service_account
}
