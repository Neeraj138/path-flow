# Phikon-v2 for Pathflow

## What goes in and what comes out?

[Owkin’s Phikon-v2](https://huggingface.co/owkin/phikon-v2) is a histology image encoder. Give it one tissue image, called a **tile**, and it produces **1,024 numbers** summarizing visual patterns in that tile. This vector is called an embedding. You can compare embeddings to find similar tissue, or train a classifier on embeddings paired with labels. The encoder itself gives you no diagnosis, class probabilities, or segmentation mask.

For example, 100 tiles from one slide produce a **100 × 1,024** matrix. A slide-level prediction requires a separate aggregation step and a trained prediction head.

### Preparing the image

- **Already have a tile?** Start with an 8-bit RGB image, ideally 224 × 224 pixels at about 20× magnification, matching the pretraining scale. A PNG, JPEG, or single-tile TIFF decoded with Pillow works.
- **Have a whole-slide image (WSI)?** Read small regions at the chosen scale, discard mostly blank regions, and process tissue tiles in batches. Shrinking the entire slide to 224 pixels loses cellular detail. Record the slide resolution in microns per pixel when available. Resizing alone cannot recover the physical scale.
- **Use the supplied processor.** It converts to RGB, resizes the shortest side to 224, center-crops to 224 × 224, divides by 255, then normalizes each RGB channel. The means are [0.485, 0.456, 0.406] and standard deviations are [0.229, 0.224, 0.225]. Avoid scaling twice. A rectangular input will lose its outer edges. See the [processor settings](https://huggingface.co/owkin/phikon-v2/blob/main/preprocessor_config.json).

### How the architecture produces the embedding

Owkin used **DINOv2**, a self-supervised training method, to teach a large Vision Transformer (ViT-L/16) from roughly 450 million histology tiles in PANCAN-XL. During training, a student network learned to match a teacher’s representations across different views of tissue. This let the model learn visual patterns without a diagnostic label for each tile. See the [Phikon-v2 paper](https://arxiv.org/abs/2409.09173).

The **16** in ViT-L/16 means each internal patch is 16 × 16 pixels. A 224 × 224 tile therefore contains 14 × 14 = 196 patches. The model adds a summary token called CLS. Across 24 transformer blocks, attention lets each token incorporate information from other parts of the tile.

| Stage | Shape for a batch of B tiles | Meaning |
|---|---|---|
| Processor output, `pixel_values` | `[B, 3, 224, 224]` | RGB channels first |
| Encoder output, `last_hidden_state` | `[B, 197, 1024]` | One summary token and 196 patch tokens per tile |
| `last_hidden_state[:, 0, :]` | `[B, 1024]` | Tile embedding used in Owkin’s example |
| `last_hidden_state[:, 1:, :]` | `[B, 196, 1024]` | Spatial features for a separate localization or segmentation model |

The [checkpoint configuration](https://huggingface.co/owkin/phikon-v2/blob/main/config.json) specifies 16 attention heads per block, hidden width 1,024, a 4,096-wide feed-forward layer, GELU activation, and zero dropout. These dimensions are fixed by the trained weights. Batch size, precision, feature selection, and which weights are trainable are runtime or training choices.

## Will it run on this laptop?

| Local hardware observed | What it means for Pathflow |
|---|---|
| AMD Ryzen 5 7640U, 6 cores / 12 threads | Small-batch FP32 inference is feasible. |
| 30 GiB usable RAM, about 23 GiB available at inspection | Plenty of headroom for a small batch. Stream slide regions to keep memory bounded. |
| Integrated Radeon 760M, no NVIDIA GPU detected | The usual NVIDIA CUDA path is unavailable locally. This estimate assumes CPU execution. |
| About 513 GiB free on the project drive | The checkpoint fits easily. Whole-slide storage depends on image count and compression. |

The model has roughly 300 million parameters. The [FP32 weights](https://huggingface.co/owkin/phikon-v2/blob/main/model.safetensors) occupy **1.21 GB** on disk. Runtime memory also includes PyTorch, temporary tensors, and decoded images. See the [Step 1 CPU benchmark](STEP_01_CPU_BENCHMARK.md) for measured performance.

**Storage example.** Each FP32 CLS vector takes 1,024 × 4 bytes = 4 KiB. For 10,000 tiles, that is about 39 MiB before metadata. Saving all 197 tokens instead would take about 7.5 GiB.

## Execution options

| Environment | Capabilities and limits |
|---|---|
| Local CPU | FP32 inference fits comfortably in available RAM for small batches. Processing time scales with the number of tiles. |
| [Google Colab](https://colab.research.google.com/) GPU | A CUDA GPU such as a T4 has enough memory for small-batch inference. FP16 can reduce memory use. [GPU availability, device type, and session limits vary](https://research.google.com/colaboratory/faq.html). |
| Rented GPU VM | Allows selection of GPU memory and runtime duration. Cost depends on the provider, hardware, storage, and time used. |
| [Hugging Face Jobs](https://huggingface.co/owkin/phikon-v2) | Managed compute for batch inference or fine-tuning without maintaining a local GPU. |

### Memory requirements by mode

- **Frozen inference** needs the model weights, intermediate tensors, and input buffers. FP32 weights occupy about 1.21 GB. Converting all weights to FP16 or BF16 would reduce weight storage to about 0.61 GB, excluding runtime overhead.
- **LoRA fine-tuning** keeps the original weights frozen and trains small adapter matrices. It still needs memory for training activations. Owkin links to a [Colab implementation](https://colab.research.google.com/drive/1zjxscEBgpizHBCwMy-aNz2916AVdB642).
- **Full fine-tuning** also requires gradients and optimizer state for the entire encoder. It is substantially more compute-intensive and likely impractical on this laptop’s CPU for large datasets.

**License.** Owkin lists a [non-commercial license](https://huggingface.co/owkin/phikon-v2/blob/main/LICENSE.pdf).
