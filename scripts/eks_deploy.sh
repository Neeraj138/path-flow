#!/usr/bin/env bash
# Deploy PathFlow to a temporary EKS cluster.
#
#   scripts/eks_deploy.sh plan              Free. Writes and summarises a saved Terraform plan.
#   scripts/eks_deploy.sh apply --approved  STARTS BILLING. Applies exactly that plan, then runs app.
#   scripts/eks_deploy.sh app               Images, artifacts and Helm release only. Safe to repeat.
#
# Billing continues until scripts/eks_teardown.sh finishes.
source "$(dirname "${BASH_SOURCE[0]}")/eks_env.sh"

models=(.cache/phikon-v2/{config.json,preprocessor_config.json,model.safetensors}
        artifacts/models/{phikon_v2.onnx,phikon_v2.json})
slide=samples/CMU-1-Small-Region.svs
work="$(mktemp -d "$root/.tools/deploy.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT

make_plan() {
  local cidr
  cidr="$(my_cidr)"
  tf init -input=false -no-color >/dev/null
  tf validate -no-color
  tf plan -input=false -no-color -var "api_allowed_cidrs=[\"$cidr\"]" -out="$plan" >"$work/plan.txt" ||
    { tail -40 "$work/plan.txt" >&2; die "terraform plan failed"; }
  grep '^Plan:' "$work/plan.txt" || grep '^No changes' "$work/plan.txt"
  echo "Saved. Review with: terraform -chdir=infra/aws-eks show pathflow.tfplan"
}

# Everything that can fail locally runs before any AWS resource exists.
prepare() {
  step "Local images and artifacts"
  docker info >/dev/null 2>&1 || die "Docker is not running"
  local f
  for f in "${models[@]}" "data/$slide"; do [[ -f "$root/$f" ]] || die "missing $f"; done
  docker build -q --platform linux/amd64 -t pathflow-backend:eks "$root" >/dev/null
  docker build -q --platform linux/amd64 -t pathflow-frontend:eks "$root/frontend" >/dev/null
  # Paths match the layout of the seed job's two volumes.
  { (cd "$root" && sha256sum "${models[@]}") | sed 's#  #  models/#'
    (cd "$root/data" && sha256sum "$slide") | sed 's#  #  slides/#'
  } >"$work/SHA256SUMS"
  cat "$work/SHA256SUMS"
}

apply_plan() {
  [[ -f "$plan" ]] || die "no saved plan, run: $0 plan"
  tf show -json "$plan" | python3 -I -c '
import json, sys
allowed = json.load(sys.stdin)["variables"]["api_allowed_cidrs"]["value"]
sys.exit(0 if sys.argv[1] in allowed else "error: your public IP changed since the plan, run plan again")
' "$(my_cidr)"
  step "Terraform apply (billing starts)"
  tf apply -input=false -no-color "$plan"
  rm -f -- "$plan"
}

# Tag by image content, so a tag never changes meaning.
image_ref() {
  local id
  id="$(docker image inspect --format '{{.Id}}' "pathflow-$1:eks")"
  id="${id#sha256:}"
  echo "$(tf output -json ecr_urls | python3 -I -c 'import json,sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"):${id:0:12}"
}

push_images() {
  local name ref host
  # Keep the registry token out of ~/.docker/config.json.
  host="$(docker context inspect --format '{{.Endpoints.docker.Host}}')"
  mkdir "$work/docker"
  for name in backend frontend; do
    ref="$(image_ref "$name")"
    if aws ecr describe-images --repository-name "pathflow/$name" --image-ids "imageTag=${ref##*:}" >/dev/null 2>&1; then
      echo "present   $name:${ref##*:}"
      continue
    fi
    docker tag "pathflow-$name:eks" "$ref"
    aws ecr get-login-password |
      DOCKER_CONFIG="$work/docker" DOCKER_HOST="$host" docker login --username AWS --password-stdin "${ref%%/*}" >/dev/null 2>&1
    DOCKER_CONFIG="$work/docker" DOCKER_HOST="$host" docker push -q "$ref" >/dev/null
    echo "pushed    $name:${ref##*:}"
  done
}

upload_artifacts() {
  local dest dir
  dest="s3://$(tf output -raw staging_bucket)/seed"
  for dir in .cache/phikon-v2 artifacts/models; do
    local include=() f
    for f in "${models[@]}"; do [[ "$f" == "$dir"/* ]] && include+=(--include "${f##*/}"); done
    aws s3 sync "$root/$dir" "$dest/models/$dir" --exclude '*' "${include[@]}" --only-show-errors
  done
  aws s3 cp "$root/data/$slide" "$dest/slides/$slide" --only-show-errors
  aws s3 cp "$work/SHA256SUMS" "$dest/SHA256SUMS" --only-show-errors
  echo "uploaded  artifacts"
}

deploy_app() {
  local ns db password images artifacts
  ns="$(tf output -raw namespace)"
  db="$release-pathflow"

  step "Push images and upload artifacts"
  push_images & images=$!
  upload_artifacts & artifacts=$!
  wait "$images" || die "image push failed"
  wait "$artifacts" || die "artifact upload failed"

  step "Helm release"
  use_cluster
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
  if ! kubectl -n "$ns" get secret pathflow-connections >/dev/null 2>&1; then
    # Random, stored only in the cluster, and never passed as a command argument.
    password="$(python3 -I -c 'import secrets; print(secrets.token_hex(24))')"
    kubectl -n "$ns" create secret generic pathflow-connections --from-env-file=<(printf '%s\n' \
      "POSTGRES_PASSWORD=$password" \
      "DATABASE_URL=postgresql+psycopg://pathflow:$password@$db-postgres/pathflow" \
      "REDIS_URL=redis://$db-redis:6379/0")
  fi
  helm upgrade --install "$release" "$root/charts/pathflow" --namespace "$ns" \
    --values "$root/charts/pathflow/values-aws.yaml" \
    --set-string "backendImage=$(image_ref backend)" \
    --set-string "frontendImage=$(image_ref frontend)" \
    --set-string "storage.efs.fileSystemId=$(tf output -raw efs_id)" \
    --set-string "seed.bucket=$(tf output -raw staging_bucket)" \
    --set-string "seed.region=$AWS_REGION" \
    --set-string "seed.serviceAccount=$(tf output -raw seed_service_account)" \
    --wait --wait-for-jobs --timeout 20m
  kubectl -n "$ns" get pods -o wide
  printf '\nNext: scripts/eks_verify.sh, then scripts/eks_teardown.sh --approved\n'
}

case "${1:-} ${2:-}" in
  "plan ") check_identity; make_plan ;;
  "apply --approved") check_identity; prepare; apply_plan; deploy_app ;;
  "apply ") die "apply creates billed AWS resources. Get approval, then run: $0 apply --approved" ;;
  "app ") check_identity; prepare; deploy_app ;;
  *) sed -n '2,9s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
