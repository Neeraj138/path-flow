#!/usr/bin/env bash
# Install pinned AWS CLI, Terraform, kubectl and Helm under .tools/ (Linux x86_64).
# No sudo and no changes outside the repository. Safe to re-run.
#
#   scripts/setup_cloud_tools.sh
#   export PATH="$PWD/.tools/bin:$PATH"
#
# Every download must match the SHA-256 pinned below before it is unpacked or run.
# To upgrade a tool, change its version and hash together, using the vendor's
# published checksum. AWS publishes a PGP signature instead: the pinned hash is of
# an archive verified against AWS CLI Team key
# FB5D B77F D5C1 18B8 0511 ADA8 A631 0ACC 4672 475C.
set -euo pipefail

AWS_VERSION=2.44.9
AWS_SHA256=a3284927f97774184de34af867452165dcd6382fdfce8a01fb9759acfbad08b7
TERRAFORM_VERSION=1.17.3
TERRAFORM_SHA256=c020da3e2b9e6ab1484119034bfe4233aa2b1669fc10e2455edded020ccd0510
KUBECTL_VERSION=1.36.8
KUBECTL_SHA256=ce77dd448bc306a1dee7b5913fa805b2dd1d6039340b8032b17be1b1c0c79f4d
HELM_VERSION=3.22.2
HELM_SHA256=ceb5ab7ba9f8e973a79c23fe68b5932dbf4f943cb2de0679aaf54e68794a9ffd

die() { echo "error: $*" >&2; exit 1; }

[[ "$(uname -s)-$(uname -m)" == Linux-x86_64 ]] || die "these binaries are Linux x86_64 only"
for cmd in curl sha256sum unzip tar install; do
  command -v "$cmd" >/dev/null || die "$cmd is required"
done

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tools="$root/.tools"
bin="$tools/bin"
cache="$tools/downloads"
mkdir -p "$bin" "$cache"
work="$(mktemp -d "$tools/unpack.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT

matches() { echo "$2  $1" | sha256sum --check --status 2>/dev/null; }

# fetch NAME URL SHA256: leaves a verified file at $cache/NAME
fetch() {
  local name=$1 url=$2 sha=$3 dest="$cache/$1"
  if [[ -f "$dest" ]] && matches "$dest" "$sha"; then
    echo "cached    $name"
    return
  fi
  echo "download  $name"
  curl --proto '=https' --tlsv1.2 -fSL --retry 3 --no-progress-meter -o "$dest.part" "$url"
  if ! matches "$dest.part" "$sha"; then
    rm -f -- "$dest.part"
    die "checksum mismatch for $name, nothing was installed from it"
  fi
  mv -f -- "$dest.part" "$dest"
  echo "verified  $name"
}

aws_zip="awscli-$AWS_VERSION.zip"
terraform_zip="terraform-$TERRAFORM_VERSION.zip"
kubectl_bin="kubectl-$KUBECTL_VERSION"
helm_tgz="helm-$HELM_VERSION.tar.gz"

fetch "$aws_zip" "https://awscli.amazonaws.com/awscli-exe-linux-x86_64-$AWS_VERSION.zip" "$AWS_SHA256"
fetch "$terraform_zip" "https://releases.hashicorp.com/terraform/$TERRAFORM_VERSION/terraform_${TERRAFORM_VERSION}_linux_amd64.zip" "$TERRAFORM_SHA256"
fetch "$kubectl_bin" "https://dl.k8s.io/release/v$KUBECTL_VERSION/bin/linux/amd64/kubectl" "$KUBECTL_SHA256"
fetch "$helm_tgz" "https://get.helm.sh/helm-v$HELM_VERSION-linux-amd64.tar.gz" "$HELM_SHA256"

mkdir "$work/aws" "$work/terraform" "$work/helm"

unzip -q "$cache/$aws_zip" -d "$work/aws"
"$work/aws/aws/install" --install-dir "$tools/aws-cli" --bin-dir "$bin" --update >/dev/null

unzip -q "$cache/$terraform_zip" -d "$work/terraform"
install -m 0755 "$work/terraform/terraform" "$bin/terraform"

install -m 0755 "$cache/$kubectl_bin" "$bin/kubectl"

tar -xzf "$cache/$helm_tgz" -C "$work/helm"
install -m 0755 "$work/helm/linux-amd64/helm" "$bin/helm"

# check NAME EXPECTED ACTUAL
check() {
  [[ "$3" == "$2" ]] || die "$1: expected $2, got '$3'"
  printf '%-10s %s\n' "$1" "$3"
}

echo
aws_out="$("$bin/aws" --version)"
aws_out="${aws_out#aws-cli/}"
check aws "$AWS_VERSION" "${aws_out%% *}"
terraform_out="$(CHECKPOINT_DISABLE=1 "$bin/terraform" version)"
terraform_out="${terraform_out%%$'\n'*}"
check terraform "v$TERRAFORM_VERSION" "${terraform_out#Terraform }"
kubectl_out="$("$bin/kubectl" version --client)"
kubectl_out="${kubectl_out%%$'\n'*}"
check kubectl "v$KUBECTL_VERSION" "${kubectl_out#Client Version: }"
check helm "v$HELM_VERSION" "$("$bin/helm" version --template '{{.Version}}')"

echo
echo "Add to this shell:  export PATH=\"$bin:\$PATH\""
