# Rendering on ComfyUI

Turning finished prompt text into a file: the graph, the queue loop, the batch format, and the failure table. Read this when the user wants the image rendered, or asks why a render failed on the server side. Prompt content, sampler values, sizes and aspect ratios come from `SKILL.md` and the route references; the files and their folders are in `references/comfyui-install.md`.

## The graph

Ten nodes. `assets/krea2-turbo.txt2img.json` is this graph; `POST` it as-is with the prompt, seed and size swapped in. API format is a flat dict, `node_id -> {class_type, inputs}`, and a link is `["node_id", slot]`.

| Node | Class | Inputs that matter |
|---|---|---|
| Model | `UNETLoader` | `unet_name`, `weight_dtype: default`. A `.gguf` file needs `UnetLoaderGGUF`, which takes `unet_name` alone |
| Encoder | `CLIPLoader` | `clip_name`, `type: krea2` |
| VAE | `VAELoader` | `vae_name` |
| Shift | `ModelSamplingAuraFlow` | `shift`, on the model branch before the sampler |
| Positive | `CLIPTextEncode` | `text`, the prompt |
| Negative | `ConditioningZeroOut` | fed from the positive, since the negative branch is inert here |
| Latent | `EmptyLatentImage` | `width`, `height`, `batch_size: 1` |
| Sampler | `KSampler` | `seed`, `steps: 8`, `cfg: 1.0`, `euler`, `beta`, `denoise: 1.0` |
| Decode | `VAEDecode` | the same VAE |
| Save | `SaveImage` | `filename_prefix` |

Slots, when a wiring error names one: `UnetLoaderGGUF` and `UNETLoader` output `MODEL` at slot 0, `CLIPLoader` `CLIP` at 0, `VAELoader` `VAE` at 0, `LoraLoaderModelOnly` `MODEL` at 0, `LoraLoader` `CLIP` at slot 1.

Four wiring rules that fail loudly when broken:

- **A LoRA is a pair of nodes.** `LoraLoaderModelOnly` carries the weights on the model branch, in order, before the shift node; a sibling `LoraLoader` carries the trigger words on the clip branch with `strength_model: 0.0` and `strength_clip` set to the same strength, its `model` input taken from the unet loader and its `clip` input from the previous `LoraLoader` or from `CLIPLoader`. The last clip node feeds every text encode. One `LoraLoader` carrying both branches throws `tuple index out of range` at validation, which is the whole reason for the pair, and a graph with only the model node silently loses the trigger words. `assets/krea2-turbo-lora.txt2img.json` and `scripts/render.py` both emit the pair.
- **A reference image replaces the text encoder.** `TextEncodeQwenImageEditPlus` takes `image1` to `image3` and drops `CLIPTextEncode`; the style route also connects `vae` and adds `FluxKontextMultiReferenceLatentMethod`. Both routes are wired in `assets/krea2-turbo-reference-vision.json` and `assets/krea2-turbo-reference-style.json`, and explained in `references/reference-images.md`.
- **A masked edit needs the Ostris patch.** `assets/krea2-turbo-inpaint.json` has it; the prompt rules stay in `references/inpainting.md`.
- **Rebuild the graph instead of hand-editing ids.** The scripts below emit every one of these graphs, and `python3 scripts/render.py --write-assets assets` regenerates the shipped copies, so a wiring fix lands in one place.

## The queue loop

Four HTTP calls, in order. Check, queue, poll, fetch.

```bash
curl -s http://127.0.0.1:8188/system_stats                      # 1. up?
curl -s -X POST http://127.0.0.1:8188/prompt \
  -H 'Content-Type: application/json' -d @graph.json            # 2. {"prompt": {...}} -> prompt_id
curl -s http://127.0.0.1:8188/history/$PROMPT_ID                # 3. poll until outputs carry images
curl -s "http://127.0.0.1:8188/view?filename=$FILE&type=output&subfolder=" -o out.png   # 4. fetch
```

`POST /prompt` returns `node_errors` on a bad class, a missing required input or a filename the loader does not list, and queues nothing in that case; a graph that validates starts rendering immediately, so treat it as a queue call whose rejection names the node and the input.

**Read the webp, never the png.** A 1152x1536 png is 2 to 4 MB, and that lands in an agent's context on every later request; the same frame as webp is around 150 KB. `scripts/render.py` writes both and `scripts/comfy.py` holds the conversion, so the rule for an agent session is one line: look at the `.webp`.

