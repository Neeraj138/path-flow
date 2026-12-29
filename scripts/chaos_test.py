"""Destructive local Compose integration test. Run only on an idle, disposable stack."""
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import requests

ROOT = Path(__file__).resolve().parents[1]
API = "http://localhost:8000"
STAGES = ["QUEUED", "QC", "TILING", "INFERRING", "AGGREGATING", "COMPLETED"]


def get(path):
    response = requests.get(API + path, timeout=10)
    response.raise_for_status()
    return response


def compose(*args):
    subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True, timeout=120)


def submit(case, barrier=None):
    if barrier:
        barrier.wait(timeout=10)
    response = requests.post(API + "/api/jobs", json={
        "slide_path": "samples/CMU-1-Small-Region.svs", "patient_metadata": {"case_id": case}
    }, timeout=15)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    print(case, "202", job_id, flush=True)
    return job_id


def wait(job_id, target="COMPLETED", timeout=360):
    start = time.monotonic()
    previous = None
    while time.monotonic() - start < timeout:
        job = get("/api/jobs/" + job_id).json()
        state = job["status"], job["attempt"]
        if previous != state:
            print(job_id, *state, flush=True)
            previous = state
        if job["status"] == target:
            return job
        assert job["status"] not in ("FAILED", "QC_REJECTED", "COMPLETED"), state
        time.sleep(.3 if target == "INFERRING" else 1)
    raise TimeoutError(job_id)


def verify(job, attempt):
    payload = job["tiles_payload"]
    assert job["attempt"] == attempt and job["backend"] == "onnx_cpu" and job["max_tiles"] is None
    assert payload["coverage_complete"] and job["tile_count"] == len(payload["tiles"]) == 91
    assert payload["selected_tiles"] == payload["total_candidate_tiles"] == 91
    events = job["job_events"]
    expected = [(attempt, s) for s in STAGES[1:]] if attempt == 2 else []
    expected = [(1, s) for s in (STAGES[:4] if attempt == 2 else STAGES)] + expected
    assert [(e["attempt"], e["status"]) for e in events] == expected, events
    assert [e["id"] for e in events] == sorted({e["id"] for e in events})
    assert [e["created_at"] for e in events] == sorted(e["created_at"] for e in events)
    print(job["patient_metadata"]["case_id"], "91/91", job["timings"], "audit", expected, flush=True)


def snapshot():
    return {k: float(v) for k, v in re.findall(r'^(pathflow_\S+) (\S+)$', get("/metrics").text, re.M)}


def prom(expr):
    r = requests.get("http://localhost:9090/api/v1/query", params={"query": expr}, timeout=10)
    r.raise_for_status()
    return [float(row["value"][1]) for row in r.json()["data"]["result"]]


def main():
    assert get("/api/config").json() == dict(dev_mode=False, default_backend="onnx_cpu",
                                            allow_partial_scans=False)
    before = snapshot()
    active = [f'pathflow_jobs{{status="{s}"}}' for s in STAGES[:-1]]
    assert not any(before[k] for k in active), "Use an idle test stack"
    assert prom('up{job="pathflow"}') == [1]
    start = time.monotonic()
    killed = submit("CHAOS-KILL-01")
    wait(killed, "INFERRING")
    try:
        compose("kill", "worker")
    finally:
        compose("up", "-d", "worker")
    recovered = wait(killed)
    verify(recovered, 2)
    print(f"PASS A after {time.monotonic()-start:.2f}s", flush=True)

    start = time.monotonic()
    barrier = Barrier(3)
    with ThreadPoolExecutor(3) as pool:
        ids = list(pool.map(lambda i: submit(f"CHAOS-BURST-{i:02}", barrier), range(1, 4)))
        assert len(set(ids)) == 3
        print("Accepted in", round(time.monotonic()-start, 3), "s", flush=True)
        jobs = list(pool.map(wait, ids))
    for job in jobs:
        verify(job, 1)
        assert job["risk_score"] == recovered["risk_score"]
    print(f"PASS B after {time.monotonic()-start:.2f}s", flush=True)
    after = snapshot()
    keys = {'pathflow_jobs{status="COMPLETED"}': 4, 'pathflow_cache_hits': 3,
            'pathflow_qc_warnings{type="folded_tissue"}': 4,
            'pathflow_qc_warnings{type="partial_scan"}': 0}
    keys.update({f'pathflow_stage_seconds_count{{stage="{s}_s"}}': 4
                 for s in ("qc", "tiling", "model_load", "embedding", "aggregation")})
    assert not any(after[k] for k in active)
    for key, delta in keys.items():
        assert after[key] - before[key] == delta, (key, before[key], after[key])
    for _ in range(20):
        if all(prom(k) == [after[k]] for k in keys):
            print("PASS metrics and Prometheus", {k: after[k] for k in keys})
            return
        time.sleep(1)
    raise AssertionError("Prometheus snapshot did not converge")


if __name__ == "__main__":
    main()
