"""Step 5D checks on the public CMU fixture. Run against the live local stack."""
import sys

import numpy as np
import openslide

from verify_stack import ROOT, SAMPLE, request, submit, verify_job

sys.path.insert(0, str(ROOT / "src"))
from pathflow.qc import tissue_mask


def check_margins(payload):
    with openslide.OpenSlide(str(ROOT / "data" / SAMPLE)) as slide:
        w, h = slide.dimensions
        mask = tissue_mask(slide.read_region((0, 0), 0, (w, h)))
    covered = np.zeros_like(mask)
    coords = set()
    for tile in payload["tiles"]:
        x, y = tile["x"], tile["y"]
        assert tile["width"] == tile["height"] == 224
        assert 0 <= x <= w-224 and 0 <= y <= h-224 and (x, y) not in coords
        coords.add((x, y))
        covered[y:y+224, x:x+224] = True
    assert max(x for x, y in coords) == w - 224
    assert max(y for x, y in coords) == h - 224
    for name, band in {"top": np.s_[:224, :], "left": np.s_[:, :224],
                       "bottom": np.s_[-224:, :], "right": np.s_[:, -224:]}.items():
        missed = np.count_nonzero(mask[band] & ~covered[band])
        print(name, "foreground pixels missed:", missed)
        assert missed == 0
    print("Foreground pixels outside all selected rectangles:", int((mask & ~covered).sum()),
          "of", int(mask.sum()))


def main():
    before = {j["id"]: j["status"] for j in request("GET", "/api/jobs").json()}
    partial = submit(json={"slide_path": SAMPLE, "max_tiles": 64})
    verify_job(partial)
    full = submit(json={"slide_path": SAMPLE, "backend": "onnx_cpu",
                        "patient_metadata": {"case_id": "PATH-2026-001"}})
    assert full["status"] == "COMPLETED", full["error_message"]
    p = full["tiles_payload"]
    print(full["id"], full["qc_result"], {k:v for k,v in p.items() if k != "tiles"})
    assert full["patient_metadata"]["case_id"] == "PATH-2026-001" and full["max_tiles"] is None
    assert p["coverage_complete"] and p["selected_tiles"] == p["total_candidate_tiles"] == len(p["tiles"])
    assert p["total_candidate_tiles"] == partial["tiles_payload"]["total_candidate_tiles"] > 64
    assert p["mpp_x"] == p["mpp_y"] == .499
    assert "partial_scan" not in full["qc_result"]["warnings"]
    check_margins(p)
    bad = submit(files={"file": ("corrupt.svs", b"invalid", "application/octet-stream")})
    assert bad["status"] == "QC_REJECTED" and bad["qc_result"]["reason"] == "unreadable"
    assert "embedding_s" not in bad["timings"]
    after = {j["id"]:j["status"] for j in request("GET", "/api/jobs").json()}
    assert before.items() <= after.items()
    print("PASS, preserved", len(before), "existing jobs")


if __name__ == "__main__":
    main()
