#!/usr/bin/env python3
"""Offline checks for the krea2-prompting scripts: graphs, geometry, cuts, composites.

Run from the skill root: python3 -m unittest discover -s tests
Nothing here touches the network, ComfyUI or a GPU.
"""
import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import comfy  # noqa: E402
import compose  # noqa: E402
import contact_sheet  # noqa: E402
import cutout  # noqa: E402
import inpaint  # noqa: E402
import mask  # noqa: E402
import render  # noqa: E402
from PIL import Image  # noqa: E402


def nodes(graph, class_type):
    return [node_id for node_id, node in graph.items() if node["class_type"] == class_type]


def linked(graph, node_id, slot):
    """Follow one output link and return the node id it lands on."""
    target = graph[node_id]["inputs"][slot]
    if not isinstance(target, list):
        raise AssertionError(f"{node_id}.{slot} is not a link: {target!r}")
    return str(target[0])


class GraphTests(unittest.TestCase):
    def test_txt2img_wiring(self):
        graph = render.build_graph("a test prompt", 1152, 1536, 424242)
        self.assertEqual(nodes(graph, "UNETLoader"), ["1"])
        self.assertEqual(graph["2"]["inputs"]["type"], "krea2")
        self.assertEqual(graph["3"]["inputs"]["vae_name"], render.VAE)
        self.assertEqual(linked(graph, "8", "positive"), "5")
        self.assertEqual(linked(graph, "8", "negative"), "6")
        self.assertEqual(graph["6"]["class_type"], "ConditioningZeroOut")
        self.assertEqual(linked(graph, "6", "conditioning"), "5")
        self.assertEqual(linked(graph, "8", "latent_image"), "7")
        self.assertEqual(graph["7"]["inputs"]["width"], 1152)
        self.assertEqual(linked(graph, "10", "images"), "9")
        for node_id, node in graph.items():
            for value in node["inputs"].values():
                if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                    self.assertIn(value[0], graph, f"{node_id} links to a missing node {value[0]}")

    def test_gguf_checkpoint_picks_the_gguf_loader(self):
        graph = render.build_graph("p", 512, 512, 1, unet="model.gguf")
        self.assertEqual(graph["1"]["class_type"], "UnetLoaderGGUF")
        plain = render.build_graph("p", 512, 512, 1)
        self.assertEqual(plain["1"]["class_type"], "UNETLoader")
        self.assertIn("weight_dtype", plain["1"]["inputs"])

    def test_lora_stack_chains_in_order(self):
        graph = render.build_graph("p", 512, 512, 1, loras=["first.safetensors:0.8", "second.safetensors"])
        self.assertEqual(graph["20"]["inputs"]["lora_name"], "first.safetensors")
        self.assertEqual(graph["20"]["inputs"]["strength_model"], 0.8)
        self.assertEqual(graph["21"]["inputs"]["lora_name"], "second.safetensors")
        self.assertEqual(graph["21"]["inputs"]["strength_model"], 1.0)
        self.assertEqual(linked(graph, "21", "model"), "20")
        self.assertEqual(linked(graph, "4", "model"), "21")
        self.assertEqual(linked(graph, "8", "model"), "4")

    def test_shift_can_be_dropped(self):
        graph = render.build_graph("p", 512, 512, 1, shift=None)
        self.assertEqual(nodes(graph, "ModelSamplingAuraFlow"), [])
        self.assertEqual(linked(graph, "8", "model"), "1")

    def test_written_negative_is_used(self):
        graph = render.build_graph("p", 512, 512, 1, negative="blur")
        self.assertEqual(graph["6"]["class_type"], "CLIPTextEncode")
        self.assertEqual(graph["6"]["inputs"]["text"], "blur")

    def test_vision_references_fill_slots_and_split_the_schedule(self):
        graph = render.build_graph("Keep the same cat from Picture 1", 1152, 1536, 1,
                                   refs=["one.webp", "two.webp"], layout_split=0.25)
        encoder = graph["5"]
        self.assertEqual(encoder["class_type"], "TextEncodeQwenImageEditPlus")
        self.assertNotIn("vae", encoder["inputs"])
        self.assertEqual(linked(graph, "5", "image1"), "30")
        self.assertEqual(linked(graph, "5", "image2"), "31")
        self.assertNotIn("image3", encoder["inputs"])
        self.assertEqual(graph["41"]["inputs"]["value"], 0.25)
        self.assertEqual(linked(graph, "42", "end"), "41")
        self.assertEqual(linked(graph, "43", "start"), "41")
        self.assertEqual(linked(graph, "44", "conditioning_1"), "42")
        self.assertEqual(linked(graph, "44", "conditioning_2"), "43")
        self.assertEqual(linked(graph, "8", "positive"), "44")
        layout = graph[linked(graph, "42", "conditioning")]["inputs"]["text"]
        self.assertNotIn("Picture", layout)

    def test_style_route_adds_vae_kontext_and_the_adapter(self):
        graph = render.build_graph("p", 512, 512, 1, refs=["one.webp"], ref_mode="style", layout_split=0)
        self.assertEqual(graph["5"]["inputs"]["vae"], ["3", 0])
        self.assertEqual(graph["20"]["inputs"]["lora_name"], render.STYLE_LORA)
        self.assertEqual(linked(graph, "45", "conditioning"), "5")
        self.assertEqual(linked(graph, "8", "positive"), "45")
        self.assertEqual(nodes(graph, "ConditioningCombine"), [])

    def test_four_references_are_refused(self):
        with self.assertRaises(comfy.Fail):
            render.build_graph("p", 512, 512, 1, refs=["a", "b", "c", "d"])

    def test_split_without_references_is_refused(self):
        with self.assertRaises(comfy.Fail):
            render.build_graph("p", 512, 512, 1, layout_split=0.25)

    def test_edit_graph_uses_the_adapter_and_the_edit_encoder(self):
        graph = inpaint.build_edit("whole frame", "input-masked.webp", 1152, 1536, 7)
        self.assertEqual(graph["20"]["inputs"]["lora_name"], inpaint.EDIT_LORA)
        self.assertEqual(graph["5"]["class_type"], "Krea2OstrisEditModelPatch")
        self.assertEqual(graph["7"]["class_type"], "TextEncodeKrea2OstrisEdit")
        self.assertEqual(linked(graph, "7", "image1"), "6")
        self.assertEqual(linked(graph, "10", "positive"), "7")
        self.assertEqual(graph["8"]["class_type"], "ConditioningZeroOut")

    def test_native_route_masks_and_pastes(self):
        graph = inpaint.build_native("p", "src.webp", "src-mask.png", 512, 512, 7)
        self.assertEqual(graph["7"]["class_type"], "SetLatentNoiseMask")
        self.assertEqual(graph["12"]["class_type"], "ImageCompositeMasked")
        self.assertEqual(linked(graph, "12", "source"), "11")
        self.assertEqual(linked(graph, "13", "images"), "12")

    def test_shipped_assets_match_the_code(self):
        shipped = sorted((ROOT / "assets").glob("*.json"))
        graphs = {name: graph for name, graph in render.assets().items() if graph}
        graphs["krea2-turbo-inpaint.json"] = inpaint.build_edit(
            "Describe the finished frame here.", "reference-masked.webp", 928, 1152, 424242)
        names = {path.name for path in shipped}
        self.assertEqual(names, set(graphs), "assets/ and scripts/ disagree about which graphs exist")
        for path in shipped:
            self.assertEqual(json.loads(path.read_text()), graphs[path.name],
                             f"{path.name} drifted from the code; rerun render.py --write-assets assets")


