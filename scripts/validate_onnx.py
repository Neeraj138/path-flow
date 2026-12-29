"""Compare the Step 3 tile bag in isolated CPU processes. Exit 1 on drift."""
import hashlib
import json
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import openslide

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pathflow.inference import AttentionMILHead, BACKENDS
from pathflow.tiler import extract_tiles

SLIDE = ROOT / "data/samples/CMU-1-Small-Region.svs"
OUT = ROOT / "outputs/onnx_parity"
MAX_ABS, MIN_COS = 1e-3, 0.9999


def load_tiles():
    with SLIDE.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != "ed92d5a9f2e86df67640d6f92ce3e231419ce127131697fbbce42ad5e002c8a7":
        raise ValueError("Unexpected slide checksum")
    with openslide.OpenSlide(str(SLIDE)) as slide:
        tiles = extract_tiles(slide, 64)
    coords = [[t.x, t.y, t.width, t.height] for t in tiles]
    reference = json.loads((ROOT / "scripts/step03_tiles.json").read_text())
    if len(tiles) != 64 or coords != reference:
        raise ValueError("Step 3 tile coordinates or order changed")
    return [t.image for t in tiles]


def worker(name, batch, prefix):
    images = load_tiles()
    start = perf_counter()
    backend = BACKENDS[name](batch_size=batch)
    load = perf_counter() - start
    start = perf_counter()
    x = backend.embed(images)
    elapsed = perf_counter() - start
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024 / 1e9
    if x.shape != (64, 1024) or x.dtype != np.float32 or not np.isfinite(x).all():
        raise ValueError(f"Invalid {name} output")
    score, _ = AttentionMILHead()(x)
    metrics = dict(backend=name, batch=batch, model_load_s=load, embedding_s=elapsed,
                   ms_per_tile=elapsed*1000/len(images), peak_rss_gb=peak, risk_score=score)
    np.save(prefix + ".npy", x)
    Path(prefix + ".json").write_text(json.dumps(metrics))
    print(f"{name:10} {batch}  {load:7.3f}  {elapsed:8.3f}  {metrics['ms_per_tile']:8.3f}"
          f"  {peak:7.3f}  {score:.10f}", flush=True)


def compare(a, b, score_a, score_b):
    a, b = a.astype(np.float64), b.astype(np.float64)
    diff = np.abs(a - b)
    norms = np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1)
    if np.any(norms == 0):
        raise ValueError("Cosine undefined for zero embeddings")
    cosine = (a*b).sum(axis=1) / norms
    return dict(max_abs_error=float(diff.max()), mean_abs_error=float(diff.mean()),
                min_cosine=float(cosine.min()), risk_abs_diff=abs(score_a-score_b))


def passed(metrics):
    return (all(np.isfinite(v) for v in metrics.values())
            and metrics["max_abs_error"] <= MAX_ABS and metrics["min_cosine"] >= MIN_COS)


def main():
    results = dict(max_abs_limit=MAX_ABS, min_cosine_limit=MIN_COS, runs=[], parity=[])
    print("backend    B   load_s   embed_s   ms/tile   RSS_GB  demo_score", flush=True)
    with TemporaryDirectory() as tmp:
        for batch in (1, 4):
            arrays, scores = [], []
            for name in ("local_cpu", "onnx_cpu"):
                prefix = str(Path(tmp) / name)
                subprocess.run([sys.executable, __file__, name, str(batch), prefix], check=True)
                metrics = json.loads(Path(prefix + ".json").read_text())
                results["runs"].append(metrics)
                arrays.append(np.load(prefix + ".npy"))
                scores.append(metrics["risk_score"])
            diff = compare(*arrays, *scores)
            row = dict(batch=batch, **diff, passed=passed(diff))
            results["parity"].append(row)
            print(json.dumps(row), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
    ok = all(row["passed"] for row in results["parity"])
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) == 1:
        sys.exit(main())
    name, batch, prefix = sys.argv[1:]
    worker(name, int(batch), prefix)
