# Step 2 — PathFlow V1 architecture

The synchronous [Step 3 runner](../scripts/run_baseline.py) implements the processing path on one machine. Step 4C implements the API, database and queue. The viewer and durable outbox remain design proposals.

## Why decouple inference?

The [Step 1 benchmark](../STEP_01_CPU_BENCHMARK.md) measured 313.9, 290.5 and 308.8 ms per tile at batch sizes 1, 4 and 8 on a Ryzen 5 7640U. Batch 4 used 1.677 GB peak process RAM. At that rate, 5,000 tiles would take about **24.2 minutes**, extrapolated from 16 tiles. An HTTP client should be able to disconnect while the job runs. CPU workers can prepare slides independently of the available inference hardware.

## Job lifecycle

1. **FastAPI and Postgres.** Accept a slide reference and processing configuration. Persist the job, settings and initial audit event in Postgres. The worker hashes the slide during QC. Return HTTP 202 with a job ID. A durable outbox can retry publishing pending jobs after a broker outage.
2. **Redis and Celery.** Redis brokers job IDs. Postgres owns job state and audit history. Celery CPU workers open the referenced slide with OpenSlide, check readability, tissue coverage and focus, then extract tissue tiles. A failed QC check records the reason and stops before inference.
3. **Inference.** Preserve stable tile IDs and level-0 rectangles alongside ordered RGB tiles. Pass bounded batches to the selected encoder. Accumulate embeddings in tile order and aggregate the complete selected bag once per slide. Store results and overlays by job ID. Keep slide bytes and large artifacts in shared file or object storage, with references in Postgres.
4. **Results.** FastAPI exposes status, results, and image pyramid tiles for the viewer. Record transitions from queued through QC, tiling, embedding and aggregation to completed, QC rejected or failed. Record timestamps, attempt, backend, model and head versions, timings and artifact references. Retries should reuse the job ID and publish only one final result.

## Inference contract

| Component | Input | Output |
|---|---|---|
| Phikon-v2 encoder | Ordered 224 × 224 RGB tiles at 20× | FP32 CLS embeddings of shape [N, 1024] |
| Attention-MIL head | One slide's [N, 1024] embeddings | One score in [0, 1] and N nonnegative attention weights summing to 1 |

The Python [InferenceBackend](../src/pathflow/inference.py) protocol exposes `embed(images)`. **local_cpu** runs PyTorch FP32 in batches of four. **onnx_cpu** is the default ONNX Runtime adapter. **modal_gpu** explicitly selects remote GPU execution. Each adapter must preserve preprocessing, output dimension and tile order. Compare embeddings on identical inputs before switching providers. The same head runs after every backend.

**The deterministic Attention-MIL head is an untrained, non-clinical demo.** It standardizes each tile vector, uses fixed seed-42 projections with tanh and softmax to weight tiles, then applies a sigmoid to a linear readout of the weighted mean. The field `risk_score` has no clinical calibration. Attention expresses relative pooling weight within the selected bag. It cannot identify disease or establish a diagnosis.

## Precision policy

Keep the [Step 4A FP32 gate](STEP_04A_ONNX_PARITY.md) at minimum cosine 0.9999 and maximum absolute error 0.001. [Step 4B](STEP_04B_MODAL_GPU.md) measured L4 FP16 minimum cosine 0.999993 and maximum absolute error up to 0.00720. The FP16 adapter meets the cosine criterion and exceeds the FP32 error limit. Returning FP32 arrays does not recover precision lost in FP16. Keep remote execution opt-in and record the chosen backend. Before promoting FP16, validate separate tolerances for component error, cosine and downstream score drift on representative data. The demo head alone cannot establish clinical equivalence.

## Viewer boundary

Serve a static Vite + React + TypeScript SPA separately from FastAPI. OpenSeadragon handles zoom, pan and tiled rendering. Anchor overlays in level-0 pixel coordinates using each tile's top-left x, y, width and height. Convert them through the viewer's image-to-viewport transform as zoom changes. The Canvas-heavy viewer runs in the browser, so V1 avoids Next.js and its server-side rendering overhead.
