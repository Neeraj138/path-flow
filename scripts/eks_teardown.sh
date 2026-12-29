#!/usr/bin/env bash
# Destroy the EKS environment, then ask AWS whether anything billable is left.
#
#   scripts/eks_teardown.sh --approved   Deletes the cluster and all data in it.
#   scripts/eks_teardown.sh --check      Only looks for leftovers.
source "$(dirname "${BASH_SOURCE[0]}")/eks_env.sh"

name=pathflow
found=0

# leftover LABEL COMMAND...: any output counts as a leftover. A failed query is an error.
leftover() {
  local label=$1 result
  shift
  result="$("$@")" || die "could not check $label"
  if [[ -n "$result" && "$result" != None ]]; then
    printf 'LEFT      %-16s %s\n' "$label" "$(tr '\n\t' '  ' <<<"$result")"
    found=1
  else
    printf 'gone      %s\n' "$label"
  fi
}

check_leftovers() {
  step "Leftovers in $AWS_REGION"
  local tag="Name=tag:Project,Values=$name"
  leftover "EKS cluster" aws eks list-clusters --query "clusters[?@=='$name']" --output text
  leftover "EC2 instances" aws ec2 describe-instances --filters "$tag" \
    Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text
  leftover "EBS volumes" aws ec2 describe-volumes --filters "$tag" --query 'Volumes[].VolumeId' --output text
  leftover "NAT gateways" aws ec2 describe-nat-gateways --filter "$tag" \
    Name=state,Values=pending,available,deleting --query 'NatGateways[].NatGatewayId' --output text
  leftover "Elastic IPs" aws ec2 describe-addresses --filters "$tag" --query 'Addresses[].AllocationId' --output text
  leftover "VPC" aws ec2 describe-vpcs --filters "$tag" --query 'Vpcs[].VpcId' --output text
  leftover "EFS" aws efs describe-file-systems --query "FileSystems[?CreationToken=='$name'].FileSystemId" --output text
  leftover "ECR" aws ecr describe-repositories --query "repositories[?starts_with(repositoryName, '$name/')].repositoryName" --output text
  leftover "S3" aws s3api list-buckets --query "Buckets[?starts_with(Name, '$name-staging-')].Name" --output text
  leftover "Log groups" aws logs describe-log-groups --log-group-name-prefix "/aws/eks/$name/" --query 'logGroups[].logGroupName' --output text
  [[ ! -f "$infra/terraform.tfstate" ]] || leftover "Terraform state" tf state list
  [[ "$found" == 0 ]] || die "resources remain and may still be billed"
  echo "Nothing left. Billing data can lag by a day, so check Cost Explorer tomorrow."
}

case "${1:-}" in
  --check) check_identity; check_leftovers; exit ;;
  --approved) check_identity ;;
  *) sed -n '2,5s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac

[[ -f "$infra/terraform.tfstate" ]] || die "no Terraform state here. Use --check to look for resources."

step "Helm release"
# Best effort. Kubernetes creates no billed resources of its own here (no load balancers
# or EBS volumes), so an unreachable cluster must not block the destroy.
if use_cluster 2>/dev/null && ns="$(tf output -raw namespace)" && kubectl get namespace "$ns" --request-timeout=10s >/dev/null 2>&1; then
  helm -n "$ns" uninstall "$release" --wait --timeout 5m || echo "warning: helm uninstall failed, continuing"
  kubectl delete namespace "$ns" --timeout=3m || echo "warning: namespace not deleted, continuing"
else
  echo "cluster not reachable, continuing"
fi

step "Terraform destroy"
tf destroy -input=false -no-color -auto-approve -var "api_allowed_cidrs=[\"$(my_cidr)\"]"
rm -f -- "$KUBECONFIG" "$plan"
check_leftovers
