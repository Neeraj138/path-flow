"""Benchmark the deployed L4 worker against the verified Step 3 tile bag."""
import json
from statistics import median
from time import perf_counter

from validate_onnx import ROOT, load_tiles, compare
from pathflow.inference import AttentionMILHead, LocalCPUPhikonBackend, ModalGPUPhikonBackend

RATE = 0.000206
OUT = ROOT / "outputs/modal_benchmark"


def main():
    tiles = load_tiles()
    head = AttentionMILHead()
    cpu = LocalCPUPhikonBackend(4)
    start = perf_counter()
    reference = cpu.embed(tiles)
    cpu_s = perf_counter() - start
    score, _ = head(reference)
    print(f"FP32 reference: {reference.shape}, {cpu_s:.4f}s, score={score:.10f}", flush=True)
    del cpu
    gpu = ModalGPUPhikonBackend()

    def measure(batch):
        gpu.batch_size = batch
        start = perf_counter()
        x = gpu.embed(tiles)
        elapsed = perf_counter() - start
        risk, _ = head(x)
        metrics, = gpu.metrics
        row = dict(metrics, batch=batch, end_to_end_s=elapsed, risk_score=risk,
                   ms_per_tile_e2e=elapsed*1000/len(tiles), parity=compare(reference, x, score, risk))
        print(json.dumps(row), flush=True)
        return row

    print("First RPC (excluded from warm statistics)", flush=True)
    first = measure(32)
    runs = []
    for _ in range(3):
        for batch in (16, 32, 64):
            row = measure(batch)
            if row["instance"] != first["instance"] or row["call"] == 1:
                raise RuntimeError("Worker changed during warm benchmark")
            runs.append(row)

    summary = []
    for batch in (16, 32, 64):
        group = [r for r in runs if r["batch"] == batch]
        stats = {key: median(r[key] for r in group) for key in
                 ("ms_per_tile_gpu", "ms_per_tile_e2e", "rpc_s", "server_s", "png_s")}
        gpu_s = stats["ms_per_tile_gpu"] * 5
        summary.append(dict(stats, batch=batch, gpu_s_5000=gpu_s,
                            e2e_s_5000=stats["ms_per_tile_e2e"]*5,
                            gpu_usd_5000=gpu_s*RATE,
                            peak_vram_gb=max(r["peak_vram_gb"] for r in group),
                            parity={k: (min if k == "min_cosine" else max)(
                                r["parity"][k] for r in group) for k in group[0]["parity"]}))
    report = dict(l4_usd_per_s=RATE, tiles=len(tiles), cpu_embedding_s=cpu_s,
                  cpu_score=score, first=first, runs=runs, summary=summary)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
