# Step 1 — Phikon-v2 CPU benchmark

**Batch size 4 was fastest in this run**, averaging 290.5 ms per tile. All three runs produced a finite FP32 embedding matrix of shape `(16, 1024)`.

**Slide.** OpenSlide identified `data/samples/CMU-1-Small-Region.svs` as Aperio, 2,220 × 2,967 pixels, one pyramid level (level 0, downsample 1.0), 0.499 µm/pixel on both axes, 20× objective. The [CMU download](https://openslide.cs.cmu.edu/download/openslide-testdata/Aperio/CMU-1-Small-Region.svs) timed out. The [libvips copy](https://github.com/libvips/libvips/blob/master/test/test-suite/images/CMU-1-Small-Region.svs) matched the [published SHA-256](https://pyslyde.readthedocs.io/en/latest/api/generated/pyslyde.datasets.html).

**Method.** Ryzen 5 7640U, six PyTorch CPU threads, FP32, Python 3.12.13, PyTorch 2.16.0+cpu, Transformers 4.57.6. The [script](scripts/smoke_test.py) ranked non-overlapping 224 × 224 level-0 tiles by stained pixel fraction and used the same 16 tiles for each batch size. Each fresh process ran one warm-up batch and one timed pass. Peak RAM is the process’s lifetime maximum resident memory in decimal GB, including model loading and warm-up.

Wall time includes reading the selected regions, RGB conversion, preprocessing, inference, and assembling CLS embeddings. It excludes download, startup, tissue selection, warm-up, and writing outputs. The 5,000-tile estimate multiplies elapsed seconds by 5,000 / 16. A full slide was not timed. Cache effects, sustained CPU load, and different slide compression can change throughput.

Run again with `.venv/bin/python scripts/smoke_test.py`. The verified model weights and processor configuration are cached in `.cache/phikon-v2/`.

| Batch | Hidden state per batch | CLS per batch | 16 tiles (s) | Mean ms/tile | Peak RAM (GB) | Estimated 5,000 tiles (min) |
|---:|---|---|---:|---:|---:|---:|
| 1 | `(1, 197, 1024)` | `(1, 1024)` | 5.02168 | 313.855 | 1.628 | 26.155 |
| 4 | `(4, 197, 1024)` | `(4, 1024)` | 4.64834 | 290.521 | 1.677 | 24.210 |
| 8 | `(8, 197, 1024)` | `(8, 1024)` | 4.94135 | 308.835 | 1.757 | 25.736 |
