"""HTTP integration checks for a fresh PathFlow worker. Defaults target Compose."""
import argparse
import io
import json
import math
from pathlib import Path
import time
import xml.etree.ElementTree as ET

from PIL import Image
import requests

ROOT = Path(__file__).resolve().parents[1]
URL = "http://localhost:8000"
TIMEOUT = 240
SAMPLE = "samples/CMU-1-Small-Region.svs"
STAGES = ["QUEUED", "QC", "TILING", "INFERRING", "AGGREGATING", "COMPLETED"]


def request(method, path, expected=200, **kwargs):
    r = requests.request(method, URL + path, timeout=15, **kwargs)
    if r.status_code != expected:
        raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:500]}")
    return r


def submit(**kwargs):
    job_id = request("POST", "/api/jobs", 202, **kwargs).json()["job_id"]
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        job = request("GET", f"/api/jobs/{job_id}").json()
        if job["status"] in ("COMPLETED", "FAILED", "QC_REJECTED"):
            return job
        time.sleep(.4)
    raise TimeoutError(job_id)


def verify_job(job, capped=True, backend="onnx_cpu"):
    assert job["status"] == "COMPLETED", job["error_message"]
    assert [e["status"] for e in job["job_events"]] == STAGES
    assert job["backend"] == backend and job["tile_count"] == (64 if capped else 91)
    assert job["max_tiles"] == (64 if capped else None)
    assert job["qc_result"]["status"] == "PASS_WITH_WARNINGS"
    assert ("partial_scan" in job["qc_result"]["warnings"]) == capped
    assert job["tiles_payload"]["coverage_complete"] == (not capped)
    assert job["slide_sha256"] == "ed92d5a9f2e86df67640d6f92ce3e231419ce127131697fbbce42ad5e002c8a7"
    if capped:
        assert math.isclose(job["risk_score"], .655751, abs_tol=1e-6)
    tiles = job["tiles_payload"]["tiles"]
    assert [[t[k] for k in ("x","y","width","height")] for t in tiles[:64]] == json.loads(
        (ROOT / "scripts/step03_tiles.json").read_text())
    assert math.isclose(sum(t["attention"] for t in tiles), 1)
    print(job["id"], job["status"], f"score={job['risk_score']:.10f}", job["timings"], flush=True)


def main():
    global URL, TIMEOUT
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["clinical", "dev"], help="Run only the requested mode checks")
    parser.add_argument("--url", default=URL, help="API base URL")
    parser.add_argument("--timeout", type=float, default=TIMEOUT, help="Seconds to wait for each job")
    args = parser.parse_args()
    mode, URL, TIMEOUT = args.mode, args.url.rstrip("/"), args.timeout
    health = request("GET", "/health", headers={"Origin": "http://localhost:5173"})
    assert health.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert health.json() == {"postgres": "ok", "redis": "ok"}
    print("GET /health 200", health.json(), flush=True)
    config = request("GET", "/api/config").json()
    print("GET /api/config", config, flush=True)
    dev = config["dev_mode"]
    default = config["default_backend"]
    assert config["allow_partial_scans"] is dev
    if mode:
        assert dev is (mode == "dev")
    if not dev:
        assert default == "onnx_cpu", "Clinical integration fixture expects the ONNX default"
        for override in [{"max_tiles": 64}, {"backend": "local_cpu"}]:
            for kwargs in ({"json": {"slide_path": SAMPLE, **override}},
                           {"files": {"file": ("test.svs", b"unused")}, "data": override}):
                detail = request("POST", "/api/jobs", 400, **kwargs).json()["detail"]
                if "max_tiles" in override:
                    assert detail == "Partial slide caps (max_tiles) are disabled in clinical mode."
                print("400", next(iter(kwargs)), detail, flush=True)
    options = {"slide_path": SAMPLE}
    backend = default
    if dev:
        backend = "local_cpu" if mode and default == "onnx_cpu" else "onnx_cpu"
        options.update(max_tiles=64, backend=backend)
    first = submit(json=options)
    verify_job(first, dev, backend)
    print("Verified", backend, first["tile_count"], "tiles, complete:", first["tiles_payload"]["coverage_complete"])
    if mode:
        print("PASS", mode)
        return
    second = submit(json=options)
    verify_job(second, dev, backend)
    assert second["job_events"][-2]["metadata"]["model_cache_hit"]
    assert second["timings"]["model_load_s"] < .05
    if first["job_events"][-2]["metadata"]["model_cache_hit"]:
        print("Worker was already warm on the first job")
    for e in first["job_events"]:
        print(e["created_at"], e["attempt"], e["status"], e["message"], e["metadata"])

    url = f"/api/jobs/{first['id']}/slide"
    dzi = request("GET", url + ".dzi")
    desc = ET.fromstring(dzi.content)
    assert desc.get("TileSize") == "254" and desc.get("Overlap") == "1"
    assert desc[0].get("Width") == "2220" and desc[0].get("Height") == "2967"
    jpeg = request("GET", url + "_files/12/3_4.jpeg")
    assert jpeg.headers["content-type"] == "image/jpeg" and "max-age" in jpeg.headers["cache-control"]
    with Image.open(io.BytesIO(jpeg.content)) as im:
        assert im.format == "JPEG" and im.size == (256, 256)
        im.verify()
    print("DZI 200 (2220x2967), JPEG 200 (256x256)", jpeg.headers["cache-control"])
    request("GET", url + "_files/99/0_0.jpeg", 404)
    request("POST", "/api/jobs", 422, json={"slide_path": "../outside.svs"})
    bad = submit(files={"file": ("fake.svs", b"PathFlow invalid slide", "application/octet-stream")})
    assert [e["status"] for e in bad["job_events"]] == ["QUEUED","QC","QC_REJECTED"]
    assert bad["error_message"] and bad["risk_score"] is None
    print("Corrupt multipart upload:", bad["status"], bad["error_message"])
    missing = submit(json={"slide_path": f"samples/{bad['id']}.svs"})
    assert missing["status"] == "FAILED" and "FileNotFound" in missing["error_message"]
    print("Worker processed subsequent missing file:", missing["status"])
    jobs = {j["id"]: j for j in request("GET", "/api/jobs").json()}
    assert jobs[first["id"]] == first and jobs[second["id"]] == second
    print("PASS")


if __name__ == "__main__":
    main()
