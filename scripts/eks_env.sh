# Shared settings for the eks_*.sh scripts. Source it, do not run it.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
infra="$root/infra/aws-eks"
plan="$infra/pathflow.tfplan"
release=demo

export PATH="$root/.tools/bin:$PATH"
export AWS_PROFILE="${AWS_PROFILE:-pathflow}" AWS_REGION=ap-south-1 AWS_PAGER=""
export CHECKPOINT_DISABLE=1 TF_IN_AUTOMATION=1
export KUBECONFIG="$root/.tools/kubeconfig" # never touches ~/.kube/config

die() { echo "error: $*" >&2; exit 1; }
step() { printf '\n== %s\n' "$*"; }
tf() { terraform -chdir="$infra" "$@"; }

# Refuse the wrong account and the root user before doing anything.
check_identity() {
  [[ -f "$infra/terraform.tfvars" ]] || die "copy terraform.tfvars.example to terraform.tfvars in infra/aws-eks first"
  local want arn
  want="$(sed -nE 's/^account_id *= *"([0-9]{12})"$/\1/p' "$infra/terraform.tfvars")"
  [[ -n "$want" ]] || die "account_id is missing from terraform.tfvars"
  arn="$(aws sts get-caller-identity --query Arn --output text)" ||
    die "not signed in, run: aws login --profile $AWS_PROFILE"
  [[ "$arn" == arn:aws:*::"$want":* ]] || die "signed in to a different account than terraform.tfvars names"
  [[ "$arn" != *:root ]] || die "signed in as root, use an IAM user"
  echo "identity  ${arn##*:}"
}

# The Kubernetes API endpoint only accepts this address.
my_cidr() {
  local ip
  ip="$(curl -4fsS --max-time 10 https://checkip.amazonaws.com)" || die "could not determine the public IP"
  [[ "$ip" =~ ^[0-9]+(\.[0-9]+){3}$ ]] || die "unexpected public IP response"
  echo "$ip/32"
}

use_cluster() {
  aws eks update-kubeconfig --name "$(tf output -raw cluster_name)" --kubeconfig "$KUBECONFIG" >/dev/null
  chmod 600 "$KUBECONFIG"
}
