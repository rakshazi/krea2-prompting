#!/usr/bin/env python3
"""Compose cut slices onto a background plate, and paste a zoomed render back into its parent."""
import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cutout import cut_image, paper_bg, paper_for, resize_rgba, rotate_rgba


def fit_cover(im, size):
    width, height = size
    scale = max(width / im.width, height / im.height)
    im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    left, top = (im.width - width) // 2, (im.height - height) // 2
    return im.crop((left, top, left + width, top + height))


def load_layer(spec, root):
    """A layer source: an existing cutout, or a render that still has its paper."""
    path = Path(spec["src"])
    if not path.is_absolute():
        path = root / path
    im = Image.open(path)
    if im.mode == "RGBA" and im.getchannel("A").getextrema()[0] < 16:
        box = im.getchannel("A").point(lambda v: 255 if v > 18 else 0).getbbox()
        return im.crop(box) if box else im
    cut, _ = cut_image(
        im.convert("RGB"),
        threshold=spec.get("threshold", 70), feather=spec.get("feather", 0.8),
        erode=spec.get("erode", 1), pad=spec.get("pad", 0), shadow_band=spec.get("shadow_band", 0),
        outline=spec.get("outline", 0), outline_colour=spec.get("outline_colour", "#f6efdd"),
        fill_holes=spec.get("fill_holes", False), hole_tol=spec.get("hole_tol", 10),
        hole_mean=spec.get("hole_mean", 6.0), hole_warm=spec.get("hole_warm", 10))
    return cut


def resolve(value, total):
    """A fraction of the canvas when under 1, else pixels."""
    value = float(value)
    return value * total if value <= 1 else value


