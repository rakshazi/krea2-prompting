#!/usr/bin/env python3
"""Regenerate `tests/fixtures/object_info.json`: input names per class, generic enums only, no file lists."""
import argparse
import json
import sys
from pathlib import Path

import comfy
import inpaint
import render

GENERIC_ENUMS = {"sampler_name", "scheduler", "weight_dtype", "channel", "type",
                 "reference_latents_method", "clip_type", "resize_source", "method"}


def graph_classes():
    graphs = [graph for graph in render.assets().values() if graph]
    graphs.append(inpaint.build_edit("p", "reference-masked.webp", *comfy.ANCHORS["4:5"], 1))
    graphs.append(inpaint.build_native("p", "reference-masked.webp", "reference-mask.png",
                                       *comfy.ANCHORS["4:5"], 1))
    return sorted({node["class_type"] for graph in graphs for node in graph.values()})


def snapshot(info, classes):
    fixture = {}
    for name in classes:
        inputs = info[name]["input"]
        entry = {"required": list(inputs.get("required", {})),
                 "optional": list(inputs.get("optional", {}))}
        enums = {}
        for field, spec in {**inputs.get("required", {}), **inputs.get("optional", {})}.items():
            options = spec[0] if isinstance(spec, list) and spec else None
            if field in GENERIC_ENUMS and isinstance(options, list) and options:
                enums[field] = options
        if enums:
            entry["enums"] = enums
        fixture[name] = entry
    return fixture


def main():
    parser = argparse.ArgumentParser(description="Regenerate the schema fixture from a live ComfyUI.",
                                     epilog=__doc__)
    parser.add_argument("--base", help=f"ComfyUI URL, default {comfy.DEFAULT_BASE} or $COMFY_URL")
    parser.add_argument("--out", default="tests/fixtures/object_info.json")
    args = parser.parse_args()
    try:
        base = comfy.base_url(args.base)
        info = comfy.http("GET", f"{base}/object_info", timeout=60)
        classes = graph_classes()
        missing = [name for name in classes if name not in info]
        if missing:
            comfy.fail(f"{missing} not on this server. Fix: install the pack, restart, rerun")
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(snapshot(info, classes), indent=1, sort_keys=True) + "\n")
        print(f"{path} {len(classes)} classes")
        return 0
    except comfy.Fail as error:
        print(f"fail: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
