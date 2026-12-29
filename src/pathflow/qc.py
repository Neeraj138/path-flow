"""Deterministic demo heuristics, not calibrated clinical thresholds."""
import numpy as np
import openslide

PALE_LUMA = 200
PALE_SATURATION = 0.22
DARK_LUMA = 85
FOLD_LUMA_RATIO = 0.50
FOLD_SATURATION = 0.55
FOLD_LIMIT = 0.05


def tissue_mask(image):
    rgb = np.asarray(image.convert("RGB"))
    brightness = rgb.mean(axis=2)
    return (np.ptp(rgb, axis=2) >= 25) & (brightness > 30) & (brightness < 235)


def assess_thumbnail(thumb):
    mask = tissue_mask(thumb)
    coverage = 100 * float(mask.mean())
    gray = np.asarray(thumb.convert("L"), dtype=np.float32)
    lap = (gray[2:, 1:-1] + gray[:-2, 1:-1] + gray[1:-1, 2:]
           + gray[1:-1, :-2] - 4 * gray[1:-1, 1:-1])
    tissue = lap[mask[1:-1, 1:-1]]
    variance = float(tissue.var()) if tissue.size else 0.0
    reason = None
    if coverage < 0.1:
        reason = "blank"
    elif coverage < 1:
        reason = "low_tissue"
    elif variance < 10:
        reason = "blurry"

    warnings = []
    lum = gray[mask]
    median = saturation = fraction = stain = None
    if lum.size:
        rgb = np.asarray(thumb)[mask].astype(np.float32)
        sat = np.ptp(rgb, axis=1) / rgb.max(axis=1)
        median, saturation = float(np.median(lum)), float(np.median(sat))
        stain = "normal"
        if median < DARK_LUMA:
            stain = "over_stained"
        elif median > PALE_LUMA or saturation < PALE_SATURATION:
            stain = "pale_stain"
        if stain != "normal":
            warnings.append(stain)
        fraction = float(((lum < median * FOLD_LUMA_RATIO) & (sat > FOLD_SATURATION)).mean())
        if fraction > FOLD_LIMIT:
            warnings.append("folded_tissue")
    return dict(status="QC_REJECTED" if reason else ("PASS_WITH_WARNINGS" if warnings else "PASS"),
                reason=reason, warnings=warnings, tissue_coverage_pct=coverage,
                laplacian_variance=variance, thumbnail_size=thumb.size,
                median_luminance=median, median_saturation=saturation,
                stain_status=stain, fold_fraction=fraction)


def check_slide(path):
    try:
        with openslide.OpenSlide(str(path)) as slide:
            thumb = slide.get_thumbnail((1024, 1024)).convert("RGB")
    except (OSError, openslide.OpenSlideError) as exc:
        return dict(status="QC_REJECTED", reason="unreadable", error=str(exc), warnings=[]), None
    return assess_thumbnail(thumb), thumb


def with_coverage(qc, coverage):
    if not coverage["selected_tiles"]:
        return {**qc, "status": "QC_REJECTED", "reason": "no_tissue_tiles"}
    if not coverage["coverage_complete"]:
        return {**qc, "status": "PASS_WITH_WARNINGS", "warnings": [*qc["warnings"], "partial_scan"]}
    return qc
