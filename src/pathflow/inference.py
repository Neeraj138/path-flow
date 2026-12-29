from pathlib import Path
from typing import Protocol, Sequence

import numpy as np
from PIL import Image


class InferenceBackend(Protocol):
    def embed(self, images: Sequence[Image.Image]) -> np.ndarray:
        """Return one float32 [N, 1024] matrix in input order."""
        ...


ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache/phikon-v2"


class _PhikonCPU:
    def __init__(self, batch_size):
        import psutil
        from transformers import AutoImageProcessor

        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        self.batch_size = batch_size
        self.threads = psutil.cpu_count(logical=False) or 1
        self.source = CACHE if (CACHE / "model.safetensors").exists() else "owkin/phikon-v2"
        self.processor = AutoImageProcessor.from_pretrained(self.source, use_fast=False)

    def _batches(self, images):
        for i in range(0, len(images), self.batch_size):
            yield self.processor(images=list(images[i:i+self.batch_size]),
                                 return_tensors="np")["pixel_values"]


class LocalCPUPhikonBackend(_PhikonCPU):
    def __init__(self, batch_size=4):
        import torch
        from transformers import AutoModel

        super().__init__(batch_size)
        torch.set_num_threads(self.threads)
        self.model = AutoModel.from_pretrained(self.source, use_safetensors=True).cpu().float().eval()

    def embed(self, images):
        import torch

        with torch.inference_mode():
            chunks = [self.model(pixel_values=torch.from_numpy(batch)).last_hidden_state[:, 0, :].clone()
                      for batch in self._batches(images)]
        return torch.cat(chunks).numpy()


class ONNXCPUPhikonBackend(_PhikonCPU):
    def __init__(self, batch_size=4):
        import onnxruntime as ort

        super().__init__(batch_size)
        options = ort.SessionOptions()
        options.intra_op_num_threads = self.threads
        self.session = ort.InferenceSession(
            str(ROOT / "artifacts/models/phikon_v2.onnx"), sess_options=options,
            providers=["CPUExecutionProvider"],
        )

    def embed(self, images):
        return np.concatenate([
            self.session.run(["cls_embedding"], {"pixel_values": batch})[0]
            for batch in self._batches(images)
        ])


class ModalGPUPhikonBackend:
    """Authenticated RPC client. Each request contains at most 64 PNG tiles."""
    def __init__(self, batch_size=32):
        import modal

        if not 1 <= batch_size <= 64:
            raise ValueError("Expected batch size between 1 and 64")
        self.batch_size = batch_size
        self.worker = modal.Cls.from_name("pathflow-phikon-gpu", "PhikonL4Worker")()
        self.metrics = []

    def embed(self, images):
        from io import BytesIO
        from time import perf_counter

        self.metrics = []
        chunks = []
        for start in range(0, len(images), 64):
            t = perf_counter()
            payload = []
            for tile in images[start:start+64]:
                if tile.size != (224, 224):
                    raise ValueError("Expected 224x224 tiles")
                buf = BytesIO()
                tile.convert("RGB").save(buf, format="PNG")
                payload.append(buf.getvalue())
            sent = perf_counter()
            raw, shape, metrics = self.worker.embed_batch.remote(payload, self.batch_size)
            received = perf_counter()
            if metrics["gpu_name"] != "NVIDIA L4" or tuple(shape) != (len(payload), 1024):
                raise RuntimeError("Unexpected Modal device or embedding shape")
            x = np.frombuffer(raw, dtype=np.float32).reshape(shape)
            if not np.isfinite(x).all():
                raise ValueError("Nonfinite FP16 result")
            chunks.append(x)
            self.metrics.append(dict(metrics, png_s=sent-t, rpc_s=received-sent,
                                     upload_bytes=sum(map(len, payload))))
        return np.concatenate(chunks)


BACKENDS = {"local_cpu": LocalCPUPhikonBackend, "onnx_cpu": ONNXCPUPhikonBackend,
            "modal_gpu": ModalGPUPhikonBackend}


class AttentionMILHead:
    """Fixed, untrained attention pooling for visualization only."""
    def __init__(self):
        rng = np.random.default_rng(42)
        self.projection = rng.standard_normal((1024, 32)) / 32
        self.query = rng.standard_normal(32) / np.sqrt(32)
        self.readout = rng.standard_normal(1024) / 32

    def __call__(self, embeddings):
        x = np.asarray(embeddings, dtype=np.float64)
        if x.ndim != 2 or x.shape[1] != 1024 or not len(x) or not np.isfinite(x).all():
            raise ValueError("Expected finite, nonempty [N, 1024] embeddings")
        x = (x - x.mean(axis=1, keepdims=True)) / (x.std(axis=1, keepdims=True) + 1e-6)
        logits = np.tanh(x @ self.projection) @ self.query
        weights = np.exp(logits - logits.max())
        weights /= weights.sum()
        pooled = weights @ x
        return float(1 / (1 + np.exp(-(pooled @ self.readout)))), weights
