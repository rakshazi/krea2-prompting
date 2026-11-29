#!/usr/bin/env python3
"""Masked edit on Krea 2: the Ostris edit stack, or stock masked img2img for other checkpoints."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comfy
import compose
import mask as masks
import render

EDIT_LORA = "krea2_inpaint_edit_v2_17500.safetensors"


def loaders(unet, encoder, vae):
    """The three loader nodes every krea2-prompting graph starts from."""
    node = "UnetLoaderGGUF" if str(unet).endswith(".gguf") else "UNETLoader"
    graph = {
        "1": {"class_type": node, "inputs": {"unet_name": unet}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": encoder, "type": "krea2"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": vae}},
    }
    if node == "UNETLoader":
        graph["1"]["inputs"]["weight_dtype"] = "default"
    return graph


def lora_chain(graph, model, specs):
    """Chain LoraLoaderModelOnly nodes onto the model branch, in order."""
    for index, (name, strength) in enumerate(specs):
        node_id = str(20 + index)
        graph[node_id] = {"class_type": "LoraLoaderModelOnly",
                          "inputs": {"lora_name": name, "strength_model": strength, "model": model}}
        model = [node_id, 0]
    return model


def shifted(graph, model, shift, node_id="4"):
    """Add ModelSamplingAuraFlow, the shift dial, when a shift is asked for."""
    if shift is None:
        return model
    graph[node_id] = {"class_type": "ModelSamplingAuraFlow", "inputs": {"shift": shift, "model": model}}
    return [node_id, 0]


def build_edit(prompt, image, width, height, seed, negative=None, steps=render.STEPS, cfg=render.CFG,
               sampler=render.SAMPLER, scheduler=render.SCHEDULER, shift=render.SHIFT,
               unet=render.UNET, encoder=render.ENCODER, vae=render.VAE, loras=(),
               lora_strength=1.0, prefix="krea2-edit"):
    """The edit graph: adapter LoRA, Ostris model patch, edit encoder, no CLIPTextEncode."""
    graph = loaders(unet, encoder, vae)
    model = lora_chain(graph, ["1", 0], [(EDIT_LORA, lora_strength)] + render.lora_specs(list(loras)))
    model = shifted(graph, model, shift)
    graph["5"] = {"class_type": "Krea2OstrisEditModelPatch", "inputs": {"kv_cache": True, "model": model}}
    graph["6"] = {"class_type": "LoadImage", "inputs": {"image": image}}
    graph["7"] = {"class_type": "TextEncodeKrea2OstrisEdit", "inputs": {
        "clip": ["2", 0], "vae": ["3", 0], "image1": ["6", 0], "prompt": prompt}}
    graph["8"] = ({"class_type": "TextEncodeKrea2OstrisEdit", "inputs": {
        "clip": ["2", 0], "vae": ["3", 0], "image1": ["6", 0], "prompt": negative}}
                  if negative else {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["7", 0]}})
    graph["9"] = {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}}
    graph["10"] = {"class_type": "KSampler", "inputs": {
        "seed": seed, "steps": steps, "cfg": cfg, "sampler_name": sampler, "scheduler": scheduler,
        "denoise": 1.0, "model": ["5", 0], "positive": ["7", 0], "negative": ["8", 0], "latent_image": ["9", 0]}}
    graph["11"] = {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["3", 0]}}
    graph["12"] = {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["11", 0]}}
    return graph


def build_native(prompt, image, mask, width, height, seed, negative=None, denoise=0.85,
                 steps=render.STEPS, cfg=render.CFG, sampler=render.SAMPLER, scheduler=render.SCHEDULER,
                 shift=render.SHIFT, unet=render.UNET, encoder=render.ENCODER, vae=render.VAE,
                 loras=(), prefix="krea2-inpaint"):
    """Stock masked img2img pasted back through the mask; a dead end on Krea 2, useful elsewhere."""
    graph = loaders(unet, encoder, vae)
    graph["4"] = {"class_type": "LoadImage", "inputs": {"image": image}}
    graph["5"] = {"class_type": "LoadImageMask", "inputs": {"image": mask, "channel": "red"}}
    graph["6"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["4", 0], "vae": ["3", 0]}}
    graph["7"] = {"class_type": "SetLatentNoiseMask", "inputs": {"samples": ["6", 0], "mask": ["5", 0]}}
    graph["8"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": prompt}}
    graph["9"] = ({"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": negative}}
                  if negative else {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["8", 0]}})
    model = shifted(graph, lora_chain(graph, ["1", 0], render.lora_specs(list(loras))), shift, node_id="19")
    graph["10"] = {"class_type": "KSampler", "inputs": {
        "seed": seed, "steps": steps, "cfg": cfg, "sampler_name": sampler, "scheduler": scheduler,
        "denoise": denoise, "model": model, "positive": ["8", 0], "negative": ["9", 0], "latent_image": ["7", 0]}}
    graph["11"] = {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["3", 0]}}
    graph["12"] = {"class_type": "ImageCompositeMasked", "inputs": {
        "destination": ["4", 0], "source": ["11", 0], "mask": ["5", 0], "x": 0, "y": 0,
        "resize_source": False}}
    graph["13"] = {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["12", 0]}}
    return graph


def parse_args():
    parser = argparse.ArgumentParser(
        description="Masked edit on Krea 2 through ComfyUI.",
        epilog="Prepare the pair first: python3 scripts/mask.py IMAGE --box 0.4,0.2,0.7,0.5 --out-prefix fix")
    parser.add_argument("--prompt", required=True, help="the whole finished frame as it should end up")
    parser.add_argument("--image", required=True, help="the black-filled source: a local path, or an input name")
    parser.add_argument("--mask", help="white-on-black mask png, native route only")
    parser.add_argument("--native", action="store_true", help="stock masked img2img instead of the edit stack")
    parser.add_argument("--negative", help="second edit-encoder prompt; zeroed without it")
    parser.add_argument("--size", help="WxH, both multiples of 16; the edit pass caps at one megapixel")
    parser.add_argument("--seed", type=int, default=424242)
    parser.add_argument("--steps", type=int, default=render.STEPS)
    parser.add_argument("--cfg", type=float, default=render.CFG)
    parser.add_argument("--sampler", default=render.SAMPLER)
    parser.add_argument("--scheduler", default=render.SCHEDULER)
    parser.add_argument("--denoise", type=float, default=0.85, help="native route only")
    parser.add_argument("--shift", type=float, default=render.SHIFT)
    parser.add_argument("--no-shift", action="store_true")
    parser.add_argument("--lora", action="append", help="extra NAME:STRENGTH after the edit adapter")
    parser.add_argument("--lora-strength", type=float, default=1.0, help="the edit adapter's strength")
    parser.add_argument("--unet", default=render.UNET)
    parser.add_argument("--encoder", default=render.ENCODER)
    parser.add_argument("--vae", default=render.VAE)
    parser.add_argument("--prefix", default="krea2-edit")
    parser.add_argument("--out-dir", default="renders")
    parser.add_argument("--base", help=f"ComfyUI URL, default {comfy.DEFAULT_BASE} or $COMFY_URL")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--composite", help="paste the result back into this full frame")
    parser.add_argument("--crop", help="fractional x0,y0,x1,y1 the edit was cropped from")
    parser.add_argument("--erode", type=int, default=2, help="px to contract the paste mask, killing the halo")
    parser.add_argument("--feather", type=int, default=1)
    parser.add_argument("--out", help="composited output path")
    parser.add_argument("--dry-run", action="store_true", help="print the graph and stop")
    parser.add_argument("--save-graph")
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        base = comfy.base_url(args.base)
        local = Path(args.image)
        image = comfy.upload(base, local) if local.is_file() else args.image
        mask = args.mask
        local_mask = Path(mask) if mask and Path(mask).is_file() else None
        if local_mask:
            mask = comfy.upload(base, local_mask)
        if args.size:
            size = comfy.parse_size(args.size)
        else:
            size = masks.image_size(local) if local.is_file() else None
            if not size:
                comfy.fail("--size is required when --image is a name the server already has. Fix: pass --size 864x1152")
        shift = None if args.no_shift else args.shift
        common = dict(seed=args.seed, negative=args.negative, steps=args.steps, cfg=args.cfg,
                      sampler=args.sampler, scheduler=args.scheduler, shift=shift, unet=args.unet,
                      encoder=args.encoder, vae=args.vae, loras=args.lora or (), prefix=args.prefix)
        if args.native:
            if not mask:
                comfy.fail("--native needs --mask. Fix: run scripts/mask.py first, then pass its -mask.png")
            graph = build_native(args.prompt, image, mask, *size, denoise=args.denoise, **common)
        else:
            graph = build_edit(args.prompt, image, *size, lora_strength=args.lora_strength, **common)
        if args.save_graph:
            Path(args.save_graph).write_text(json.dumps(graph, indent=1) + "\n")
        if args.dry_run:
            print(json.dumps(graph, indent=1))
            return 0
        print(f"ok {base}: {comfy.describe(comfy.check(base))}")
        prompt_id = comfy.queue(base, graph)
        print(f"queued {args.prefix} {prompt_id}")
        files = comfy.download(base, comfy.wait(base, prompt_id, timeout=args.timeout), args.out_dir)
        for path in files:
            print(f"rendered {comfy.shrink(path, max_edge=1024)}")
        if args.composite:
            if not args.crop:
                comfy.fail("--composite needs --crop. Fix: --crop 0.4,0.2,0.7,0.5")
            crop = tuple(float(value) for value in args.crop.split(","))
            compose.paste(args.composite, files[0], crop,
                          mask=local_mask,
                          out=args.out or "composited.png", erode=args.erode, feather=args.feather)
        return 0
    except comfy.Fail as error:
        print(f"fail: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
