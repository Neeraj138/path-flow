# Step 3 — Synchronous CPU baseline

From the repository root, run the [baseline script](../scripts/run_baseline.py) with the Step 1 virtual environment and cached weights.

```sh
.venv/bin/python scripts/run_baseline.py data/samples/CMU-1-Small-Region.svs --max-tiles 64
```

The slide passed QC with 32.18% estimated tissue and a Laplacian variance of 7,551.90. The 64 selected tiles yielded a 64 × 1,024 embedding matrix. Attention summed to 1. The untrained demo head returned 0.655751. This value has no clinical interpretation.

| Stage | Wall seconds |
|---|---:|
| QC | 0.263815 |
| Tiling | 0.345694 |
| Model loading | 1.987150 |
| Embedding | 17.042567 |
| Aggregation | 0.011267 |
| Total | 19.782292 |

Total includes SHA-256 calculation and rendering the PNGs. It excludes interpreter startup and final JSON serialization. [Step 1](../STEP_01_CPU_BENCHMARK.md) included region reads in its per-tile time. Here they count toward tiling.

## Selection and interpretation

The thumbnail uses a maximum edge of 1,024 pixels. Estimated tissue requires an RGB channel range of at least 25 and mean intensity strictly between 30 and 235. Coverage below 0.1% flags blank slides, below 1% flags low tissue, and tissue Laplacian variance below 10 flags blur. These are demo heuristics and depend on stain and thumbnail scale.

The tiler scans complete, non-overlapping 20× fields in row order and keeps the first 64 with at least 10% estimated tissue. The cap may exclude later tissue. The [result JSON](../outputs/baseline/result.json) records source rectangles in level-0 pixels. Both overlays map these same rectangles onto the thumbnail. The heatmap spans the observed minimum to maximum weight for this bag only.

| Selected tiles | Demo attention |
|---|---|
| ![Tissue boxes](../outputs/baseline/tissue_tiles_overlay.png) | ![Attention](../outputs/baseline/attention_heatmap.png) |
