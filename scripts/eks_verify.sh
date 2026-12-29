#!/usr/bin/env bash
# Check the EKS deployment and run one full slide in Clinical Mode.
# Evidence goes to outputs/eks/<UTC time>/ (git-ignored, it names the account).
source "$(dirname "${BASH_SOURCE[0]}")/eks_env.sh"

check_identity
use_cluster
ns="$(tf output -raw namespace)"
app="$release-pathflow"
out="$root/outputs/eks/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$out"
k() { kubectl -n "$ns" "$@"; }

pids=()
trap 'for p in "${pids[@]}"; do kill "$p" 2>/dev/null || true; done' EXIT

step "Rollout"
for name in postgres redis api frontend worker-cpu; do
  k rollout status "deployment/$app-$name" --timeout=5m
done

step "Exposure"
[[ -z "$(k get services -o jsonpath='{.items[?(@.spec.type!="ClusterIP")].metadata.name}')" ]] ||
  die "a Service is not ClusterIP"
[[ -z "$(k get ingress -o name)" ]] || die "an Ingress exists"
[[ -z "$(kubectl get nodes -o jsonpath='{.items[*].status.addresses[?(@.type=="ExternalIP")].address}')" ]] ||
  die "a node has a public IP"
echo "ClusterIP Services only, no Ingress, no public node addresses"

step "Port-forward"
forward() { # NAME LOCAL_PORT REMOTE_PORT PATH
  k port-forward --address 127.0.0.1 "service/$app-$1" "$2:$3" >"$out/port-forward-$1.log" 2>&1 &
  pids+=("$!")
  curl -fsS --retry 20 --retry-delay 1 --retry-all-errors --max-time 10 -o /dev/null "http://127.0.0.1:$2$4" ||
    die "$1 is not reachable, see $out/port-forward-$1.log"
}
forward api 18000 8000 /health
forward frontend 18080 80 /
curl -fsS http://127.0.0.1:18080/api/config | tee "$out/config.json"
echo
grep -q '"dev_mode":false' "$out/config.json" || die "Clinical Mode is not active"

step "Full slide in Clinical Mode"
# t3.large has one physical core, so allow far longer than the local test.
"$root/.venv/bin/python" "$root/scripts/verify_stack.py" --mode clinical \
  --url http://127.0.0.1:18000 --timeout 1200 | tee "$out/clinical.txt"

step "Deep Zoom through the frontend"
curl -fsS http://127.0.0.1:18000/api/jobs >"$out/jobs.json"
"$root/.venv/bin/python" - "$out/jobs.json" <<'PY' | tee "$out/deepzoom.txt"
import io, json, sys
import xml.etree.ElementTree as ET
import requests
from PIL import Image

job = max(json.load(open(sys.argv[1])), key=lambda j: j["created_at"])
base = f"http://127.0.0.1:18080/api/jobs/{job['id']}/slide"
dzi = requests.get(base + ".dzi", timeout=30)
size = ET.fromstring(dzi.content)[0].attrib
assert dzi.status_code == 200 and (size["Width"], size["Height"]) == ("2220", "2967")
print("GET .dzi", dzi.status_code, f"{size['Width']}x{size['Height']}")
tile = requests.get(base + "_files/12/3_4.jpeg", timeout=30)
assert tile.status_code == 200 and tile.headers["content-type"] == "image/jpeg"
with Image.open(io.BytesIO(tile.content)) as im:
    assert im.format == "JPEG" and im.size == (256, 256)
    im.verify()
print("GET 12/3_4.jpeg", tile.status_code, "256x256", len(tile.content), "bytes")
PY

step "Evidence"
curl -fsS http://127.0.0.1:18000/metrics >"$out/metrics.txt"
kubectl get nodes -o wide >"$out/nodes.txt"
k get deployments,pods,services,pvc,hpa,jobs -o wide >"$out/resources.txt"
k top pods >"$out/top.txt" 2>&1 || true
k logs "deployment/$app-worker-cpu" -c worker-cpu >"$out/worker.log"
k logs -l "app=$app-seed" --tail=-1 >"$out/seed.log"
helm -n "$ns" history "$release" >"$out/helm.txt"
aws eks describe-cluster --name "$(tf output -raw cluster_name)" \
  --query 'cluster.{name:name,version:version,status:status,created:createdAt}' >"$out/cluster.json"
ls "$out"
printf '\nPASS. Billing continues until scripts/eks_teardown.sh --approved completes.\n'
