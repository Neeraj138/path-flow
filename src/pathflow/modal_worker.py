"""Private Modal RPC worker. Deploy with modal deploy src/pathflow/modal_worker.py."""
import modal

app = modal.App("pathflow-phikon-gpu")
volume = modal.Volume.from_name("pathflow-model-cache", create_if_missing=True)
image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("torch==2.8.0", "transformers==4.57.6", "pillow==13.0.0", "numpy==2.6.0")
    .env({"HF_HOME": "/cache"})
)


@app.cls(image=image, gpu="L4", scaledown_window=45, max_containers=1,
         timeout=180, volumes={"/cache": volume})
class PhikonL4Worker:
    @modal.enter()
    def load(self):
        import time
        import uuid
        import torch
        from transformers import AutoImageProcessor, AutoModel

        self.gpu = torch.cuda.get_device_name(0)
        if self.gpu != "NVIDIA L4":
            raise RuntimeError(f"Expected NVIDIA L4, got {self.gpu}")
        self.instance = uuid.uuid4().hex
        self.calls = 0
        start = time.perf_counter()
        model_id = "owkin/phikon-v2"
        self.processor = AutoImageProcessor.from_pretrained(model_id, use_fast=False)
        self.model = AutoModel.from_pretrained(
            model_id, torch_dtype=torch.float16, use_safetensors=True
        ).to("cuda").eval()
        volume.commit()
        torch.cuda.synchronize()
        self.load_s = time.perf_counter() - start

    @modal.method()
    def embed_batch(self, tiles_png_bytes: list[bytes], batch_size: int = 32):
        import io
        import time
        import torch
        from PIL import Image

        started = time.perf_counter()
        if not tiles_png_bytes or batch_size < 1:
            raise ValueError("Expected tiles and a positive batch size")
        self.calls += 1
        torch.cuda.reset_peak_memory_stats()
        outputs = []
        gpu_s = 0.0
        with torch.inference_mode():
            for i in range(0, len(tiles_png_bytes), batch_size):
                images = []
                for raw in tiles_png_bytes[i:i+batch_size]:
                    with Image.open(io.BytesIO(raw)) as tile:
                        if tile.size != (224, 224) or tile.format != "PNG":
                            raise ValueError("Expected 224x224 PNG")
                        images.append(tile.convert("RGB"))
                pixels = self.processor(images=images, return_tensors="pt").pixel_values
                pixels = pixels.to("cuda", dtype=torch.float16)
                begin = torch.cuda.Event(enable_timing=True)
                end = torch.cuda.Event(enable_timing=True)
                begin.record()
                cls = self.model(pixel_values=pixels).last_hidden_state[:, 0, :]
                end.record()
                end.synchronize()
                if not cls.is_cuda or cls.dtype != torch.float16:
                    raise RuntimeError("Expected CUDA FP16 encoder output")
                gpu_s += begin.elapsed_time(end) / 1000
                outputs.append(cls.float().cpu())
        matrix = torch.cat(outputs).numpy()
        data = matrix.tobytes()
        return data, matrix.shape, dict(
            gpu_name=self.gpu, gpu_inference_s=gpu_s,
            peak_vram_gb=torch.cuda.max_memory_allocated()/1e9,
            ms_per_tile_gpu=gpu_s*1000/len(matrix), instance=self.instance,
            call=self.calls, model_load_s=self.load_s, server_s=time.perf_counter()-started,
        )
