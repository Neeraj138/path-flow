# PathFlow

A digital pathology research workstation for inspecting whole-slide images, tracing how an analysis ran and measuring inference cost. Upload an Aperio slide, follow its progress, then inspect tissue regions and model attention in a synchronized Deep Zoom viewer.

> **Research demonstration only.** The attention head is deterministic and untrained. Its score is not a probability of disease. Attention and QC heuristics have no established diagnostic meaning. Clinical Mode enforces uncapped submissions and a fixed backend. It does not confer clinical validation, authentication or privacy compliance. Use public or de-identified samples.

![PathFlow workstation showing the CMU demo slide, attention overlay, overview map and quality checks for all 91 tiles](docs/screenshots/workstation.png)

## Run locally

With Docker Compose, Node 24, and the model and slide assets described below, run from the repository root.

```sh
docker compose up -d --build
cd frontend
npm ci
npm run dev
```

Open [PathFlow](http://localhost:5173), choose **New analysis → Load demo biopsy → Start analysis**, then inspect the completed case. [Grafana](http://localhost:3000) opens the operations dashboard. [Prometheus](http://localhost:9090), [health](http://localhost:8000/health) and [metrics](http://localhost:8000/metrics) are available locally.

<details>
<summary>Prepare assets on a fresh checkout</summary>

Use Python 3.12 and allow several GB for model files and dependencies. The worker runs offline with read-only model mounts. The backend image does not bundle weights.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-stack.txt onnx onnxscript requests
mkdir -p data/samples data/uploads
curl -fL https://openslide.cs.cmu.edu/download/openslide-testdata/Aperio/CMU-1-Small-Region.svs -o data/samples/CMU-1-Small-Region.svs
hf download owkin/phikon-v2 config.json preprocessor_config.json model.safetensors --local-dir .cache/phikon-v2
python scripts/export_onnx.py
```

The export creates artifacts/models/phikon_v2.onnx. Review the [model card](https://huggingface.co/owkin/phikon-v2) and [sample source](https://openslide.cs.cmu.edu/download/openslide-testdata/Aperio/) before reuse.

</details>

## Architecture

```mermaid
flowchart LR
  UI[React + OpenSeadragon] <-->|Jobs and Deep Zoom| API[FastAPI]
  API --> DB[(PostgreSQL jobs + audit)]
  API --> Q[Redis queue]
  Q --> W[Celery + OpenSlide QC and tiling]
  W --> E[Phikon-v2 CPU / ONNX / Modal L4]
  E --> H[Demo Attention-MIL]
  H --> DB
  W --> DB
  P[Prometheus] -->|Scrape| API
  G[Grafana] --> P
```

FastAPI accepts jobs without waiting for inference. Each worker caches its CPU model and reads tissue in bounded batches. Phikon-v2 produces a 1,024-dimensional embedding per tile. The demo head pools embeddings and returns normalized attention weights alongside a slide score. A single canvas maps level-0 rectangles to the viewer.

### On AWS

![PathFlow on AWS: a researcher reaches the frontend through the Amazon EKS API, pods run on private nodes in a VPC, images come from Amazon ECR, and model files move from Amazon S3 to shared Amazon EFS storage](docs/diagrams/aws-architecture.png)

This is the temporary environment used for the [EKS run](docs/STEP_07_AWS_EKS.md). It has no load balancer, so access is through kubectl port-forward. PostgreSQL and Redis run inside the cluster. The [diagram source](docs/diagrams/aws-architecture.excalidraw) opens in [Excalidraw](https://excalidraw.com).

## What the benchmarks changed

The first laptop result of 290.5 ms per tile projected to 24.2 minutes for 5,000 tiles, motivating the queue. The controlled [CPU comparison](docs/STEP_04A_ONNX_PARITY.md) and [L4 trials](docs/STEP_04B_MODAL_GPU.md) used the same 64 tissue tiles.

| Encoder | Batch | Measured ms/tile | Projected time for 5,000 tiles |
|---|---:|---:|---:|
| PyTorch CPU FP32 | 4 | 295.76 | 24.65 min |
| ONNX Runtime CPU FP32 | 4 | 273.89 | 22.82 min |
| Modal NVIDIA L4 FP16, warm round trip | 16 | 44.73 | 3.73 min |

ONNX improved steady-state throughput. Reusing a loaded worker cut measured model initialization from **8.27 s to 3.7 µs**. On the L4, CUDA took 2.613 ms/tile. At the benchmark rate of $0.000206/s, 13.064 projected GPU seconds cost **$0.0027 per 5,000 tiles** for forward passes alone. About 86% of RPC time fell outside the remote method, including network transport. Startup, idle allocation and other billing are excluded. The projections exclude tiling and pooling. FP16 preserved high cosine similarity but exceeded the FP32 absolute-error gate.

## What changed after pathologist review

- Case ID connects the tray, clinical context and search. Focus, tissue coverage, stain and possible folds appear beside the report.
- A permissive 10% tissue threshold and flush-aligned edge windows retain eligible margins. The sample now covers 91/91 candidate tiles. Historical partial scans remain labeled. A calibrated scale uses microns when metadata permits.
- Clinical Mode defaults to ONNX and rejects caps or backend changes server-side. Developer mode exposes benchmarking controls. Technical timings remain available in Audit trail.

```sh
PATHFLOW_DEV_MODE=true docker compose up -d
PATHFLOW_DEV_MODE=false docker compose up -d
```

## Recovery evidence

A hard worker kill during INFERRING recovered on attempt 2 in **47.75 s** end to end. Nine ordered events remained intact. Three concurrent submissions were accepted in **18 ms** and finished in **89.89 s** on one worker, each with 91 tiles and one attempt. Prometheus and Grafana recorded four completed jobs and three warm model loads.

![PathFlow Operations in Grafana during the recovery and burst tests, showing four completions, three warm loads, queue depth and request latency](docs/screenshots/grafana.png)

## Verified on AWS EKS

The Helm chart ran on a temporary EKS 1.36 cluster in Mumbai with two private t3.large nodes, shared EFS storage and no public endpoints for the app. In Clinical Mode it completed **91/91 tiles in 160.95 s** and returned the same score as the local runs. Embedding took 1.55 s per tile, about five times slower than the laptop, because a t3.large has one physical core.

The autoscaler added a second CPU worker at 89% load. Capped requests returned HTTP 400, and Deep Zoom metadata and tiles returned HTTP 200. The environment lasted about 31 minutes. Teardown destroyed all 71 resources and **left no clusters, NAT gateways, file systems, image repositories or buckets**. Nothing is running there now.

See [the EKS run, costs and teardown proof](docs/STEP_07_AWS_EKS.md), [operations and exact chaos results](docs/STEP_06_OPS_CHAOS.md), [Helm chart](charts/pathflow), [CI](.github/workflows/ci.yml), [architecture](docs/ARCHITECTURE.md), [clinical iteration](docs/STEP_05D_CLINICAL_ITERATION.md) and [mode settings](docs/STEP_05H_CLINICAL_MODE.md).
