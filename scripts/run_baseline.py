"""Run the synchronous CPU baseline from a source checkout."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

import openslide

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pathflow.inference import AttentionMILHead, InferenceBackend, BACKENDS
from pathflow.qc import check_slide, with_coverage
from pathflow.tiler import select_regions
from pathflow.visualize import save_overlays


def run(path, max_tiles, out, backend_name="local_cpu"):
    start = perf_counter()
    out.mkdir(parents=True, exist_ok=True)
    timings = dict(qc_s=0, tiling_s=0, model_load_s=0, embedding_s=0, aggregation_s=0)
    qc, thumb = check_slide(path)
    timings["qc_s"] = perf_counter() - start
    digest = None
    if qc.get("reason") != "unreadable":
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    result = dict(slide_sha256=digest, slide=path.name, qc=qc, qc_status=qc["status"],
                  backend=backend_name, model="owkin/phikon-v2", target_power=20,
                  max_tiles=max_tiles, head="demo_attention_mil_seed42_nonclinical",
                  risk_score=None, tiles=[], timings=timings)
    tiles = []
    if qc["status"] != "QC_REJECTED":
        t = perf_counter()
        with openslide.OpenSlide(str(path)) as slide:
            result["dimensions"] = slide.dimensions
            tiles, coverage = select_regions(slide, max_tiles, result["target_power"])
            images = [region.read(slide) for region in tiles]
            result.update(coverage)
            result["qc"] = with_coverage(qc, coverage)
            result["qc_status"] = result["qc"]["status"]
        timings["tiling_s"] = perf_counter() - t

    print(f"{path.name} | QC {result['qc_status']} | {len(tiles)} tiles at 20x", flush=True)
    if tiles:
        t = perf_counter()
        backend: InferenceBackend = BACKENDS[backend_name]()
        timings["model_load_s"] = perf_counter() - t
        t = perf_counter()
        features = backend.embed(images)
        timings["embedding_s"] = perf_counter() - t
        t = perf_counter()
        score, weights = AttentionMILHead()(features)
        timings["aggregation_s"] = perf_counter() - t
        if backend_name == "modal_gpu":
            result["modal_calls"] = backend.metrics
        result["risk_score"] = score
        result["tiles"] = [tile.record(a) for tile, a in zip(tiles, weights, strict=True)]
        save_overlays(thumb, result["dimensions"], result["tiles"], out)
        print(f"{backend_name} | batch {backend.batch_size} | embeddings {features.shape} | "
              f"demo score {score:.6f} | attention sum {weights.sum():.6f}")
    else:
        print(qc)
    timings["total_s"] = perf_counter() - start
    result["timings"] = {key: round(value, 6) for key, value in timings.items()}
    (out / "result.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps(result["timings"], indent=2))
    print(out)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("slide", type=Path, nargs="?",
                        default=ROOT / "data/samples/CMU-1-Small-Region.svs")
    parser.add_argument("--max-tiles", type=int, default=64)
    parser.add_argument("--backend", choices=BACKENDS, default="local_cpu")
    args = parser.parse_args()
    if args.max_tiles < 1:
        parser.error("--max-tiles must be positive")
    run(args.slide, args.max_tiles, ROOT / "outputs/baseline", args.backend)
