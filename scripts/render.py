#!/usr/bin/env python3
"""Build a Krea 2 graph, queue it, wait, download the frame, and write a readable webp."""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comfy

UNET = "krea2_turbo_fp8_scaled.safetensors"
ENCODER = "qwen3vl_4b_fp8_scaled.safetensors"
VAE = "qwen_image_vae.safetensors"
STYLE_LORA = "krea2_style_reference.safetensors"
STEPS, CFG, SAMPLER, SCHEDULER, SHIFT = 8, 1.0, "euler", "beta", 4.0
DEFAULT_SIZE = "928x1152"
SCENE_KEYS = {"name", "prompt", "seed", "width", "height", "shift", "negative", "loras", "refs",
              "ref_mode", "layout_split", "layout_prompt", "out", "size"}
PICTURE_REF = re.compile(r"\s*(?:from\s+)?Picture\s+\d+(?:\s+and\s+Picture\s+\d+)*", re.IGNORECASE)


def strip_pictures(prompt):
    """Drop `Picture N` clauses: the layout pass is text-only and sees no images."""
    return PICTURE_REF.sub("", prompt)


def lora_specs(values):
    """`name:strength` strings to (name, strength), refusing an empty strength."""
    specs = []
    for value in values or []:
        name, _, strength = str(value).rpartition(":")
        if not name:
            name, strength = strength, "1.0"
        try:
            specs.append((name, float(strength)))
        except ValueError:
            comfy.fail(f"--lora wants NAME:STRENGTH, got {value!r}. Fix: --lora my-lora.safetensors:0.8")
    return specs


def build_graph(prompt, width, height, seed, negative=None, steps=STEPS, cfg=CFG, sampler=SAMPLER,
                scheduler=SCHEDULER, shift=SHIFT, unet=UNET, encoder=ENCODER, vae=VAE,
                clip_type="krea2", loras=(), refs=(), ref_mode="vision", layout_split=0,
                layout_prompt=None, prefix="krea2"):
    """The whole txt2img graph as an API-format dict, ready for POST /prompt."""
    if len(refs) > 3:
        comfy.fail(f"{len(refs)} reference images, the encoder takes 3. Fix: one sheet per character")
    if ref_mode not in ("vision", "style"):
        comfy.fail(f"--ref-mode {ref_mode!r}. Fix: vision (identity) or style (identity plus texture)")
    if layout_split and not refs:
        comfy.fail("--layout-split needs a reference image. Fix: add --ref, or drop the split")
    graph = {}
    unet_type = "UnetLoaderGGUF" if str(unet).endswith(".gguf") else "UNETLoader"
    graph["1"] = {"class_type": unet_type, "inputs": {"unet_name": unet}}
    if unet_type == "UNETLoader":
        graph["1"]["inputs"]["weight_dtype"] = "default"
    graph["2"] = {"class_type": "CLIPLoader", "inputs": {"clip_name": encoder, "type": clip_type}}
    graph["3"] = {"class_type": "VAELoader", "inputs": {"vae_name": vae}}
    model, clip = ["1", 0], ["2", 0]

    for index, (name, strength) in enumerate(lora_specs(list(loras) + ([STYLE_LORA] if ref_mode == "style" and refs else []))):
        # Two nodes per LoRA: strength 0 on the clip node's model so trigger words reach the encoder.
        model_id, clip_id = str(20 + index), str(50 + index)
        graph[model_id] = {"class_type": "LoraLoaderModelOnly",
                           "inputs": {"lora_name": name, "strength_model": strength, "model": model}}
        graph[clip_id] = {"class_type": "LoraLoader",
                          "inputs": {"lora_name": name, "strength_model": 0.0,
                                     "strength_clip": strength, "model": ["1", 0], "clip": clip}}
        model, clip = [model_id, 0], [clip_id, 1]

    if shift is not None:
        graph["4"] = {"class_type": "ModelSamplingAuraFlow", "inputs": {"shift": shift, "model": model}}
        model = ["4", 0]

    if refs:
        graph["5"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": clip, "prompt": prompt}}
        if ref_mode == "style":
            graph["5"]["inputs"]["vae"] = ["3", 0]
        for index, name in enumerate(refs, start=1):
            node_id = str(29 + index)
            graph[node_id] = {"class_type": "LoadImage", "inputs": {"image": name}}
            graph["5"]["inputs"][f"image{index}"] = [node_id, 0]
        positive = ["5", 0]
        if ref_mode == "style":
            graph["45"] = {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {
                "conditioning": positive, "reference_latents_method": "index_timestep_zero"}}
            positive = ["45", 0]
        if layout_split:
            graph["40"] = {"class_type": "CLIPTextEncode", "inputs": {
                "clip": clip, "text": layout_prompt or strip_pictures(prompt)}}
            graph["41"] = {"class_type": "PrimitiveFloat", "inputs": {"value": float(layout_split)}}
            graph["42"] = {"class_type": "ConditioningSetTimestepRange", "inputs": {
                "conditioning": ["40", 0], "start": 0.0, "end": ["41", 0]}}
            graph["43"] = {"class_type": "ConditioningSetTimestepRange", "inputs": {
                "conditioning": positive, "start": ["41", 0], "end": 1.0}}
            graph["44"] = {"class_type": "ConditioningCombine", "inputs": {
                "conditioning_1": ["42", 0], "conditioning_2": ["43", 0]}}
            positive = ["44", 0]
    else:
        graph["5"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": clip, "text": prompt}}
        positive = ["5", 0]

    if negative:
        graph["6"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": clip, "text": negative}}
    else:
        graph["6"] = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": positive}}

    graph["7"] = {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}}
    graph["8"] = {"class_type": "KSampler", "inputs": {
        "seed": seed, "steps": steps, "cfg": cfg, "sampler_name": sampler, "scheduler": scheduler,
        "denoise": 1.0, "model": model, "positive": positive, "negative": ["6", 0], "latent_image": ["7", 0]}}
    graph["9"] = {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}}
    graph["10"] = {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["9", 0]}}
    return graph