Every png carries its own graph in the `tEXt` prompt chunk, so a delivered file can be re-queued byte-identically and a lost graph can be recovered from the render.

## The scripts

Python 3, stdlib only, plus Pillow for the image helpers. Every script takes `--help`, prints one failure line with the fix, and takes `--base` (default `http://127.0.0.1:8188`, or `$COMFY_URL`). Run them from the skill directory, or by absolute path, because they import each other.

| Script | What it does |
|---|---|
| `scripts/comfy.py` | health check only: prints the server version and exits |
| `scripts/render.py` | one prompt or a scenes file: build, queue, wait, download, webp |
| `scripts/inpaint.py` | masked edit through the Ostris stack, or stock masked img2img |
| `scripts/mask.py` | black-filled source plus white-on-black mask, from a box or a YOLO detection |
| `scripts/compose.py` | cut slices onto a plate, and paste a zoomed render back into its parent |
| `scripts/cutout.py` | matte a plain-paper render into a transparent figure |
| `scripts/contact_sheet.py` | thumbnail grid of a batch, for picking a seed |
| `scripts/snapshot_schema.py` | rewrite the offline schema fixture from a live server |

A single frame:

```bash
python3 scripts/render.py --prompt "A photograph of ..." --size 928x1152 --seed 424242
```

The defaults are the recommended settings: 8 steps, CFG 1.0, `euler`, `beta`, shift 4.0, the fp8_scaled turbo model. `--shift 1.15` gives the compact, grainier build, `--no-shift` leaves the checkpoint's own value alone, and `--lora name.safetensors:0.8` adds a LoRA pair (model and clip branch, wired as the rule above says). Files land in `--out-dir` (default `renders`), named by `--prefix` and the server's counter, with a `.webp` beside each png.

Two hatches that end a run without a readable frame, so use them on purpose: `--no-wait` queues and prints the `prompt_id` for you to poll on `/history` yourself, and `--no-webp` keeps the png alone, which is 2 to 4 MB per read and makes `--max-edge` a no-op.

## A batch of scenes

`--scenes` renders a list in one pass and writes `manifest.json`. One object per frame:

```json
[{ "name": "diner-01", "prompt": "A photograph of a woman in a diner at 2am ...", "seed": 424242,
   "size": "928x1152", "shift": 4.0 }]
```

Keys: `name` (the output prefix), `prompt`, `seed` (an integer), and optionally `size`, `width`/`height`, `shift`, `negative`, `loras` (a list), `refs` (a list of image paths), `ref_mode` (`vision` or `style`), `layout_split`, `layout_prompt`, `out`. Any other key is refused, since a typo would otherwise be ignored in silence.

```bash
python3 scripts/render.py --scenes scenes.json --out-dir renders
python3 scripts/render.py --scenes scenes.json --only diner-01      # just this frame, same seed
```

`--only` narrows the batch and keeps the scene's own seed, so the frame comes back byte-identical; to get a different draw, edit the seed in the file. A worked file is `examples/scenes.json`, and `--dry-run` prints the graphs with no server at all, which is the cheap way to check a scenes file before spending GPU time.

The whole list is queued before the first one is fetched, so the GPU stays busy while the script polls.

## A seed sweep

Four seeds on one prompt is the cheapest way to tell a prompt defect from a bad draw, and the contact sheet is how to look at four frames at once:

```bash
for seed in 424242 771 9001 31337; do
  python3 scripts/render.py --prompt "$(cat prompt.txt)" --seed $seed --prefix sweep --out-dir renders
done
python3 scripts/contact_sheet.py renders/*.webp -o renders/sheet.webp --cols 2
```

A defect on three or four seeds belongs to the prompt; on one or two, keep the clean seed. Iterate the way `SKILL.md`, "Every prompt" says: one field per run, on a held seed.

## Reference images

`--ref` uploads a local file and wires it into the encoder, up to three:

```bash
python3 scripts/render.py --prompt "Keep the same woman from Picture 1, now in a greenhouse ..." \
  --ref sheet.webp --layout-split 0.25
```

`--ref-mode style` switches to the reference-latent route and loads `krea2_style_reference` at 1.0. Prompt shape and the failure table live in `references/reference-images.md`.

