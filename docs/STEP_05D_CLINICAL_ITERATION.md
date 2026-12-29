# Step 5D — Margin coverage, accession IDs and slide QC

## Verified sample

The [uncapped ONNX job](http://localhost:8000/api/jobs/49ef954d-56f7-473e-b135-463a1c1670e5) for PATH-2026-001 used 91 of 91 candidates. The [capped run](http://localhost:8000/api/jobs/f08d7ac2-5031-48ed-9949-7769dc096eb7) used the original 64 rectangles and returned a partial scan warning. The earlier 89-tile test missed 25 foreground pixels in the bottom band and is superseded by tiler 5d.1.

| Measurement | Uncapped result |
|---|---|
| QC | PASS_WITH_WARNINGS, folded_tissue |
| Thumbnail foreground | 32.18% |
| Median luminance / saturation | 120 / 0.405 |
| H&E stain | normal |
| Fold-like fraction | 0.085643 (8.56%) |
| Laplacian variance | 7551.90 |
| X and Y spacing | 0.499 µm/px each |

## Sampling contract

The API and form default to no cap. The optional max_tiles must be positive. Existing PostgreSQL values are preserved by allowing NULL on the existing column. Worker selection counts all candidates before slicing. Inference rereads selected regions in groups of up to 64, retaining the ordered embeddings for one MIL pass.

At 20× the sample uses 224-pixel squares. Starts advance by one field, ending at width minus field size and height minus field size, without duplicates. Only final windows can overlap. The sample's last origins are x = 1996 and y = 2743. A shorter-than-field dimension gets white padding while its rectangle stays in bounds.

The standard threshold is 10% foreground. To preserve sparse tissue, a perimeter window with even one foreground pixel is also admitted. The densest right-edge window had just 4.3%. The 91 tiles comprise 65 regular, 6 flush-aligned above threshold, and 20 below-threshold perimeter windows. The original row-major candidates come first, followed by flush and sparse windows. A cap therefore preferentially omits margins. Overlapping windows contribute separately to MIL. The viewer picks the last drawn tile in overlaps.

The independent level-0 mask check found zero missed foreground pixels in each outer 224-pixel band. Across the entire slide 14,636 of 2,088,692 mask pixels (0.70%) remained outside selected regions under the interior cutoff. **coverage_complete means all candidates were used.** It cannot guarantee all tissue was detected. Sparse fields can contain noise, and the four highest demo attention weights on this sample went to mostly blank edge fields. These weights have no diagnostic interpretation.

## Tunable research heuristics

Thresholds in [qc.py](../src/pathflow/qc.py) are demo settings without clinical calibration. A thumbnail up to 1024 pixels on its longest side supplies foreground with RGB range ≥25 and mean channel intensity strictly between 30 and 235.

- **QC_REJECTED** stops inference for unreadable slides, blank slides (<0.1% foreground), low tissue (<1%), severe blur (foreground four-neighbor Laplacian variance <10), or no eligible tiles. Missing paths and execution errors remain FAILED.
- **PASS_WITH_WARNINGS** permits inference. Median 8-bit luminance <85 flags over_stained. Otherwise median luminance >200 or median HSV saturation <0.22 flags pale_stain. Saturation is RGB range divided by the largest channel. Fold-like pixels have luminance below half the tissue median and saturation >0.55. Their fraction of foreground above 5% flags folded_tissue. Dense staining can trigger this proxy. A truncating cap adds partial_scan.
- **PASS** permits inference without flags. Older lowercase statuses and missing measurements render without inventing historical values.

Case ID is stored under patient_metadata.case_id, searchable in the tray and displayed above Patient ID. The horizontal scale divides CSS pixels per level-0 pixel by mpp_x to obtain CSS pixels per micron. Missing or invalid horizontal spacing falls back to pixels. Both axes are recorded independently.

## Checks

Run `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests` for synthetic checks and `.venv/bin/python scripts/verify_coverage.py` for the live sample and corrupt upload. The latter creates persistent test jobs. Chromium checks covered search, default cap, partial warnings in both themes, zoom scaling, and historical completed and failed jobs.
