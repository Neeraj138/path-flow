"""Run with .venv/bin/python scripts/smoke_test.py on Linux."""
from pathlib import Path
import resource
import subprocess
import sys
from time import perf_counter

import numpy as np
import openslide

ROOT = Path(__file__).resolve().parents[1]
SLIDE = ROOT / "data/samples/CMU-1-Small-Region.svs"
CACHE = ROOT / ".cache/phikon-v2"
SIZE = 224
COUNT = 16


def select_tiles():
    with openslide.OpenSlide(str(SLIDE)) as slide:
        props = slide.properties
        print("Slide:", SLIDE.name, "vendor:", props.get("openslide.vendor"))
        print("Dimensions:", slide.dimensions, "levels:", slide.level_count,
              "level dimensions:", slide.level_dimensions,
              "downsamples:", slide.level_downsamples)
        print("MPP x/y:", props.get("openslide.mpp-x"), props.get("openslide.mpp-y"),
              "objective:", props.get("openslide.objective-power"))
        w, h = slide.dimensions
        candidates = []
        for y in range(0, h - SIZE + 1, SIZE):
            for x in range(0, w - SIZE + 1, SIZE):
                rgb = np.asarray(slide.read_region((x, y), 0, (SIZE, SIZE)).convert("RGB"))
                # Prefer stained pixels over white background and dark borders.
                coverage = ((np.ptp(rgb, axis=2) >= 25) & (rgb.mean(axis=2) > 30)
                            & (rgb.mean(axis=2) < 235)).mean()
                candidates.append((coverage, x, y))
        chosen = sorted(candidates, reverse=True)[:COUNT]
        if len(chosen) != COUNT or chosen[-1][0] < 0.5:
            raise ValueError("Insufficient tissue-rich tiles")
        print(f"Stained pixel fraction: {chosen[-1][0]:.1%} to {chosen[0][0]:.1%}")
        return [(x, y) for _, x, y in chosen]


def benchmark(batch, coords):
    import psutil
    import torch
    from transformers import AutoImageProcessor, AutoModel

    torch.set_num_threads(psutil.cpu_count(logical=False) or 1)
    source = CACHE if (CACHE / "model.safetensors").exists() else "owkin/phikon-v2"
    processor = AutoImageProcessor.from_pretrained(source, use_fast=False)
    model = AutoModel.from_pretrained(source, use_safetensors=True).cpu().float().eval()
    with openslide.OpenSlide(str(SLIDE)) as slide, torch.inference_mode():
        def infer(group):
            tiles = [slide.read_region(xy, 0, (SIZE, SIZE)).convert("RGB") for xy in group]
            inputs = processor(images=tiles, return_tensors="pt")
            return model(**inputs).last_hidden_state

        infer(coords[:batch])
        start = perf_counter()
        embeddings = []
        for i in range(0, COUNT, batch):
            hidden = infer(coords[i:i + batch])
            embeddings.append(hidden[:, 0, :].clone())
        features = torch.cat(embeddings)
        seconds = perf_counter() - start
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024 / 1e9
        assert hidden.shape == (batch, 197, 1024)
        assert features.shape == (COUNT, 1024) and torch.isfinite(features).all()
        print(f"CPU FP32 threads={torch.get_num_threads()} batch={batch} "
              f"hidden={tuple(hidden.shape)} CLS={tuple(embeddings[0].shape)} "
              f"total={tuple(features.shape)} elapsed={seconds:.5f}s "
              f"{seconds * 1000 / COUNT:.3f} ms/tile peak RSS={peak:.3f} GB "
              f"5000 tiles={seconds * 5000 / COUNT / 60:.3f} min", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        coords = select_tiles()
        print("Level 0 coordinates:", coords, flush=True)
        # Separate processes give independent Linux peak RSS measurements.
        for batch in (1, 4, 8):
            subprocess.run([sys.executable, __file__, str(batch),
                            *(f"{x},{y}" for x, y in coords)], check=True)
    else:
        benchmark(int(sys.argv[1]), [tuple(map(int, xy.split(","))) for xy in sys.argv[2:]])
