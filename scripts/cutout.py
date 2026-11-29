#!/usr/bin/env python3
"""Cut a figure out of a plain-paper render into a transparent, defringed PNG or webp."""
import argparse
import math
import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageMath, ImageStat

MARKER = (255, 0, 255)
PAPER = (241, 227, 202)


def border_seeds(width, height, step=32):
    """Points along all four edges, so a shadow in one corner cannot pin the fill."""
    points = []
    for x in range(2, width - 1, step):
        points += [(x, 2), (x, height - 3)]
    for y in range(2, height - 1, step):
        points += [(2, y), (width - 3, y)]
    return points


def paper_colour(im, band=8):
    im = im.convert("RGB")
    width, height = im.size
    strips = ((0, 0, width, band), (0, height - band, width, height),
              (0, 0, band, height), (width - band, 0, width, height))
    raw = b"".join(im.crop(box).tobytes() for box in strips)
    count = len(raw) // 3
    return tuple(sorted(raw[i::3])[count // 2] for i in range(3))


def paper_for(cfg, root):
    """Paper tone for a canvas: `sample:<image>`, an RGB list, or the default cream."""
    src = cfg.get("paper")
    if isinstance(src, str) and src.startswith("sample:"):
        ref = Path(src.split(":", 1)[1])
        if not ref.is_absolute():
            ref = root / ref
        return paper_colour(Image.open(ref))
    if isinstance(src, (list, tuple)):
        return tuple(src)
    return PAPER


def paper_bg(width, height, paper, seed=7):
    rnd = random.Random(seed)
    base = Image.new("RGB", (width, height), tuple(int(v) for v in paper))
    noise = Image.new("L", (width, height))
    noise.putdata([128 + rnd.randint(-4, 4) for _ in range(width * height)])
    grain = Image.merge("RGB", (noise, noise, noise))
    base = Image.blend(base, Image.blend(base, grain, 0.10), 0.5)
    vignette = Image.new("L", (width, height), 0)
    ImageDraw.Draw(vignette).ellipse((-width * 0.15, -height * 0.25, width * 1.15, height * 1.25), fill=255)
    vignette = vignette.filter(ImageFilter.GaussianBlur(width // 12))
    shade = Image.new("RGB", (width, height), tuple(max(0, int(c) - 12) for c in paper))
    return Image.composite(base, Image.blend(base, shade, 0.5), vignette).convert("RGBA")


def hole_mask(image, paper, tol=10, mean=6.0, warm=10, min_area=700):
    """Enclosed paper islands the border flood fill cannot reach, like the gap between legs."""
    red, green, blue = image.split()
    near = Image.new("L", image.size, 255)
    for channel, target in ((red, paper[0]), (green, paper[1]), (blue, paper[2])):
        near = ImageChops.multiply(near, channel.point(lambda v, t=target: 255 if abs(v - t) <= tol else 0))
    warmest = ImageChops.subtract(red, blue).point(lambda v: 255 if v >= warm else 0)
    near = ImageChops.multiply(near, warmest)

    work = near.copy()
    for point in border_seeds(*image.size):
        if work.getpixel(point) == 255:
            ImageDraw.floodfill(work, point, 0, thresh=0)

    holes = Image.new("L", image.size, 0)
    pixels = work.load()
    for y in range(0, image.height, 2):
        for x in range(0, image.width, 2):
            if pixels[x, y] != 255:
                continue
            island = work.copy()
            ImageDraw.floodfill(island, (x, y), 128, thresh=0)
            component = island.point(lambda v: 255 if v == 128 else 0)
            box = component.getbbox()
            area = component.histogram()[255]
            mean_colour = ImageStat.Stat(image, mask=component).mean
            distance = math.sqrt(sum((mean_colour[i] - paper[i]) ** 2 for i in range(3)))
            elongated = box and max(box[2] - box[0], box[3] - box[1]) >= 2 * max(
                1, min(box[2] - box[0], box[3] - box[1]))
            if distance <= mean or (area >= min_area and elongated):
                holes = ImageChops.lighter(holes, component)
            ImageDraw.floodfill(work, (x, y), 0, thresh=0)
    return holes


def defringe(image, mask, paper):
    """Recover the foreground colour from C = aF + (1 - a)paper, so no cream halo survives."""
    alpha = mask.point(lambda v: max(v, 1))
    channels = []
    for channel, background in zip(image.split(), paper):
        data = channel.convert("F")
        recovered = ImageMath.lambda_eval(
            lambda args: (args["c"] - (1 - args["a"] / 255) * background) / (args["a"] / 255),
            c=data, a=alpha)
        channels.append(recovered.convert("L"))
    return Image.merge("RGB", channels)


def cut_image(image, threshold=38, feather=0.8, erode=1, pad=2, shadow_band=0, outline=0,
              outline_colour="#f6efdd", fill_holes=False, hole_tol=10, hole_mean=6.0, hole_warm=10):
    """RGB render to a cropped RGBA cutout, running the same steps as the CLI."""
    work = image.copy()
    for point in border_seeds(*image.size):
        if work.getpixel(point) != MARKER:
            ImageDraw.floodfill(work, point, MARKER, thresh=threshold)

    red, green, blue = work.split()
    marked = ImageChops.multiply(
        red.point(lambda v: 255 if v > 240 else 0),
        ImageChops.multiply(green.point(lambda v: 255 if v < 16 else 0),
                            blue.point(lambda v: 255 if v > 240 else 0)))
    mask = ImageChops.invert(marked)
    paper = paper_colour(image)

    if fill_holes:
        holes = hole_mask(image, paper, tol=hole_tol, mean=hole_mean, warm=hole_warm)
        mask = ImageChops.subtract(mask, holes.filter(ImageFilter.GaussianBlur(0.6)))

    if erode:
        mask = mask.filter(ImageFilter.MinFilter(erode * 2 + 1))
    if shadow_band:
        _, saturation, value = image.convert("HSV").split()
        low_saturation = saturation.point(lambda v: 255 if v < 26 else 0)
        mid = value.point(lambda v: 255 if 55 <= v <= 240 else 0)
        shadow = ImageChops.multiply(low_saturation, mid)
        band = Image.new("L", image.size, 0)
        ImageDraw.Draw(band).rectangle([0, image.height - shadow_band, image.width, image.height], fill=255)
        mask = ImageChops.subtract(mask, ImageChops.multiply(shadow, band))

    if feather:
        mask = mask.filter(ImageFilter.GaussianBlur(feather))

    bbox = mask.getbbox()
    if not bbox:
        raise SystemExit("nothing left after the cut: raise --threshold")
    bbox = (max(0, bbox[0] - pad), max(0, bbox[1] - pad),
            min(image.width, bbox[2] + pad), min(image.height, bbox[3] + pad))

    source = defringe(image, mask, paper)
    out = source.crop(bbox).convert("RGBA")
    out.putalpha(mask.crop(bbox))
    if outline:
        grown = mask.point(lambda v: 255 if v > 40 else 0).filter(ImageFilter.MaxFilter(outline * 2 + 1))
        ring = Image.new("RGBA", out.size, outline_colour)
        ring.putalpha(grown.crop(bbox))
        ring.alpha_composite(out)
        out = ring
    return out, bbox


def resize_rgba(im, size):
    """Resize a straight-alpha RGBA without letting transparent RGB bleed in."""
    if im.mode != "RGBA":
        return im.resize(size, Image.LANCZOS)
    return im.convert("RGBa").resize(size, Image.LANCZOS).convert("RGBA")


def rotate_rgba(im, angle, expand=True):
    """Rotate a straight-alpha RGBA without letting transparent RGB bleed in."""
    if im.mode != "RGBA":
        return im.rotate(angle, expand=expand, resample=Image.BICUBIC)
    return im.convert("RGBa").rotate(angle, expand=expand, resample=Image.BICUBIC).convert("RGBA")


def main():
    parser = argparse.ArgumentParser(
        description="Cut a figure out of a plain-paper render.",
        epilog="python3 scripts/cutout.py slice.png cast/figure.webp --fill-holes --erode 1")
    parser.add_argument("render", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--threshold", type=int, default=38, help="flood-fill tolerance against the paper colour")
    parser.add_argument("--feather", type=float, default=0.8)
    parser.add_argument("--erode", type=int, default=1, help="px shaved off the silhouette to drop the paper halo")
    parser.add_argument("--pad", type=int, default=2)
    parser.add_argument("--shadow-band", type=int, default=0,
                        help="bottom N px where a drawn ground shadow is dropped")
    parser.add_argument("--outline", type=int, default=0, help="px of pale sticker outline around the cutout")
    parser.add_argument("--outline-colour", default="#f6efdd")
    parser.add_argument("--fill-holes", action="store_true",
                        help="drop enclosed paper islands, like the gap between the legs")
    parser.add_argument("--hole-tol", type=int, default=10, help="per-channel paper tolerance for --fill-holes")
    parser.add_argument("--hole-mean", type=float, default=6.0, help="mean colour distance for a paper island")
    parser.add_argument("--hole-warm", type=int, default=10, help="minimum red minus blue for paper")
    args = parser.parse_args()

    image = Image.open(args.render).convert("RGB")
    out, bbox = cut_image(image, threshold=args.threshold, feather=args.feather, erode=args.erode,
                          pad=args.pad, shadow_band=args.shadow_band, outline=args.outline,
                          outline_colour=args.outline_colour, fill_holes=args.fill_holes,
                          hole_tol=args.hole_tol, hole_mean=args.hole_mean, hole_warm=args.hole_warm)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.suffix.lower() == ".webp":
        out.save(args.out, lossless=True, quality=100, method=6)
    else:
        out.save(args.out)
    print(f"{args.out} {out.width}x{out.height} (source {image.width}x{image.height}) bbox={bbox}")


if __name__ == "__main__":
    main()
