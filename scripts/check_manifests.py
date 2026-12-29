"""Check the default, opt-in and AWS Helm resources and their cross-references."""
import json
from pathlib import Path
import subprocess

import yaml


def render(optional):
    cmd = ["helm", "template", "test", "charts/pathflow"]
    if optional:
        cmd.extend(["--set", "gpuWorker.enabled=true,ingress.enabled=true"])
    docs = list(yaml.safe_load_all(subprocess.check_output(cmd)))
    objects = {(d["kind"], d["metadata"]["name"]): d["spec"] for d in docs}
    assert len(objects) == len(docs) == (8 if optional else 6)
    for (kind, name), spec in objects.items():
        if kind == "Service":
            deployment = objects["Deployment", name]["template"]
            assert spec["selector"] == deployment["metadata"]["labels"]
            assert spec["ports"][0]["targetPort"] == deployment["spec"]["containers"][0]["ports"][0]["name"]
        if kind == "HorizontalPodAutoscaler":
            assert ("Deployment", spec["scaleTargetRef"]["name"]) in objects
    api = objects["Deployment", "test-pathflow-api"]["template"]["spec"]["containers"][0]
    env = {e["name"]: e for e in api["env"]}
    assert env["PATHFLOW_DEV_MODE"]["value"] == "false"
    assert env["PATHFLOW_DEFAULT_BACKEND"]["value"] == "onnx_cpu"
    for key in ("DATABASE_URL", "REDIS_URL"):
        assert "secretKeyRef" in env[key]["valueFrom"]
    if optional:
        gpu = objects["Deployment", "test-pathflow-worker-gpu"]["template"]["spec"]
        for limit in ("requests", "limits"):
            assert gpu["containers"][0]["resources"][limit]["nvidia.com/gpu"] == 1
        for path in objects["Ingress", "test-pathflow"]["rules"][0]["http"]["paths"]:
            assert ("Service", path["backend"]["service"]["name"]) in objects
    print("PASS", len(docs), "rendered resources")


def render_aws():
    chart = Path("charts/pathflow")
    docs = list(yaml.safe_load_all(subprocess.check_output([
        "helm", "template", "test", str(chart), "-f", str(chart / "values-aws.yaml"),
        "--set-string", "storage.efs.fileSystemId=fs-0123,seed.bucket=bucket,seed.region=ap-south-1"])))
    objects = {(d["kind"], d["metadata"]["name"]): d for d in docs}
    assert len(objects) == len(docs) == 15
    assert not [k for k in objects if k[0] in ("Ingress", "Secret")]
    claims = {name for kind, name in objects if kind == "PersistentVolumeClaim"}
    classes = {name for kind, name in objects if kind == "StorageClass"}
    for claim in claims:
        spec = objects["PersistentVolumeClaim", claim]["spec"]
        assert spec["accessModes"] == ["ReadWriteMany"] and spec["storageClassName"] in classes
    for (kind, name), doc in objects.items():
        if kind == "Service":
            assert doc["spec"]["type"] == "ClusterIP"
            pod = objects["Deployment", name]["spec"]["template"]
            assert doc["spec"]["selector"] == pod["metadata"]["labels"]
            assert doc["spec"]["ports"][0]["targetPort"] == pod["spec"]["containers"][0]["ports"][0]["name"]
        if kind in ("Deployment", "Job"):
            pod = doc["spec"]["template"]["spec"]
            volumes = {v["name"] for v in pod.get("volumes", [])}
            for volume in pod.get("volumes", []):
                if "persistentVolumeClaim" in volume:
                    assert volume["persistentVolumeClaim"]["claimName"] in claims
            for container in pod["containers"] + pod.get("initContainers", []):
                assert {m["name"] for m in container.get("volumeMounts", [])} <= volumes
    api = objects["Deployment", "test-pathflow-api"]["spec"]["template"]["spec"]["containers"][0]
    env = {e["name"]: e.get("value") for e in api["env"]}
    assert env["PATHFLOW_DEV_MODE"] == "false" and env["PATHFLOW_DEFAULT_BACKEND"] == "onnx_cpu"
    worker = objects["Deployment", "test-pathflow-worker-cpu"]["spec"]["template"]["spec"]
    assert [c["name"] for c in worker["initContainers"]] == ["wait-for-artifacts"]
    job = objects["Job", "test-pathflow-seed-1"]["spec"]["template"]["spec"]
    assert ("ServiceAccount", job["serviceAccountName"]) in objects
    print("PASS", len(docs), "rendered AWS resources")


if __name__ == "__main__":
    render(False)
    render(True)
    render_aws()
    for path in Path("deploy/observability").rglob("*.yml"):
        yaml.safe_load(path.read_text())
    json.loads(Path("deploy/observability/dashboards/operations.json").read_text())
