# Step 4A — Phikon-v2 ONNX CPU parity

**PASS at batches 1 and 4.** ONNX reduced embedding time by 15.7% at batch 1 and 7.4% at batch 4. At batch 4, loading plus embedding took 21.45 s with ONNX versus 21.01 s with PyTorch. The higher initialization cost outweighed the embedding savings for this single 64-tile run.

## Export

[Export script](../scripts/export_onnx.py) used the cached FP32 encoder, PyTorch 2.16.0+cpu, ONNX 1.24.0 and ONNX Script 0.7.2. The single-file [model](../artifacts/models/phikon_v2.onnx) uses opset 20 and maps dynamic batches of normalized FP32 pixels [B, 3, 224, 224] to CLS vectors [B, 1024]. Export took **10.962848 s** excluding model loading and ONNX checking. The [export record](../artifacts/models/phikon_v2.json) reports **1,216,320,052 bytes**. The ONNX checker passed.

## Measured CPU performance

| Backend | Batch | Load (s) | Embedding (s) | ms/tile | Peak RSS (GB) |
|---|---:|---:|---:|---:|---:|
| PyTorch | 1 | 2.062 | 20.583 | 321.609 | 1.631 |
| ONNX Runtime 1.32.0 | 1 | 3.865 | 17.348 | 271.066 | 2.192 |
| PyTorch | 4 | 2.082 | 18.929 | 295.759 | 1.682 |
| ONNX Runtime 1.32.0 | 4 | 3.920 | 17.529 | 273.890 | 2.353 |

Each row is one fresh Linux process on the Ryzen 5 7640U with six intra-op threads. Load includes runtime imports and processor and backend initialization. Embedding includes identical Hugging Face preprocessing, first inference and output assembly. Slide reads and MIL aggregation are excluded. Peak resident memory includes initialization and is expressed in decimal GB. Filesystem caches were not flushed. Single-run differences can vary with system load.

## Numerical gate

| Batch | Max absolute error | Mean absolute error | Minimum cosine | Absolute demo score difference | Gate |
|---|---:|---:|---:|---:|---|
| 1 | 3.740191e-6 | 3.144936e-7 | 0.999999999995497 | 2.805716e-7 | PASS |
| 4 | 3.740191e-6 | 3.144936e-7 | 0.999999999995497 | 2.805716e-7 | PASS |

The [validator](../scripts/validate_onnx.py) checks the slide SHA-256 and [ordered Step 3 rectangles](../scripts/step03_tiles.json) before comparing 65,536 values per batch setting. It computes cosine per tile in FP64. PyTorch scored 0.6557510549 and ONNX scored 0.6557513354 with the same untrained demo head. These scores have no clinical interpretation.

Exit code 0 requires both runs to have minimum cosine ≥ 0.9999 and maximum absolute error ≤ 0.001. The absolute limit is a project choice to catch individual component drift even when vector directions agree. Invalid outputs, missing artifacts and mismatched tiles also fail validation. See the [full JSON report](../outputs/onnx_parity/report.json).

## Reproduce

Run from the project root with the Step 1 cache and sample slide available.

```sh
.venv/bin/python scripts/export_onnx.py
.venv/bin/python scripts/validate_onnx.py
```

The [baseline](../scripts/run_baseline.py) defaults to `--backend local_cpu`. Use `--backend onnx_cpu` for ONNX. Both write to the same baseline output directory. The validator keeps its own report separate.
