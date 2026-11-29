# ComfyUI Install and the Krea 2 File Set

Getting ComfyUI up, putting the Krea 2 weights where the loaders look for them, and downloading a LoRA. Read this before the first render, or when a loader reports a model as missing. Graph wiring and the queue loop are in `references/rendering.md`; sampler values are in the settings table of `SKILL.md`.

## Install

Any of three routes works; the models section below is the same for all of them.

- **Desktop app.** Download from [comfy.org](https://www.comfy.org/download), install, let it create its instance. Simplest on Windows and macOS.
- **Portable build.** Unpack the release archive and run the launcher script inside it. Windows-only, nothing to install, a folder you can move.
- **Manual.** `git clone https://github.com/comfyanonymous/ComfyUI`, then `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`, and start it with `.venv/bin/python main.py`. Use Python 3.12 or newer. On an AMD card install ROCm torch first, on NVIDIA the CUDA wheel; the ComfyUI README carries the current index URLs.

Two flags earn their place: `--listen 0.0.0.0` to reach the server from another machine, and `--output-directory /path/to/out` when the default output dir is on a small disk. Everything else is optional.

A server that is up answers this in under a second:

```bash
curl -s -m 3 -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8188/system_stats   # 200 means up
```

`000` means nothing is listening: start the app, or check the port. `scripts/comfy.py` does the same check and names the fix.

## Where the files go

Every folder below sits in the ComfyUI install root's `models/` directory, except the shared tree in the last row. A loader lists only what it finds in its own folder, so a model in the wrong folder reads as missing.

| Kind | Folder | Loader that reads it |
|---|---|---|
| Diffusion models | `models/diffusion_models/` | `UNETLoader`, or `UnetLoaderGGUF` for a `.gguf` |
| Text encoders | `models/text_encoders/` | `CLIPLoader` with type `krea2` |
| VAE | `models/vae/` | `VAELoader` |
| LoRAs | `models/loras/` | `LoraLoaderModelOnly`, `LoraLoader` |
| Bundled checkpoints | `models/checkpoints/` | `CheckpointLoaderSimple` |
| Upscale models | `models/upscale_models/` | `UpscaleModelLoader` |
| Face and hand detectors | `models/ultralytics/bbox/` | `UltralyticsDetectorProvider` |

To keep one copy of the weights across several ComfyUI installs, point every install at a shared tree with `--extra-model-paths-config extra_model_paths.yaml`:

```yaml
krea2_shared:
  base_path: /path/to/models
  diffusion_models: diffusion_models
  text_encoders: text_encoders
  vae: vae
  loras: loras
  ultralytics: ultralytics
```

New files are invisible to a running server until its loader lists rescan: restart ComfyUI, or reboot it over HTTP with `POST /api/v2/manager/reboot` on builds that expose that route.

## The Krea 2 file set

Official weights live at `huggingface.co/Comfy-Org/Krea-2`, public and ungated. Sizes are the real file sizes.

| File | Folder | Size | Why |
|---|---|---|---|
| `krea2_turbo_fp8_scaled.safetensors` | `diffusion_models/` | 13.1 GB | The 8-step distilled model. **Start here.** |
| `krea2_turbo_bf16.safetensors` | `diffusion_models/` | 26.3 GB | Same model at full precision; needs the VRAM to hold it |
| `krea2_turbo_nvfp4.safetensors` | `diffusion_models/` | 7.7 GB | Smallest turbo build; Blackwell cards only |
| `krea2_raw_fp8_scaled.safetensors` | `diffusion_models/` | 13.1 GB | Undistilled RAW, for training LoRAs and slow exploration |
| `qwen3vl_4b_fp8_scaled.safetensors` | `text_encoders/` | 5.2 GB | The Qwen3-VL encoder that reads prose and images |
| `qwen3vl_4b_bf16.safetensors` | `text_encoders/` | 8.9 GB | Same encoder at full precision, for a build that errors on image inputs |
| `qwen_image_vae.safetensors` | `vae/` | 0.25 GB | The official VAE. Use it everywhere |
| `krea2_style_reference.safetensors` | `loras/` | 0.46 GB | Opens the reference-latent route in `references/reference-images.md` |
| `krea2_inpaint_edit_v2_17500.safetensors` | `loras/` | 0.46 GB | The masked-edit adapter in `references/inpainting.md` |

The edit adapter is not in the Comfy-Org repo: it ships at `huggingface.co/Cierpliwy/krea2-inpaint-edit`, and `v2_512/inpaint_p1_512_v2_000017500.safetensors` there is the same weights under another name, so one of the two is enough.

Optional extras from the same repo, for style anchoring and LoRA testing: `krea2_rainywindow.safetensors`, `krea2_neondrip.safetensors`, `krea2_retroanime.safetensors`, and the watercolor build, each about 0.47 GB, all in `loras/`.

## Download

Plain `curl` needs nothing installed and resumes with `-C -`:

```bash
BASE=https://huggingface.co/Comfy-Org/Krea-2/resolve/main
curl -L -C - -o models/diffusion_models/krea2_turbo_fp8_scaled.safetensors \
  $BASE/diffusion_models/krea2_turbo_fp8_scaled.safetensors
curl -L -C - -o models/text_encoders/qwen3vl_4b_fp8_scaled.safetensors \
  $BASE/text_encoders/qwen3vl_4b_fp8_scaled.safetensors
curl -L -C - -o models/vae/qwen_image_vae.safetensors $BASE/vae/qwen_image_vae.safetensors
```

`pip install huggingface_hub` gives `hf download Comfy-Org/Krea-2 diffusion_models/krea2_turbo_fp8_scaled.safetensors --local-dir models`, which keeps the repo's folder layout and verifies the hash on the way down.

**A LoRA from CivitAI** needs an API key from the site's account settings. Two calls: search, then download. Every request carries `Authorization: Bearer $CIVITAI_KEY`.

- Search: `GET https://civitai.com/api/v1/models?types=LORA&baseModels=Krea%202&nsfw=true&limit=20&query=<term>`. `types` also takes `Checkpoint`, `VAE`, `TextEncoder`, `Upscaler`. A query that returns nothing is too narrow: drop `baseModels` and filter the rows by `modelVersions[].baseModel` yourself.
- Detail: `GET https://civitai.com/api/v1/models/{id}` lists `modelVersions[]`, each with `baseModel`, `version` and `files[]` (`name`, `sizeKB`, `id` as the fileId).
- Download: `GET https://civitai.com/api/download/models/{versionId}?fileId={fileId}` follows a redirect to storage:

  ```bash
  curl -sL --max-time 600 -H "Authorization: Bearer $CIVITAI_KEY" \
    "https://civitai.com/api/download/models/$VERSION_ID?fileId=$FILE_ID" \
    -o models/loras/my-lora.safetensors
  ```

Two habits save a broken install: always pass `--max-time`, because a stalled redirect hangs `curl` forever, and download to a `.part` file, then rename, so a half file never reaches a loader. A good `.safetensors` opens with a JSON header; `head -c 200 file.safetensors` shows it.

A Krea 2 LoRA only works on a Krea 2 checkpoint. An SDXL or Flux LoRA on this model renders mush or fails to load, and that mismatch is the first thing to rule out when a file "does nothing".

## Optional node packs

Install into `custom_nodes/` with `git clone`, then restart; a node pack that fails to import leaves its node classes absent, which surfaces as `invalid class type` at queue time.

The in-app manager is the one installer that can lie about it. `POST /api/v2/manager/queue/task` answers `{"status": "done"}` whether or not it cloned anything, so a pack reports success while `custom_nodes/<pack>/` stays empty and the queue keeps saying `invalid class type`. Judge the install by the log: `curl -s http://127.0.0.1:8188/internal/logs/raw | grep -i "failed to import"` names the pack and the traceback, and the startup block lists every pack that did import. An empty directory or a missing startup line means clone it by hand and restart.

| Pack | Node it adds | Needed for |
|---|---|---|
| `ComfyUI-KJNodes` | `Krea2PromptWeight` | prompt weights and negative weights, `references/comfyui-setup.md` |
| `ComfyUI-Krea2-Ostris-Edit` | `Krea2OstrisEditModelPatch`, `TextEncodeKrea2OstrisEdit` | masked edits, `references/inpainting.md` |
| `ComfyUI-GGUF` | `UnetLoaderGGUF` | a `.gguf` quant instead of a safetensors model |
| `rgthree-comfy` | `Power Lora Loader` | stacking LoRAs by hand in the UI |
| `ComfyUI-Impact-Pack` | `UltralyticsDetectorProvider`, `BboxDetectorSEGS` | `scripts/mask.py --detect face` |

## Verify before you render

Two checks, in order of how fast they fail:

1. **The loader sees the file.** `curl -s http://127.0.0.1:8188/object_info/UNETLoader` lists it under `unet_name` in `input.required`. A file that is on disk but absent here is in the wrong folder, or the server has not rescanned.
2. **The node classes exist.** `curl -s http://127.0.0.1:8188/object_info/<ClassName>` returns the node; an empty object means the pack that provides it is missing.

`POST /prompt` is the queue: it rejects a bad graph with a `node_errors` body naming the input and queues nothing, and one that passes starts rendering at once, so a test frame is the first real render rather than a free probe. `scripts/render.py` prints those `node_errors` in one line when its own queue call is rejected.

`python3 -m unittest discover -s tests` runs the same validation over every shipped graph, and skips itself when no server answers.

## Hardware

Weights are 13 GB at fp8_scaled. Unified-memory and 24 GB cards hold the whole graph; 12 GB and 16 GB cards run it with block offload, slower per frame; below 12 GB expect a minute or more per frame and a low success rate on the bigger sizes. The `nvfp4` build halves the footprint on Blackwell. RAW at 52 steps is about six times the compute of Turbo at 8, so it belongs in training and exploration, one frame at a time.

Typical numbers on one mid-range card at 8 steps: a 1K frame (928x1152) lands in the low minutes, a 2 MP frame in a couple of minutes more, and the first render after a start also pays the model load. Measure your own with one render before committing to a batch of forty.