class CliWiringTests(unittest.TestCase):
    """Flags a model actually types have to reach the graph, and --dry-run needs no server."""

    def args(self, *argv):
        with mock.patch.object(sys, "argv", ["render.py", *argv]):
            return render.parse_render_args(argparse.ArgumentParser()).parse_args()

    def target(self, **extra):
        target = {"name": "t", "prompt": "a prompt", "seed": 7, "width": 512, "height": 512}
        target.update(extra)
        return target

    def test_ref_flag_reaches_the_graph(self):
        args = self.args("--dry-run", "--prompt", "p", "--ref", "sheet.webp", "--layout-split", "0.25")
        graph, _ = render.build_target("http://127.0.0.1:8188", self.target(), args)
        self.assertEqual(graph[nodes(graph, "LoadImage")[0]]["inputs"]["image"], "sheet.webp")
        self.assertIn("TextEncodeQwenImageEditPlus", [node["class_type"] for node in graph.values()])
        self.assertEqual(linked(graph, "8", "positive"), "44")

    def test_negative_flag_reaches_the_graph(self):
        args = self.args("--dry-run", "--prompt", "p", "--negative", "blur, noise")
        graph, _ = render.build_target("http://127.0.0.1:8188", self.target(), args)
        self.assertEqual(graph["6"]["class_type"], "CLIPTextEncode")
        self.assertEqual(graph["6"]["inputs"]["text"], "blur, noise")

    def test_scene_keys_beat_the_flags(self):
        args = self.args("--dry-run", "--prompt", "p", "--ref", "flag.webp", "--negative", "flag neg")
        target = self.target(refs=["scene.webp"], negative="scene neg")
        graph, _ = render.build_target("http://127.0.0.1:8188", target, args)
        self.assertEqual(graph[nodes(graph, "LoadImage")[0]]["inputs"]["image"], "scene.webp")
        self.assertEqual(graph["6"]["inputs"]["text"], "scene neg")

    def test_default_size_is_an_official_anchor(self):
        anchors = set(comfy.ANCHORS.values())
        self.assertIn(comfy.parse_size(render.DEFAULT_SIZE), anchors,
                      "the default --size has to be one of Krea 2's 1K buckets")
        for ratio, pair in comfy.ANCHORS.items():
            self.assertEqual(comfy.parse_size(f"{pair[0]}x{pair[1]}"), pair, f"{ratio} anchor is not usable")

    def test_scene_size_accepts_both_forms(self):
        self.assertEqual(render.scene_size({"size": "2048x1152"}, "512x512"), (2048, 1152))
        self.assertEqual(render.scene_size({"width": 1024, "height": 768}, "512x512"), (1024, 768))
        self.assertEqual(render.scene_size({}, "512x512"), (512, 512))

    def test_each_reference_uploads_once_per_run(self):
        args = self.args("--prompt", "p")
        calls = []
        real = render.comfy.upload
        render.comfy.upload = lambda base, path: calls.append(str(path)) or Path(path).name
        try:
            uploads = {}
            for name in ("one", "two"):
                render.build_target("http://127.0.0.1:8188", self.target(name=name, refs=["sheet.webp"]),
                                    args, uploads=uploads)
        finally:
            render.comfy.upload = real
        self.assertEqual(calls, ["sheet.webp"])

    def test_main_dry_run_needs_no_server(self):
        with tempfile.TemporaryDirectory() as folder:
            scenes = Path(folder) / "scenes.json"
            scenes.write_text(json.dumps([{"name": "a", "prompt": "p", "seed": 1, "width": 640, "height": 480}]))
            with mock.patch.object(sys, "argv", ["render.py", "--dry-run", "--scenes", str(scenes)]):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    code = render.main()
        self.assertEqual(code, 0)
        self.assertIn('"width": 640', output.getvalue())


