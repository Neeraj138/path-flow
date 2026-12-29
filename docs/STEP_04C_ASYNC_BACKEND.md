# Step 4C — Dockerized async backend

Run `mkdir -p data/uploads`, then `docker compose up -d --build` from the project root. Wait for [health](http://localhost:8000/health) to return 200, then run `.venv/bin/python scripts/verify_stack.py`. A fresh worker gives a cold first measurement. Repeated runs can have two cache hits. Verification creates persistent jobs and a small intentionally corrupt upload.

The [Compose stack](../docker-compose.yml) binds the API to localhost. Postgres and Redis are internal. The worker mounts the Step 1 cache and Step 4A models read-only and loads each CPU backend once per process. Only the worker receives optional Modal environment credentials. Selecting modal_gpu sends PNG tiles to the private deployed service and incurs cloud usage. Use public test slides and synthetic metadata with this unauthenticated local development API.

## HTTP contract

POST /api/jobs accepts JSON such as `{"slide_path":"samples/CMU-1-Small-Region.svs","backend":"onnx_cpu","max_tiles":64}`. The path is relative to /data. For multipart submissions, supply file, optional backend and max_tiles fields, and optional patient_metadata as a JSON string. JSON requests use a nested metadata object. The response is HTTP 202 with job_id. Use GET /api/jobs or GET /api/jobs/{job_id} for results and job_events. The tiles_payload field contains dimensions and tiles in level-0 pixels. The score is an untrained demo output.

OpenSeadragon can use /api/jobs/{job_id}/slide.dzi. JPEG tiles are served under /api/jobs/{job_id}/slide_files/{level}/{col}_{row}.jpeg with private caching for one hour.

## Verification on 2026-12-29

The [HTTP test](../scripts/verify_stack.py) passed against localhost. Both ONNX jobs reproduced all 64 Step 3 rectangles, normalized attention and a score of 0.6557513354.

| Worker measurement | Cold | Warm |
|---|---:|---:|
| Model load or lookup | 8.271483 s | 0.000003747 s |
| Embedding | 20.092 s | 22.860 s |
| Total processing | 29.063 s | 23.553 s |

The second job recorded a cache hit. Total worker time fell by 5.510 s. Timings exclude queue wait and HTTP polling. A single pair of runs cannot establish steady-state throughput.

Job `9b98cb21-0128-4e7d-9963-d0bd48402908`, attempt 1, UTC

| Time | Event |
|---|---|
| 11:00:57.317 | QUEUED |
| 11:00:57.444 | QC |
| 11:00:57.732 | TILING |
| 11:00:58.127 | INFERRING |
| 11:01:26.496 | AGGREGATING |
| 11:01:26.515 | COMPLETED |

Health returned 200 for both dependencies. Deep Zoom returned a 2,220 × 2,967 descriptor and a valid 256 × 256 JPEG. The corrupt upload reached FAILED after QC. The same worker handled a subsequent missing file. Invalid tile coordinates and a path traversal request were rejected.