def assets():
    """The graphs shipped in assets/, built from the same code so they cannot drift."""
    common = {"prompt": "Describe the frame here in full sentences.",
              "width": comfy.ANCHORS["4:5"][0], "height": comfy.ANCHORS["4:5"][1],
              "seed": 424242}
    return {
        "krea2-turbo.txt2img.json": build_graph(**common, prefix="krea2"),
        "krea2-turbo-lora.txt2img.json": build_graph(
            **common, loras=["krea2_rainywindow.safetensors:0.8"], prefix="krea2-lora"),
        "krea2-turbo-reference-vision.json": build_graph(
            **common, refs=["reference.webp"], layout_split=0.25, prefix="krea2-vision"),
        "krea2-turbo-reference-style.json": build_graph(
            **common, refs=["reference.webp"], ref_mode="style", layout_split=0, prefix="krea2-style"),
        "krea2-turbo-inpaint.json": None,
    }


def load_scenes(path):
    scenes = json.loads(Path(path).read_text())
    if not isinstance(scenes, list) or not scenes:
        comfy.fail(f"{path} is not a JSON list of scenes. Fix: one object per render, see references/rendering.md, \"A batch of scenes\"")
    for scene in scenes:
        name = scene.get("name") or "<unnamed>"
        unknown = set(scene) - SCENE_KEYS
        if unknown:
            comfy.fail(f"{name}: unknown scene keys {sorted(unknown)}. Fix: check the schema in references/rendering.md")
        if not scene.get("name") or not scene.get("prompt"):
            comfy.fail(f"{name}: every scene needs a name and a prompt")
        if not isinstance(scene.get("seed"), int):
            comfy.fail(f"{name}: seed must be an integer. Fix: \"seed\": 424242")
    return scenes


def parse_render_args(parser):
    parser.add_argument("--prompt", help="the positive prompt; a text file works too")
    parser.add_argument("--prompt-file", help="read the prompt from a file")
    parser.add_argument("--scenes", help="JSON list of scenes to render in one queue pass")
    parser.add_argument("--only", action="append", help="render just this scene name, repeatable")
    parser.add_argument("--size", default=DEFAULT_SIZE)
    parser.add_argument("--seed", type=int, default=424242)
    parser.add_argument("--steps", type=int, default=STEPS)
    parser.add_argument("--cfg", type=float, default=CFG)
    parser.add_argument("--sampler", default=SAMPLER)
    parser.add_argument("--scheduler", default=SCHEDULER)
    parser.add_argument("--shift", type=float, default=SHIFT, help="4.0 smooth, 1.15 compact and grainy")
    parser.add_argument("--no-shift", action="store_true", help="leave the checkpoint's own shift alone")
    parser.add_argument("--negative", help="Krea 2 ignores this at CFG 1.0; it is kept for other checkpoints")
    parser.add_argument("--lora", action="append", help="NAME:STRENGTH, repeatable, chained in order")
    parser.add_argument("--unet", default=UNET)
    parser.add_argument("--encoder", default=ENCODER)
    parser.add_argument("--vae", default=VAE)
    parser.add_argument("--clip-type", default="krea2")
    parser.add_argument("--ref", action="append", help="reference image on disk, up to three")
    parser.add_argument("--ref-mode", default="vision", choices=("vision", "style"))
    parser.add_argument("--layout-split", type=float, default=0.25)
    parser.add_argument("--layout-prompt", help="text-only pass for the first steps; defaults to stripping Picture N")
    parser.add_argument("--prefix", default="krea2")
    parser.add_argument("--out-dir", default="renders")
    parser.add_argument("--base", help=f"ComfyUI URL, default {comfy.DEFAULT_BASE} or $COMFY_URL")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--no-wait", action="store_true",
                        help="queue and stop before fetching; prints the prompt_id to poll yourself")
    parser.add_argument("--no-webp", action="store_true",
                        help="keep png only, which costs 2-4 MB per read; --max-edge then does nothing")
    parser.add_argument("--max-edge", type=int, default=0, help="downscale the webp if the long edge exceeds this")
    parser.add_argument("--dry-run", action="store_true", help="print the graph and stop, no server needed")
    parser.add_argument("--save-graph", help="write the graph here")
    parser.add_argument("--write-assets", metavar="DIR", help="regenerate the shipped graphs into DIR")
    return parser


