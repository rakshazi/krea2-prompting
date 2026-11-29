#!/usr/bin/env python3
"""Write the black-filled source and the white-on-black mask a masked edit needs."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comfy

DETECTORS = {"face": "bbox/face_yolov8m.pt", "hand": "bbox/hand_yolov8s.pt"}


def pil():
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        comfy.fail("Pillow is required for the mask pair. Fix: python3 -m pip install pillow")
    return Image, ImageDraw, ImageFilter


def image_size(path):
    """(width, height) of a local image, or None when the path is not one."""
    if not path or not Path(path).is_file():
        return None
    Image = pil()[0]
    return Image.open(path).size


def auto_crop(fractions, aspect=0.75, grow=(1.35, 1.9)):
    """Grow a bounding box to the asked aspect with padding, kept inside the frame."""
    x0, y0, x1, y1 = fractions
    centre_x, centre_y = (x0 + x1) / 2, (y0 + y1) / 2
    width, height = x1 - x0, y1 - y0
    if width / height < aspect:
        width = height * aspect
    else:
        height = width / aspect
    pad_w, pad_h = width * grow[0], height * grow[1]
    return (round(max(0.0, centre_x - pad_w / 2), 3), round(max(0.0, centre_y - pad_h / 2), 3),
            round(min(1.0, centre_x + pad_w / 2), 3), round(min(1.0, centre_y + pad_h / 2), 3))


def pair(source, mask, out_dir, prefix):
    """Save the mask and a copy of the frame with everything unmasked blacked out."""
    Image = pil()[0]
    mask_path = Path(out_dir) / f"{prefix}-mask.png"
    masked_path = Path(out_dir) / f"{prefix}-masked.webp"
    mask_path.parent.mkdir(parents=True, exist_ok=True)
    mask.save(mask_path)
    Image.composite(Image.new("RGB", source.size, (0, 0, 0)), source, mask).save(
        masked_path, quality=95, method=6)
    return str(masked_path), str(mask_path)


def build_boxes(src, boxes, out_dir, prefix, radius=0.12, feather=9, size=None, crop=None):
    """Fractional rounded rectangles to the mask pair; returns (masked, mask, boxes in px)."""
    Image, ImageDraw, ImageFilter = pil()
    source = Image.open(src).convert("RGB")
    if crop:
        width, height = source.size
        source = source.crop((int(crop[0] * width), int(crop[1] * height),
                              int(crop[2] * width), int(crop[3] * height)))
    if size:
        source = source.resize(size, Image.LANCZOS)
    width, height = source.size
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    shapes = []
    for box in boxes:
        x0, y0, x1, y1 = (int(round(value * edge)) for value, edge in zip(box, (width, height, width, height)))
        corner = int(round(min(x1 - x0, y1 - y0) * radius))
        draw.rounded_rectangle((x0, y0, x1, y1), radius=corner, fill=255)
        shapes.append((x0, y0, x1, y1, corner))
    if feather:
        mask = mask.filter(ImageFilter.GaussianBlur(feather))
    masked, mask_path = pair(source, mask, out_dir, prefix)
    return masked, mask_path, shapes


def detect(base, path, detector, dilate, threshold, feather, out_dir, prefix, timeout=600):
    """Detect faces or hands through ComfyUI's Ultralytics nodes, then write the mask pair."""
    Image, _, ImageFilter = pil()
    path = Path(path)
    if not path.is_file():
        comfy.fail(f"no local image at {path}. Fix: point --detect at a file on disk")
    name = comfy.upload(base, path)
    graph = {
        "1": {"class_type": "LoadImage", "inputs": {"image": name}},
        "2": {"class_type": "UltralyticsDetectorProvider", "inputs": {"model_name": detector}},
        "3": {"class_type": "BboxDetectorSEGS", "inputs": {
            "bbox_detector": ["2", 0], "image": ["1", 0], "threshold": threshold, "dilation": dilate,
            "crop_factor": 3.0, "drop_size": 10, "labels": "all"}},
        "4": {"class_type": "SegsToCombinedMask", "inputs": {"segs": ["3", 0]}},
        "5": {"class_type": "MaskToImage", "inputs": {"mask": ["4", 0]}},
        "6": {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix + "-detect", "images": ["5", 0]}},
    }
    prompt_id = comfy.queue(base, graph)
    files = comfy.download(base, comfy.wait(base, prompt_id, timeout=timeout), out_dir)
    frame = Image.open(path).convert("RGB")
    detected = Image.open(files[0]).convert("L")
    if detected.size != frame.size:
        detected = detected.resize(frame.size, Image.LANCZOS)
    mask = detected.point(lambda value: 255 if value > 127 else 0)
    if feather:
        mask = mask.filter(ImageFilter.GaussianBlur(feather))
    box = mask.point(lambda value: 255 if value > 40 else 0).getbbox()
    if not box:
        comfy.fail(f"{detector} found nothing in {path.name}. Fix: lower --threshold, or draw --box by hand")
    masked, mask_path = pair(frame, mask, out_dir, prefix)
    width, height = frame.size
    fractions = (box[0] / width, box[1] / height, box[2] / width, box[3] / height)
    return masked, mask_path, box, fractions


