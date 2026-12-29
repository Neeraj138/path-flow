# Step 6 · Operations and recovery

## Live run · 29 December 2026

A single Compose CPU worker with concurrency one processed the public CMU slide. Both tests used Clinical Mode, omitted backend and cap, and received ONNX FP32 jobs. All four results had identical scores and 91 selected, analyzed and eligible tiles. Times below are wall clock on this host.

| Case | HTTP | Attempts | Final state | Final attempt processing | Model load |
|---|---|---:|---|---:|---:|
| CHAOS-KILL-01 | 202 | 2 | COMPLETED | 41.351 s | 8.665 s |
| CHAOS-BURST-01 | 202 | 1 | COMPLETED | 30.296 s | 2.094 µs |
| CHAOS-BURST-02 | 202 | 1 | COMPLETED | 30.361 s | 2.284 µs |
| CHAOS-BURST-03 | 202 | 1 | COMPLETED | 28.443 s | 2.836 µs |

**A · Hard kill.** Job `20ccd2f5-7c23-4d0b-a6cd-ba5a6b5c7a08` took 47.75 s from submission through observed completion, including the kill and restart. The script polled the persisted job through the API. It killed the container after INFERRING committed. That stage includes model loading, so this test cannot distinguish a kill during loading from a kill during a forward pass.

```text
UTC           Attempt  Event
13:21:31.989     1     QUEUED
13:21:32.145     1     QC
13:21:32.592     1     TILING
13:21:33.197     1     INFERRING
                       docker compose kill worker
                       docker compose up -d worker
13:21:37.814     2     QC
13:21:38.229     2     TILING
13:21:38.798     2     INFERRING
13:22:19.147     2     AGGREGATING
13:22:19.173     2     COMPLETED
```

**Recovery fix.** The original late-acknowledgement and worker-loss rejection settings handle child loss, but a dead Celery parent cannot reject the message. Redis visibility was six hours. We identified that gap before running the test. We retained the long visibility period for large slides and added a worker-ready reconciliation pass. It probes PostgreSQL advisory locks for interrupted processing states, releases each probe, then republishes unlocked jobs. Execution checks the lock and terminal state again. Each stage commits the job snapshot and append-only event together. Redelivery is at least once. A later delivery of a completed job is a no-op. An interruption before QC, while a task is reserved but still marked QUEUED, relies on broker redelivery. Startup reconciliation requires a worker to start.

**B · Simultaneous admission.** Three clients synchronized on a barrier. All received distinct IDs in 0.018 s. The warm worker processed 03, 01 and 02 sequentially. All completed in 89.89 s including queueing and polling. No worker OOM kill or unexpected restart was recorded. PostgreSQL logs contained no deadlock detection. This measures concurrent submissions and serialized inference, not three parallel encoders.

### Reproduce on an idle local stack

The test deliberately kills the Compose worker. Use an isolated project with no unrelated submissions. It leaves four jobs in the database and checks changes relative to the initial metrics.

```sh
PATHFLOW_DEV_MODE=false docker compose up -d --build
# Wait until the pathflow scrape target is up at localhost:9090/targets
.venv/bin/python scripts/chaos_test.py
```

The script needs Python requests, the demo fixture and Docker Compose access. It fails on unexpected events, timeouts, wrong coverage or mismatched metrics.

## Operations

- [API metrics](http://localhost:8000/metrics) expose process-local HTTP counters and latency histograms by normalized route, method and status. Identifiers and raw paths stay out of labels. PathFlow emits JSON application events with job ID, attempt and stage on transitions. Framework startup logs remain separate. Use `docker compose logs --no-log-prefix api worker` to follow the same UUID across processes.
- Domain series use read-only, repeatable-read PostgreSQL snapshots with a two-second statement timeout. They aggregate states, terminal stage sums/counts, cache-hit audit events and four warning types without transferring tile arrays. For multiple API replicas, deduplicate these shared series with max, not sum. Large histories may warrant materialized rollups.
- [Prometheus](http://localhost:9090) scrapes every 5 s. Both the exporter and Prometheus reported four completions, zero active jobs, three warm loads, four fold warnings, zero partial scans and four observations for each of five stages. An API restart retained the job and cache counts. HTTP counters reset with the API.
- [Grafana](http://localhost:3000) opens PathFlow Operations with eight panels and an anonymous local Viewer. The browser showed four completions and three cache hits. The datasource uses the internal Prometheus service. Both monitoring ports bind to loopback. Do not expose this anonymous setup publicly.

## Kubernetes

[The chart](../charts/pathflow) deploys the API, Nginx frontend, ClusterIP services, CPU worker and CPU utilization HPA. Set backendImage and frontendImage to images in your registry. Provide a Secret named pathflow-connections with DATABASE_URL (postgresql+psycopg) and REDIS_URL. An optional separate Modal Secret supplies token variables to workers. Provide shared PVCs pathflow-slides (samples and writable uploads) and pathflow-models (prepopulated .cache/phikon-v2 and artifacts/models). Workers mount these read-only. The HPA needs a metrics API.

```sh
helm lint charts/pathflow
helm template review charts/pathflow
helm template review charts/pathflow --set ingress.enabled=true,gpuWorker.enabled=true
python scripts/check_manifests.py
```

Ingress routes /api to FastAPI and / to the frontend. Set the host, class, TLS and controller upload limits before use. The optional GPU template requests one NVIDIA GPU, selects GPU nodes and tolerates the GPU taint. It uses a dedicated gpu queue and requires a compatible image and explicit task routing. The existing modal_gpu backend still invokes Modal remotely. The chart does not install a cluster GPU runtime or the local monitoring stack.

Helm 3.18.6 lint passed. Both renderings passed YAML and cross-reference checks with six default and eight opt-in resources. No live Kubernetes rollout was performed.

## CI and the model release boundary

[GitHub Actions](../.github/workflows/ci.yml) runs CPU-independent unit checks, a clean frontend dependency install and production build, both Docker builds, Compose configuration and Helm validation on push and pull request. Local validation passed four Python tests, npm ci and build, both image builds, Nginx configuration, promtool, actionlint and both Helm variants. Hosted Actions have not been run here.

For a model release, trigger a separate artifact pipeline when the model digest, processor, ONNX graph or export code changes. Stage the candidate under artifacts/models/phikon_v2.onnx, the trusted FP32 reference under .cache/phikon-v2 and the checksum-verified CMU fixture under data/samples. Require the following command to exit zero before publishing or changing the model PVC.

```sh
python scripts/validate_onnx.py
```

The gate compares the fixed 64 rectangles at batches 1 and 4, checks finite FP32 outputs of shape [64, 1024], minimum cosine similarity of 0.9999 and maximum absolute error of 0.001. Archive outputs/onnx_parity/report.json with artifact digests and block promotion on failure. This model-dependent gate is documented separately from the lightweight push workflow. FP16 needs independent acceptance criteria.
