# Step 4B — Modal NVIDIA L4 benchmark

**Batch 16 had the lowest warm median.** For 5,000 tiles it projects to 3.73 minutes from in-memory RGB tiles to returned embeddings. The L4 forward passes alone account for 13.06 seconds. The first 64-tile call took 72.21 seconds, so the benefit depends on workload size and worker reuse.

## Three backends on the same 64 tiles

| Backend | Batch | Embedding ms/tile | 5,000 tiles (min) | Peak memory |
|---|---:|---:|---:|---:|
| local_cpu FP32 | 4 | 295.76 | 24.65 | 1.682 GB RSS |
| onnx_cpu FP32 | 4 | 273.89 | 22.82 | 2.353 GB RSS |
| modal_gpu FP16 | 16 | 44.73 | 3.73 | 0.718 GB CUDA allocated |

CPU rows use [Step 4A](STEP_04A_ONNX_PARITY.md) batch 4 measurements excluding load. The new FP32 parity reference took 18.213 s for 64 tiles. GPU rows include PNG encoding, upload, remote processing, download and reconstruction. All rows exclude tiling and MIL. Host RSS and GPU allocations measure different resources.

## Warm L4 results and GPU cost

| Batch | CUDA ms/tile | End-to-end ms/tile | RPC s/64 | Peak VRAM GB | CUDA s/5k | End-to-end s/5k | CUDA cost/5k |
|---|---:|---:|---:|---:|---:|---:|---:|
| 16 | 2.613 | 44.726 | 2.680 | 0.718 | 13.064 | 223.63 | $0.00269119 |
| 32 | 2.880 | 45.604 | 2.740 | 0.821 | 14.399 | 228.02 | $0.00296614 |
| 64 | 3.121 | 45.764 | 2.750 | 0.999 | 15.603 | 228.82 | $0.00321414 |

Each row uses three warm calls on one verified NVIDIA L4 instance, reporting median times and maximum PyTorch allocated VRAM. Each RPC sent the same 5,461,278 bytes of lossless PNG data. Batch size controls GPU microbatches only. CUDA events timed the FP16 forward pass. RPC includes server execution and transport. At batch 16 the median worker method took 0.381 s out of 2.680 s RPC. With three samples, small differences between batches may reflect network variability.

The excluded first call used batch 32. The 72.21 s total included 72.01 s RPC, with 18.30 s inside model setup and cache commit and 0.895 s CUDA inference. Later cold starts may differ with cached weights.

At [Modal's L4 rate](https://modal.com/pricing), 13.0640050769 GPU seconds × $0.000206/s = **$0.002691185** for batch 16 forward passes. Projections scale measured per-tile time linearly, including a fractional final request. The 5,000-tile slide was not run. If the L4 were allocated for the entire warm 223.63 s pipeline, that interval would cost **$0.04607** in GPU time. Actual billed allocation, startup, scale-down, CPU, memory and storage costs require usage records. Neither figure is an invoice.

## FP16 parity against local FP32

| Batch | Max absolute error | Mean absolute error | Min cosine | Absolute demo score change |
|---|---:|---:|---:|---:|
| 16 | 0.00671118 | 0.000417445 | 0.999993279 | 0.000215879 |
| 32 | 0.00719947 | 0.000409270 | 0.999993754 | 0.000227510 |
| 64 | 0.00719947 | 0.000409270 | 0.999993754 | 0.000227510 |

All warm runs exceeded the Step 4A cosine floor of 0.9999. All exceeded its FP32 maximum error limit of 0.001, so **the unchanged FP32 gate would fail**. The benchmark reports drift without applying a new FP16 acceptance policy. The untrained MIL score has no clinical interpretation.

## Reproduction

The private Modal deployment uses Modal 1.7.1, one L4 container at most, a 45-second scale-down window and the persistent pathflow-model-cache volume. The [worker](../src/pathflow/modal_worker.py) checks NVIDIA L4 identity and CUDA FP16 outputs. The [client](../src/pathflow/inference.py) defaults to batch 32. There is no public endpoint.

Run the [benchmark](../scripts/benchmark_modal.py) with `.venv/bin/python scripts/benchmark_modal.py` using an authenticated Modal profile. It verifies the slide hash and ordered Step 3 rectangles. Each run incurs Modal usage. [Raw measurements](../outputs/modal_benchmark/report.json) include the first call, nine warm calls and all parity statistics.