def main():
    Image, _, _ = pil()
    parser = argparse.ArgumentParser(
        description="Make the black-filled frame and the white-on-black mask for an inpaint pass.",
        epilog="python3 scripts/mask.py photo.webp --box 0.42,0.18,0.68,0.52 --out-prefix shirt")
    parser.add_argument("image", help="the frame to edit")
    parser.add_argument("--out-prefix", required=True)
    parser.add_argument("--out-dir", default=".")
    parser.add_argument("--box", action="append", help="fractional x0,y0,x1,y1, repeatable")
    parser.add_argument("--detect", choices=sorted(DETECTORS), help="draw the box with a YOLO detector instead")
    parser.add_argument("--detector", help="override the detector file, e.g. bbox/face_yolov8m.pt")
    parser.add_argument("--threshold", type=float, default=0.5, help="detector confidence")
    parser.add_argument("--dilate", type=int, default=16, help="px the detected box grows by")
    parser.add_argument("--radius", type=float, default=0.12, help="corner rounding as a share of the short side")
    parser.add_argument("--feather", type=int, default=9)
    parser.add_argument("--size", help="resize the frame first, WxH, both multiples of 16")
    parser.add_argument("--crop", help="fractional x0,y0,x1,y1 crop applied before anything else")
    parser.add_argument("--aspect", type=float, default=0.75, help="aspect for the suggested zoom crop")
    parser.add_argument("--base", help=f"ComfyUI URL, default {comfy.DEFAULT_BASE} or $COMFY_URL")
    args = parser.parse_args()
    try:
        size = comfy.parse_size(args.size) if args.size else None
        crop = tuple(float(value) for value in args.crop.split(",")) if args.crop else None
        if args.detect and args.box:
            comfy.fail("pass --box or --detect. Fix: a detector suggests the box, a --box states it")
        if not args.detect and not args.box:
            comfy.fail("no box. Fix: --box 0.4,0.2,0.7,0.5, or --detect face")
        if args.detect:
            masked, mask_path, box, fractions = detect(
                comfy.base_url(args.base), args.image, args.detector or DETECTORS[args.detect],
                args.dilate, args.threshold, args.feather, args.out_dir, args.out_prefix)
            print(f"{mask_path}")
            print(f"{masked}")
            print(f"bbox={box} fractions={tuple(round(value, 3) for value in fractions)}")
            print(f"suggested --crop {','.join(str(v) for v in auto_crop(fractions, args.aspect))}")
            return 0
        boxes = [tuple(float(value) for value in box.split(",")) for box in args.box]
        for box in boxes:
            if len(box) != 4 or box[2] <= box[0] or box[3] <= box[1]:
                comfy.fail(f"--box {box} is not x0,y0,x1,y1 with x1>x0 and y1>y0")
        masked, mask_path, shapes = build_boxes(args.image, boxes, args.out_dir, args.out_prefix,
                                                args.radius, args.feather, size, crop)
        print(f"{mask_path}")
        print(f"{masked}")
        print(f"boxes={shapes} feather={args.feather}")
        print(f"crop for a zoomed pass: {','.join(str(v) for v in auto_crop(boxes[0], args.aspect))}")
        return 0
    except comfy.Fail as error:
        print(f"fail: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