class SchemaFixtureTests(unittest.TestCase):
    """Shipped graphs against a committed /object_info snapshot: catches a wrong class name,
    a missing required input or an illegal enum with no server running."""

    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads((ROOT / "tests" / "fixtures" / "object_info.json").read_text())
        cls.graphs = {path.name: json.loads(path.read_text())
                      for path in sorted((ROOT / "assets").glob("*.json"))}

    def test_classes_and_inputs(self):
        for name, graph in self.graphs.items():
            for node_id, node in graph.items():
                self.assertIn(node["class_type"], self.schema,
                              f"{name} node {node_id}: {node['class_type']} is missing from the fixture")
                spec = self.schema[node["class_type"]]
                missing = set(spec["required"]) - set(node["inputs"])
                self.assertFalse(missing, f"{name} node {node_id} ({node['class_type']}) misses {sorted(missing)}")
                extra = set(node["inputs"]) - set(spec["required"]) - set(spec["optional"])
                self.assertFalse(extra, f"{name} node {node_id} ({node['class_type']}) passes unknown {sorted(extra)}")

    def test_enum_values_are_legal(self):
        for name, graph in self.graphs.items():
            for node_id, node in graph.items():
                for field, legal in self.schema[node["class_type"]].get("enums", {}).items():
                    value = node["inputs"].get(field)
                    if value is not None and not isinstance(value, list):
                        self.assertIn(value, legal,
                                      f"{name} node {node_id}: {field}={value!r} is not legal")


