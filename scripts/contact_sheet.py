#!/usr/bin/env python3
"""Thumbnail grid of a render batch, so a seed sweep can be judged in one look."""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

BG = (28, 26, 24)
LABEL = (240, 220, 190)


def sheet(images, out, cols=4, cell="360x432", quality=90):
    """Write a labelled grid and return the path."""
    cell_w, cell_h = (int(value) for value in cell.lower().split("x"))
    label_h = 26
    rows = (len(images) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * cell_w, rows * (cell_h + label_h)), BG)
    draw = ImageDraw.Draw(canvas)
    for index, path in enumerate(images):
        image = Image.open(path).convert("RGB")
        image.thumbnail((cell_w, cell_h), Image.LANCZOS)
        x = (index % cols) * cell_w + (cell_w - image.width) // 2
        y = (index // cols) * (cell_h + label_h) + (cell_h - image.height) // 2
        canvas.paste(image, (x, y))
        draw.text(((index % cols) * cell_w + 6, (index // cols) * (cell_h + label_h) + cell_h + 6),
                  Path(path).stem[:44], fill=LABEL)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=quality, method=6)
    return out


def main():
    parser = argparse.ArgumentParser(
        description="Contact sheet for a batch of renders.",
        epilog="python3 scripts/contact_sheet.py renders/*.webp -o sheet.webp --cols 3")
    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("-o", "--out", required=True, type=Path)
    parser.add_argument("--cols", type=int, default=4)
    parser.add_argument("--cell", default="360x432", help="thumbnail cell, WxH")
    parser.add_argument("--quality", type=int, default=90)
    args = parser.parse_args()
    missing = [str(path) for path in args.images if not path.is_file()]
    if missing:
        print(f"fail: no such image {missing[0]} Fix: check the paths or the glob", file=sys.stderr)
        return 1
    out = sheet(args.images, args.out, args.cols, args.cell, args.quality)
    print(f"{out} {len(args.images)} frames {out.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