## Masked edits

Three steps, each one a script: build the mask pair, render the edit, paste the result back.

```bash
python3 scripts/mask.py photo.webp --box 0.42,0.18,0.68,0.52 --out-prefix shirt --out-dir work
python3 scripts/inpaint.py --prompt "The whole finished frame, described ..." \
  --image work/shirt-masked.webp --size 864x1152 --seed 424242 --prefix shirt
python3 scripts/compose.py --parent photo.webp --detail renders/shirt_00001_.png \
  --crop 0.42,0.18,0.68,0.52 --mask work/shirt-mask.png --out fixed.png
```

`mask.py --detect face` draws the box with a YOLO detector instead of a fraction, and prints a suggested `--crop`. The edit pass caps at one megapixel, so a crop-and-composite is the route to more detail. What a mask can and cannot do is in `references/inpainting.md`.

## Cutting and composing

`cutout.py` mattes a figure rendered on plain paper; `compose.py` places cut figures on a canvas, or pastes a zoomed render back into its parent. Layers take the same keys in both:

| Key | Meaning |
|---|---|
| `src` | the image, relative to the layout file |
| `x`, `anchor_x` | left edge as a canvas-width fraction or pixels, anchored `left` (default), `center` or `right` |
| `baseline` | bottom edge as a canvas-height fraction or pixels, which also implies `anchor_y: bottom` |
| `y`, `anchor_y` | the other vertical form: `top`, `center` or `bottom` |
| `height`, `width` | canvas fraction or pixels; `width` overrides `height` |
| `rotate`, `flip`, `opacity` | degrees, mirror, 0 to 1 |
| `shadow` | `true` for a contact shadow at the baseline, or an object with `opacity`, `width`, `height`, `blur`, `offset_x`, `colour` |

A prop that already has a painted shadow sets `shadow: false`. Put every baseline on the set's floor line: the render owns the perspective, the composer does not.

`cutout.py` dials: `--threshold 70` for textured paper or a pale glow around the object, the default 38 for flat paper (a speckled halo means the glow sits farther from the paper tone than the threshold, so raise it); `--shadow-band N` drops a painted ground shadow and eats a hatched tail with it, so check the silhouette afterwards; `--fill-holes` removes an enclosed paper island while keeping garment whites opaque.

For a character matte, a rembg pass with `isnet-anime` beats any threshold: it treats the paper between the legs and under the arms as background, so there is no enclosed island to chase and no light rim. Defringe against the paper before thresholding the alpha, save losslessly, and add a pale outline for a dark page.

## Sizes

Both edges divisible by 16, and `scripts/comfy.py` refuses anything else with one line naming the fix. The ratios and typical sizes live in `references/krea2-core.md`, "Resolution table": pick the ratio the scene is shaped for, take a size from that row, and round both edges up to a multiple of 16 where the row gives one that fails the check (`1920x1080` and `1080x1920` both do; the 16:9 size to use is `2048x1152`). Native is 2048 on the long edge; below about one megapixel the model starts repeating detail. A wide scene squeezed into a tall frame invites artifacts.

## When a render fails

| Symptom | Cause | Fix |
|---|---|---|
| HTTP 400, `Required input is missing: weight_dtype` | `UNETLoader` given only `unet_name` | add `weight_dtype: default`, or use `UnetLoaderGGUF` for a `.gguf` |
| HTTP 400, `value not in list` | the model or LoRA file is not installed under that name | check the folder in `references/comfyui-install.md`, restart ComfyUI |
| HTTP 400, `invalid class type` | a custom node pack is missing or failed to import | install the pack, restart, re-check `/object_info` |
| `tuple index out of range` at validation | one `LoraLoader` carrying both branches | use the two-node pair from the wiring rules above; `scripts/render.py` emits it |
| Empty output, no image in `/history` | the sampler output is black or the SaveImage node is disconnected | check the graph ends at `SaveImage` with `VAEDecode` wired in |
| The poll never ends | a queue that is waiting on a huge model load | raise `--timeout`, check the server log |
| The user cannot see the image you describe | you read the png, or no file at all | read the webp, and print the path |

A frame that arrived and looks wrong is a settings problem: noise, oversaturation, a wrong-looking colour or mushy detail all have a row in `references/comfyui-setup.md`, "Troubleshooting".