class InputTests(unittest.TestCase):
    def test_size_parsing(self):
        self.assertEqual(comfy.parse_size("1152x1536"), (1152, 1536))
        self.assertEqual(comfy.aspect(2048, 1152), "16:9")
        for bad in ("1152", "1152x1530", "0x0", "abc"):
            with self.assertRaises(comfy.Fail):
                comfy.parse_size(bad)

    def test_lora_specs(self):
        self.assertEqual(render.lora_specs(["a.safetensors:0.8"]), [("a.safetensors", 0.8)])
        self.assertEqual(render.lora_specs(["a.safetensors"]), [("a.safetensors", 1.0)])
        with self.assertRaises(comfy.Fail):
            render.lora_specs(["a.safetensors:strong"])

    def test_picture_phrases_are_stripped_for_the_layout_pass(self):
        stripped = render.strip_pictures("Keep the same woman from Picture 1 and Picture 2 in a kitchen")
        self.assertNotIn("Picture", stripped)
        self.assertIn("kitchen", stripped)

    def test_scene_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "scenes.json"
            good.write_text(json.dumps([{"name": "a", "prompt": "p", "seed": 1}]))
            self.assertEqual(len(render.load_scenes(good)), 1)
            for bad in ([{"name": "a", "prompt": "p", "seed": "1"}],
                        [{"name": "a", "seed": 1}],
                        [{"name": "a", "prompt": "p", "seed": 1, "sead": 2}]):
                path = Path(tmp) / "bad.json"
                path.write_text(json.dumps(bad))
                with self.assertRaises(comfy.Fail):
                    render.load_scenes(path)


class MaskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.frame = self.dir / "frame.png"
        Image.new("RGB", (200, 100), (241, 227, 202)).save(self.frame)

    def tearDown(self):
        self.tmp.cleanup()

    def test_boxes_black_out_everything_but_the_box(self):
        masked, mask_path, shapes = mask.build_boxes(str(self.frame), [(0.4, 0.2, 0.6, 0.6)],
                                                    str(self.dir), "t", radius=0, feather=0)
        self.assertEqual(shapes, [(80, 20, 120, 60, 0)])
        alpha = Image.open(mask_path).convert("L")
        self.assertEqual(alpha.getpixel((100, 40)), 255)
        self.assertEqual(alpha.getpixel((10, 90)), 0)
        alpha.close()
        with Image.open(masked) as filled:
            self.assertEqual(filled.getpixel((100, 40)), (0, 0, 0))
            self.assertEqual(filled.getpixel((10, 90)), (241, 227, 202))

    def test_crop_and_resize_rerun_the_geometry(self):
        _, mask_path, shapes = mask.build_boxes(str(self.frame), [(0.5, 0.5, 1.0, 1.0)],
                                                str(self.dir), "t", radius=0, feather=0, size=(100, 100))
        self.assertEqual(shapes, [(50, 50, 100, 100, 0)])
        with Image.open(mask_path) as drawn:
            self.assertEqual(drawn.size, (100, 100))

    def test_image_size_and_auto_crop(self):
        self.assertEqual(mask.image_size(self.frame), (200, 100))
        self.assertIsNone(mask.image_size(self.dir / "missing.png"))
        x0, y0, x1, y1 = mask.auto_crop((0.4, 0.4, 0.5, 0.6), aspect=0.75)
        self.assertLess(x0, 0.4)
        self.assertGreater(x1, 0.5)
        self.assertTrue(0.0 <= x0 and x1 <= 1.0 and 0.0 <= y0 and y1 <= 1.0)


class CutAndComposeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_cut_keeps_the_figure_and_drops_the_paper(self):
        frame = Image.new("RGB", (120, 120), cutout.PAPER)
        for x in range(40, 80):
            for y in range(30, 90):
                frame.putpixel((x, y), (200, 60, 40))
        cut, bbox = cutout.cut_image(frame, feather=0, erode=0)
        self.assertGreater(bbox[2] - bbox[0], 30)
        alpha = cut.getchannel("A")
        self.assertEqual(alpha.getpixel((cut.width // 2, cut.height // 2)), 255)
        self.assertEqual(alpha.getpixel((0, 0)), 0)

    def test_compose_places_a_layer_on_the_baseline(self):
        plate = self.dir / "plate.png"
        Image.new("RGB", (400, 200), (30, 30, 30)).save(plate)
        layer = self.dir / "figure.png"
        figure = Image.new("RGBA", (60, 100), (0, 0, 0, 0))
        for x in range(10, 50):
            for y in range(10, 90):
                figure.putpixel((x, y), (200, 60, 40, 255))
        figure.save(layer)
        layout = {"canvas": {"width": 400, "height": 200, "background": str(plate)},
                  "layers": [{"src": str(layer), "x": 0.5, "baseline": 0.9, "height": 0.5}]}
        scene = compose.compose(layout, root=self.dir)
        self.assertEqual(scene.size, (400, 200))
        self.assertEqual(scene.getpixel((200, 195)), (30, 30, 30))
        self.assertEqual(scene.getpixel((225, 120)), (200, 60, 40))

    def test_paste_through_the_mask(self):
        parent = self.dir / "parent.png"
        Image.new("RGB", (100, 100), (10, 10, 10)).save(parent)
        detail = self.dir / "detail.png"
        Image.new("RGB", (50, 50), (250, 250, 250)).save(detail)
        alpha = self.dir / "alpha.png"
        Image.new("L", (50, 50), 255).save(alpha)
        out = self.dir / "out.png"
        compose.paste(str(parent), str(detail), (0.4, 0.4, 0.9, 0.9), mask=alpha, out=str(out))
        frame = Image.open(out).convert("RGB")
        self.assertEqual(frame.getpixel((60, 60)), (250, 250, 250))
        self.assertEqual(frame.getpixel((5, 5)), (10, 10, 10))

    def test_contact_sheet_grid(self):
        paths = []
        for index in range(4):
            path = self.dir / f"r{index}.png"
            Image.new("RGB", (100, 100), (index * 40, 0, 0)).save(path)
            paths.append(path)
        out = contact_sheet.sheet(paths, self.dir / "sheet.webp", cols=2, cell="50x50")
        sheet = Image.open(out).convert("RGB")
        self.assertEqual(sheet.width, 100, "two columns of 50px cells")
        self.assertTrue(100 < sheet.height < 200, f"two rows of cells plus spacing, got {sheet.height}")
        reds = sorted({pixel[0] for pixel in sheet.getdata() if pixel[0] < 200})
        self.assertGreaterEqual(len(reds), 4, f"all four frames landed, got {reds[:8]}")
        self.assertLess(reds[0], 20, f"the darkest frame is there, got {reds[0]}")
        self.assertGreater(reds[-1], 100, f"the lightest frame is there, got {reds[-1]}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
