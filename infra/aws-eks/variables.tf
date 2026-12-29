variable "account_id" {
  description = "AWS account this configuration may touch. Any other account is refused."
  type        = string
}

variable "profile" {
  description = "AWS CLI profile."
  type        = string
  default     = "pathflow"
}

variable "region" {
  type    = string
  default = "ap-south-1"
}

variable "name" {
  description = "Prefix for every resource, and the cluster name."
  type        = string
  default     = "pathflow"
}

variable "kubernetes_version" {
  type    = string
  default = "1.36"
}

variable "api_allowed_cidrs" {
  description = "Networks allowed to reach the public Kubernetes API endpoint. eks_deploy.sh passes your current IP."
  type        = list(string)

  validation {
    condition     = length(var.api_allowed_cidrs) > 0 && !contains(var.api_allowed_cidrs, "0.0.0.0/0")
    error_message = "List specific networks. The Kubernetes API must not be open to the internet."
  }
}

variable "node_instance_type" {
  type    = string
  default = "t3.large"
}

variable "node_count" {
  type    = number
  default = 2
}

variable "node_disk_gb" {
  type    = number
  default = 40
}

variable "namespace" {
  description = "Kubernetes namespace of the Helm release. The seed role is bound to it."
  type        = string
  default     = "pathflow"
}

variable "seed_service_account" {
  description = "Service account of the artifact seed job. Must match the Helm values."
  type        = string
  default     = "pathflow-seed"
}
