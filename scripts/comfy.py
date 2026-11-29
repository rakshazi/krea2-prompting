#!/usr/bin/env python3
"""Shared ComfyUI client: check, upload, queue, wait, download, shrink."""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

DEFAULT_BASE = "http://127.0.0.1:8188"
DIVISOR = 16
MIN_EDGE = 256
ANCHORS = {  # Krea 2's published 1K buckets: the sizes the model was tuned on
    "1:1": (1024, 1024), "4:3": (1184, 896), "3:2": (1248, 832), "16:9": (1376, 768),
    "2.35:1": (1568, 672), "4:5": (928, 1152), "3:4": (896, 1184),
    "2:3": (832, 1248), "9:16": (768, 1376),
}


class Fail(Exception):
    """One-line failure that names the fix."""


def fail(message):
    raise Fail(message)


def base_url(base=None):
    url = (base or os.environ.get("COMFY_URL") or DEFAULT_BASE).rstrip("/")
    if not url.startswith(("http://", "https://")):
        fail(f"--base must start with http:// or https://, got {url!r}")
    return url


def _detail(payload):
    """The useful half of a ComfyUI 400: the error and the first node error."""
    try:
        body = json.loads(payload)
    except ValueError:
        return payload[:400]
    parts = []
    error = body.get("error")
    if isinstance(error, dict):
        parts.append(str(error.get("message") or error.get("type") or error))
    elif error:
        parts.append(str(error))
    for node_id, problems in (body.get("node_errors") or {}).items():
        for problem in problems.get("errors", [])[:2]:
            parts.append(f"node {node_id} ({problems.get('class_type', '?')}): {problem.get('message')}")
        break
    return " | ".join(parts) or payload[:400]


def http(method, url, payload=None, timeout=300):
    body = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(url, data=body, method=method,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode(errors="replace")
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        fail(f"{method} {url} -> HTTP {error.code}: {_detail(detail)}")
    except (urllib.error.URLError, OSError) as error:
        fail(f"cannot reach ComfyUI at {url} ({error}). Fix: start ComfyUI, or pass --base URL")
    return json.loads(raw) if raw.strip() else {}


def check(base, timeout=5):
    """Return /system_stats, or fail with the two things that are usually wrong."""
    stats = http("GET", f"{base}/system_stats", timeout=timeout)
    if not stats:
        fail(f"{base}/system_stats returned an empty body. Fix: confirm the URL points at ComfyUI")
    return stats


def describe(stats):
    system = stats.get("system", {})
    return f"ComfyUI {system.get('comfyui_version', '?')}"


def upload(base, path, timeout=120):
    """Put a local image in ComfyUI's input dir; returns the name a LoadImage node takes."""
    path = Path(path)
    if not path.is_file():
        fail(f"no such image: {path}. Fix: check the path")
    boundary = uuid.uuid4().hex
    head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; "
            f"filename=\"{path.name}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode()
    tail = (f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue"
            f"\r\n--{boundary}--\r\n").encode()
    request = urllib.request.Request(f"{base}/upload/image", data=head + path.read_bytes() + tail,
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode())["name"]
    except urllib.error.HTTPError as error:
        fail(f"upload {path} -> HTTP {error.code}. Fix: check that {base}/upload/image exists")
    except (urllib.error.URLError, OSError, ValueError) as error:
        fail(f"upload {path} failed: {error}")


def queue(base, graph, timeout=60):
    answer = http("POST", f"{base}/prompt", {"prompt": graph}, timeout=timeout)
    prompt_id = answer.get("prompt_id")
    if not prompt_id:
        fail(f"queue failed, ComfyUI answered {str(answer)[:300]} Fix: the node_errors above name the node and the input")
    return prompt_id


def wait(base, prompt_id, timeout=1800, interval=2.0):
    """Block until the render is in /history; returns its outputs dict."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(interval)
        entry = http("GET", f"{base}/history/{prompt_id}", timeout=30).get(prompt_id)
        if not entry:
            continue
        status = entry.get("status") or {}
        if status.get("status_str") == "error":
            fail(f"render {prompt_id} failed: {json.dumps(status)[:600]}")
        outputs = entry.get("outputs") or {}
        if any(node.get("images") for node in outputs.values()):
            return outputs
    fail(f"no result after {timeout}s for prompt {prompt_id}. Fix: raise --timeout, or read the server log")


def download(base, outputs, outdir, timeout=180):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    saved = []
    for node in outputs.values():
        for image in node.get("images", []):
            query = urllib.parse.urlencode({"filename": image["filename"], "type": image["type"],
                                           "subfolder": image.get("subfolder", "")})
            target = outdir / image["filename"]
            if not (target.is_file() and target.stat().st_size):
                with urllib.request.urlopen(f"{base}/view?{query}", timeout=timeout) as response:
                    blob = response.read()
                temp = target.with_suffix(target.suffix + ".part")
                temp.write_bytes(blob)
                temp.replace(target)
            saved.append(target)
    return saved


def shrink(path, quality=80, max_edge=0):
    """PNG to webp so an agent can read a render without hitting the payload limit."""
    path = Path(path)
    try:
        from PIL import Image
    except ImportError:
        print(f"warning: Pillow missing, keeping {path.name} as png. Fix: pip install pillow",
              file=sys.stderr)
        return path
    image = Image.open(path)
    image = image.convert("RGB") if image.mode not in ("RGB", "RGBA") else image
    if max_edge and max(image.size) > max_edge:
        scale = max_edge / max(image.size)
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))),
                             Image.LANCZOS)
    target = path.with_suffix(".webp")
    image.save(target, "WEBP", quality=quality, method=6)
    return target


def parse_size(text):
    """`WxH` to a pair, refusing edges the model cannot take."""
    try:
        width, height = (int(value) for value in str(text).lower().replace(" ", "").split("x"))
    except ValueError:
        fail(f"--size wants WxH, got {text!r}. Fix: --size 928x1152, or a size from ANCHORS")
    for edge in (width, height):
        if edge % DIVISOR:
            fail(f"{width}x{height} is not divisible by {DIVISOR}. Fix: round both edges to a multiple of 16")
        if edge < MIN_EDGE:
            fail(f"{width}x{height} is tiny. Fix: keep both edges at {MIN_EDGE} or more, ideally 1024+")
    if width * height < 1024 * 1024:
        print(f"note: {width}x{height} is under one megapixel; Krea 2 was trained at 2048", file=sys.stderr)
    return width, height


def aspect(width, height):
    from math import gcd
    divisor = gcd(width, height)
    return f"{width // divisor}:{height // divisor}"


def main():
    parser = argparse.ArgumentParser(description="ComfyUI health check for the krea2-prompting scripts.")
    parser.add_argument("--base", help=f"ComfyUI URL, default {DEFAULT_BASE} or $COMFY_URL")
    args = parser.parse_args()
    try:
        base = base_url(args.base)
        print(f"ok {base}: {describe(check(base))}")
        return 0
    except Fail as error:
        print(f"fail: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