def write_assets(directory):
    import inpaint

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    graphs = assets()
    graphs["krea2-turbo-inpaint.json"] = inpaint.build_edit(
        "Describe the finished frame here.", "reference-masked.webp", *comfy.ANCHORS["4:5"], 424242)
    for name, graph in graphs.items():
        (directory / name).write_text(json.dumps(graph, indent=1) + "\n")
        print(f"{directory / name}")


def scene_size(scene, default):
    """A scene's own size wins over `--size`, in either documented form."""
    if scene.get("size"):
        return comfy.parse_size(scene["size"])
    if scene.get("width") and scene.get("height"):
        return int(scene["width"]), int(scene["height"])
    return comfy.parse_size(default)


def build_target(base, target, args, multiple=False, uploads=None):
    """Upload any references and build the graph for one scene."""
    paths = [str(path) for path in (target.get("refs") or args.ref or [])]
    if args.dry_run:
        refs = [Path(path).name for path in paths]
    else:
        uploads = {} if uploads is None else uploads
        refs = []
        for path in paths:
            if path not in uploads:
                uploads[path] = comfy.upload(base, path)
            refs.append(uploads[path])
    graph = build_graph(
        prompt=target["prompt"], width=target["width"], height=target["height"], seed=target["seed"],
        negative=target.get("negative") or args.negative, steps=args.steps, cfg=args.cfg,
        sampler=args.sampler,
        scheduler=args.scheduler, shift=None if args.no_shift else target.get("shift", args.shift),
        unet=args.unet, encoder=args.encoder, vae=args.vae, clip_type=args.clip_type,
        loras=target.get("loras") or args.lora or (), refs=refs,
        ref_mode=target.get("ref_mode", args.ref_mode),
        layout_split=target.get("layout_split", args.layout_split) if refs else 0,
        layout_prompt=target.get("layout_prompt", args.layout_prompt),
        prefix=target.get("name", args.prefix))
    if args.save_graph:
        path = Path(args.save_graph)
        if multiple:
            path = path.with_name(f"{path.stem}-{target.get('name', 'scene')}{path.suffix}")
        path.write_text(json.dumps(graph, indent=1) + "\n")
    return graph, target.get("out") or args.out_dir


def main():
    parser = parse_render_args(argparse.ArgumentParser(
        description="Render Krea 2 on ComfyUI: one prompt, or a whole scenes file.", epilog=__doc__))
    args = parser.parse_args()
    try:
        if args.write_assets:
            write_assets(args.write_assets)
            return 0
        if args.scenes:
            targets = load_scenes(args.scenes)
            if args.only:
                wanted = set(args.only)
                targets = [scene for scene in targets if scene["name"] in wanted]
                if not targets:
                    comfy.fail(f"no scene named {sorted(wanted)}. Fix: check the names in {args.scenes}")
            for scene in targets:
                scene["width"], scene["height"] = scene_size(scene, args.size)
        else:
            prompt = args.prompt
            if args.prompt_file:
                prompt = Path(args.prompt_file).read_text().strip()
            if not prompt:
                comfy.fail("no prompt. Fix: pass --prompt, --prompt-file, or --scenes")
            width, height = comfy.parse_size(args.size)
            targets = [{"name": args.prefix, "prompt": prompt, "seed": args.seed,
                        "width": width, "height": height}]
        base = comfy.base_url(args.base)
        if not args.dry_run:
            print(f"ok {base}: {comfy.describe(comfy.check(base))}")
        queued = []
        uploads = {}
        for target in targets:
            graph, out_dir = build_target(base, target, args, multiple=len(targets) > 1, uploads=uploads)
            if args.dry_run:
                print(json.dumps(graph, indent=1))
                continue
            prompt_id = comfy.queue(base, graph)
            print(f"queued {target.get('name', args.prefix)} {prompt_id}")
            queued.append((target.get("name", args.prefix), prompt_id, out_dir))
        if args.no_wait or args.dry_run:
            return 0
        manifest = {}
        for name, prompt_id, out_dir in queued:
            files = comfy.download(base, comfy.wait(base, prompt_id, timeout=args.timeout), out_dir)
            for path in files:
                written = path if args.no_webp else comfy.shrink(path, max_edge=args.max_edge)
                print(f"rendered {written}")
                manifest.setdefault(name, []).append(str(written))
        if args.scenes and manifest:
            directory = Path(args.out_dir)
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            print(f"{directory / 'manifest.json'}")
        print(f"done {len(manifest)} frame(s)")
        return 0
    except comfy.Fail as error:
        print(f"fail: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