def shadow_for(fig, opacity=0.35, width=0.62, height=0.035, blur=None, offset_x=0.0, colour=(86, 74, 62)):
    """The contact shadow blob a cut figure needs to sit on a floor line."""
    w = max(8, int(fig.width * float(width)))
    h = max(4, int(fig.height * float(height)))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, w - 1, h - 1), fill=int(255 * float(opacity)))
    blur = max(2, h // 3) if blur is None else int(blur)
    blob = Image.new("RGBA", (w, h), tuple(colour) + (0,))
    blob.putalpha(mask.filter(ImageFilter.GaussianBlur(blur)))
    return blob, int(w * float(offset_x))


def place(spec, fig):
    if spec.get("flip"):
        fig = fig.transpose(Image.FLIP_LEFT_RIGHT)
    opacity = float(spec.get("opacity", 1.0))
    if opacity < 1:
        fig.putalpha(fig.getchannel("A").point(lambda v: int(v * opacity)))
    angle = float(spec.get("rotate", 0) or 0)
    return rotate_rgba(fig, angle) if angle else fig


def compose(layout, root=Path(".")):
    """Background plus layers to one RGB frame."""
    canvas = layout["canvas"]
    width, height = int(canvas["width"]), int(canvas["height"])
    background = canvas.get("background")
    if background:
        path = Path(background)
        if not path.is_absolute():
            path = root / path
        scene = fit_cover(Image.open(path).convert("RGB"), (width, height)).convert("RGBA")
    else:
        scene = paper_bg(width, height, paper_for(canvas, root))

    for spec in layout.get("layers", []):
        fig = load_layer(spec, root)
        if "width" in spec:
            scale = resolve(spec["width"], width) / fig.width
        else:
            scale = resolve(spec.get("height", 0.5), height) / fig.height
        fig = resize_rgba(fig, (max(1, round(fig.width * scale)), max(1, round(fig.height * scale))))
        fig = place(spec, fig)

        x = resolve(spec.get("x", 0.0), width)
        anchor_x = spec.get("anchor_x", "left")
        if anchor_x == "center":
            x -= fig.width / 2
        elif anchor_x == "right":
            x -= fig.width
        if "baseline" in spec:
            y, anchor_y = resolve(spec["baseline"], height), "bottom"
        else:
            y, anchor_y = resolve(spec.get("y", 1.0), height), spec.get("anchor_y", "bottom")
        if anchor_y == "center":
            y -= fig.height / 2
        elif anchor_y == "bottom":
            y -= fig.height

        shadow = spec.get("shadow")
        if shadow:
            blob, offset = shadow_for(fig, **(shadow if isinstance(shadow, dict) else {}))
            scene.alpha_composite(blob, (int(x + (fig.width - blob.width) / 2 + offset),
                                        int(y + fig.height - blob.height / 2)))
        scene.alpha_composite(fig, (int(x), int(y)))
    return scene.convert("RGB")


def paste(parent_path, detail_path, crop, mask=None, out="composited.png", erode=0, feather=0):
    """Paste a detail render back into its parent frame, through the crop's mask."""
    parent = Image.open(parent_path).convert("RGB")
    width, height = parent.size
    x0, y0, x1, y1 = (int(value * edge) for value, edge in zip(crop, (width, height, width, height)))
    if x1 <= x0 or y1 <= y0:
        comfy_fail(f"crop {crop} is empty on a {width}x{height} parent")
    detail = Image.open(detail_path).convert("RGB").resize((x1 - x0, y1 - y0), Image.LANCZOS)
    result = parent.copy()
    if mask:
        alpha = Image.open(mask).convert("L").resize((x1 - x0, y1 - y0), Image.LANCZOS)
        if erode:
            alpha = alpha.filter(ImageFilter.MinFilter(2 * erode + 1))
        if feather:
            alpha = alpha.filter(ImageFilter.GaussianBlur(feather))
        result.paste(detail, (x0, y0), alpha)
    else:
        result.paste(detail, (x0, y0))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    result.save(out)
    print(f"{out} {width}x{height} crop=({x0},{y0},{x1},{y1}) mask={'yes' if mask else 'none'}")
    return out


def comfy_fail(message):
    parser = argparse.ArgumentParser()
    parser.error(message)


def main():
    parser = argparse.ArgumentParser(
        description="Compose cut slices onto a plate, or paste a detail render back into its parent.",
        epilog="python3 scripts/compose.py plate.json -o preview.webp")
    parser.add_argument("layout", nargs="?", type=Path, help="the plates JSON")
    parser.add_argument("-o", "--out", type=Path, help="override the layout's out path")
    parser.add_argument("-q", "--quality", type=int, default=85)
    parser.add_argument("--root", type=Path, default=Path("."), help="base dir for relative src paths")
    parser.add_argument("--parent", type=Path, help="paste mode: the full frame the crop came from")
    parser.add_argument("--detail", type=Path, help="paste mode: the zoomed render")
    parser.add_argument("--crop", help="paste mode: fractional x0,y0,x1,y1")
    parser.add_argument("--mask", type=Path, help="paste mode: white-on-black mask")
    parser.add_argument("--erode", type=int, default=0, help="px to contract the paste mask")
    parser.add_argument("--feather", type=int, default=0)
    args = parser.parse_args()

    if args.parent:
        if not (args.detail and args.crop):
            parser.error("paste mode wants --parent, --detail and --crop")
        crop = tuple(float(value) for value in args.crop.split(","))
        if len(crop) != 4:
            parser.error("--crop wants four comma-separated fractions")
        return 0 if paste(args.parent, args.detail, crop, args.mask, args.out or "composited.png",
                          args.erode, args.feather) else 0
    if not args.layout:
        parser.error("pass a layout JSON, or --parent for paste mode")
    layout = json.loads(args.layout.read_text())
    scene = compose(layout, root=args.root)
    destination = args.out or Path(layout["out"])
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.suffix == ".png":
        scene.save(destination)
    elif destination.suffix == ".jpg":
        scene.save(destination, quality=args.quality + 8, optimize=True)
    else:
        scene.save(destination, quality=args.quality, method=6)
    print(f"{destination} {scene.size} {destination.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
