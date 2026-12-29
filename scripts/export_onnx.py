"""Export the cached FP32 Phikon-v2 CLS encoder as a single ONNX file."""
import json
from pathlib import Path
from time import perf_counter

import onnx
import torch
from transformers import AutoModel

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "artifacts/models/phikon_v2.onnx"


class CLS(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = AutoModel.from_pretrained(
            ROOT / ".cache/phikon-v2", local_files_only=True, use_safetensors=True
        ).cpu().float()

    def forward(self, pixel_values):
        return self.encoder(pixel_values=pixel_values).last_hidden_state[:, 0, :]


def main():
    DEST.parent.mkdir(parents=True, exist_ok=True)
    model = CLS().eval()
    sample = torch.zeros(2, 3, 224, 224)
    tmp = DEST.with_suffix(".tmp.onnx")
    start = perf_counter()
    with torch.no_grad():
        torch.onnx.export(
            model, (sample,), tmp, dynamo=True, external_data=False, opset_version=20,
            input_names=["pixel_values"], output_names=["cls_embedding"],
            dynamic_shapes=({0: torch.export.Dim("batch", min=1)},),
        )
    elapsed = perf_counter() - start
    onnx.checker.check_model(str(tmp))
    tmp.replace(DEST)
    info = dict(file=DEST.name, size_bytes=DEST.stat().st_size, export_s=round(elapsed, 6))
    DEST.with_suffix(".json").write_text(json.dumps(info, indent=2) + "\n")
    print(info)


if __name__ == "__main__":
    main()
