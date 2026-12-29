locals {
  tags = {
    Project   = "pathflow"
    Step      = "07-aws-eks"
    ManagedBy = "terraform"
  }

  vpc_cidr = "10.42.0.0/16"
  azs      = slice(data.aws_availability_zones.available.names, 0, 2)

  # Defaults AWS lists for Kubernetes 1.36 on 2026-12-29.
  addon_versions = {
    vpc-cni                = "v1.23.3-eksbuild.2"
    kube-proxy             = "v1.36.0-eksbuild.71"
    coredns                = "v1.14.7-eksbuild.42"
    eks-pod-identity-agent = "v1.4.1-eksbuild.3"
    aws-efs-csi-driver     = "v4.0.1-eksbuild.1"
    metrics-server         = "v0.9.2-eksbuild.1"
  }
}

data "aws_availability_zones" "available" {
  state = "available"

  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

# Network: public subnets hold only the NAT gateway, nodes run in private ones.
module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "6.9.0"

  name = var.name
  cidr = local.vpc_cidr
  azs  = local.azs

  private_subnets = [for i in range(2) : cidrsubnet(local.vpc_cidr, 4, i)]
  public_subnets  = [for i in range(2) : cidrsubnet(local.vpc_cidr, 8, 48 + i)]

  enable_nat_gateway = true
  single_nat_gateway = true

  tags = local.tags
}

# Free gateway endpoint. Keeps S3 traffic (artifacts, ECR layers) off the NAT gateway.
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = module.vpc.vpc_id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = module.vpc.private_route_table_ids

  tags = { Name = "${var.name}-s3" }
}

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "21.31.0"

  name               = var.name
  kubernetes_version = var.kubernetes_version

  # Standard support only: never roll into paid extended support.
  upgrade_policy = { support_type = "STANDARD" }

  vpc_id     = module.vpc.vpc_id
  subnet_ids = module.vpc.private_subnets

  endpoint_private_access      = true
  endpoint_public_access       = true
  endpoint_public_access_cidrs = var.api_allowed_cidrs

  enable_cluster_creator_admin_permissions = true

  # EKS already envelope-encrypts secrets with an AWS-owned key. A customer key or
  # a control plane log group would outlive terraform destroy and keep billing.
  create_kms_key              = false
  encryption_config           = null
  enabled_log_types           = []
  create_cloudwatch_log_group = false

  # Workloads use Pod Identity, so no OIDC provider is needed.
  enable_irsa = false

  addons = {
    vpc-cni = {
      addon_version  = local.addon_versions["vpc-cni"]
      before_compute = true
    }
    eks-pod-identity-agent = {
      addon_version  = local.addon_versions["eks-pod-identity-agent"]
      before_compute = true
    }
    kube-proxy     = { addon_version = local.addon_versions["kube-proxy"] }
    coredns        = { addon_version = local.addon_versions["coredns"] }
    metrics-server = { addon_version = local.addon_versions["metrics-server"] }
    aws-efs-csi-driver = {
      addon_version = local.addon_versions["aws-efs-csi-driver"]
      pod_identity_association = [{
        role_arn        = aws_iam_role.pod["efs-csi"].arn
        service_account = "efs-csi-controller-sa"
      }]
    }
  }

  eks_managed_node_groups = {
    cpu = {
      ami_type       = "AL2023_x86_64_STANDARD"
      instance_types = [var.node_instance_type]

      min_size     = var.node_count
      max_size     = var.node_count
      desired_size = var.node_count

      block_device_mappings = {
        root = {
          device_name = "/dev/xvda"
          ebs = {
            volume_size           = var.node_disk_gb
            volume_type           = "gp3"
            encrypted             = true
            delete_on_termination = true
          }
        }
      }
    }
  }

  tags = local.tags
}

# IAM roles assumed by pods through EKS Pod Identity.
data "aws_iam_policy_document" "pod_trust" {
  statement {
    actions = ["sts:AssumeRole", "sts:TagSession"]

    principals {
      type        = "Service"
      identifiers = ["pods.eks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "pod" {
  for_each = toset(["efs-csi", "seed"])

  name               = "${var.name}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.pod_trust.json
}

resource "aws_iam_role_policy_attachment" "efs_csi" {
  role       = aws_iam_role.pod["efs-csi"].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonEFSCSIDriverPolicy"
}

# The seed job may read the staging bucket and nothing else.
data "aws_iam_policy_document" "seed" {
  statement {
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.staging.arn]
  }

  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.staging.arn}/seed/*"]
  }
}

resource "aws_iam_role_policy" "seed" {
  name   = "read-staging-bucket"
  role   = aws_iam_role.pod["seed"].id
  policy = data.aws_iam_policy_document.seed.json
}

resource "aws_eks_pod_identity_association" "seed" {
  cluster_name    = module.eks.cluster_name
  namespace       = var.namespace
  service_account = var.seed_service_account
  role_arn        = aws_iam_role.pod["seed"].arn
}

# Shared ReadWriteMany storage for slides and models.
resource "aws_efs_file_system" "shared" {
  creation_token  = var.name
  encrypted       = true
  throughput_mode = "elastic"

  tags = { Name = var.name }
}

resource "aws_security_group" "efs" {
  name_prefix = "${var.name}-efs-"
  description = "NFS from PathFlow nodes"
  vpc_id      = module.vpc.vpc_id

  tags = { Name = "${var.name}-efs" }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_vpc_security_group_ingress_rule" "efs_nodes" {
  security_group_id            = aws_security_group.efs.id
  description                  = "NFS from worker nodes"
  referenced_security_group_id = module.eks.node_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 2049
  to_port                      = 2049
}

resource "aws_efs_mount_target" "shared" {
  count = length(local.azs)

  file_system_id  = aws_efs_file_system.shared.id
  subnet_id       = module.vpc.private_subnets[count.index]
  security_groups = [aws_security_group.efs.id]
}

# Private staging bucket for model weights and the demo slide. Everything in it is
# a copy of local files, so teardown may empty it.
resource "aws_s3_bucket" "staging" {
  bucket        = "${var.name}-staging-${var.account_id}-${var.region}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "staging" {
  bucket = aws_s3_bucket.staging.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "staging" {
  bucket = aws_s3_bucket.staging.id

  rule {
    id     = "drop-unfinished-uploads"
    status = "Enabled"

    filter {}

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_ecr_repository" "app" {
  for_each = toset(["backend", "frontend"])

  name                 = "${var.name}/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }
}
