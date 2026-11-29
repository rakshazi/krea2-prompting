#!/usr/bin/env python3
"""Schema checks for the shipped graphs against a live ComfyUI, skipped when none answers.

Run from the skill root: python3 -m unittest discover -s tests
No render is queued: this reads /object_info and checks the graphs would pass validation.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import comfy  # noqa: E402

FILE_INPUTS = {"unet_name", "clip_name", "vae_name", "lora_name", "ckpt_name", "image"}
BASE = comfy.base_url()
try:
    comfy.check(BASE, timeout=3)
    ONLINE = True
except comfy.Fail:
    ONLINE = False


def options(spec):
    """The legal values of a combo input, in either schema shape ComfyUI ships."""
    if not isinstance(spec, list) or not spec:
        return None
    first = spec[0]
    if isinstance(first, list) and all(isinstance(value, str) for value in first):
        return first
    if first == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict):
        return spec[1].get("options")
    return None


@unittest.skipUnless(ONLINE, f"no ComfyUI reachable at {BASE}")
class ShippedGraphSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.info = comfy.http("GET", f"{BASE}/object_info", timeout=60)
        cls.paths = sorted((ROOT / "assets").glob("*.json"))

    def test_every_node_class_exists(self):
        for path in self.paths:
            graph = json.loads(path.read_text())
            for node_id, node in graph.items():
                self.assertIn(node["class_type"], self.info,
                              f"{path.name} node {node_id}: {node['class_type']} is not installed")

    def test_required_inputs_are_all_wired(self):
        for path in self.paths:
            graph = json.loads(path.read_text())
            for node_id, node in graph.items():
                spec = self.info[node["class_type"]]["input"]
                missing = set(spec.get("required", {})) - set(node["inputs"])
                self.assertFalse(missing, f"{path.name} node {node_id} ({node['class_type']}) is missing "
                                          f"required input(s) {sorted(missing)}")
                allowed = set(spec.get("required", {})) | set(spec.get("optional", {}))
                extra = set(node["inputs"]) - allowed - {"_meta"}
                self.assertFalse(extra, f"{path.name} node {node_id} ({node['class_type']}) passes "
                                        f"unknown input(s) {sorted(extra)}")

    def test_enum_values_are_legal(self):
        missing = []
        for path in self.paths:
            graph = json.loads(path.read_text())
            for node_id, node in graph.items():
                spec = self.info[node["class_type"]]["input"]
                declared = {**spec.get("required", {}), **spec.get("optional", {})}
                for name, value in node["inputs"].items():
                    legal = options(declared.get(name))
                    if legal is None or isinstance(value, list):
                        continue
                    if name in FILE_INPUTS:
                        if value not in legal:
                            missing.append(f"{path.name}: {name}={value} is not installed here")
                        continue
                    self.assertIn(value, legal, f"{path.name} node {node_id}: {name}={value!r} "
                                                f"is not one of {legal[:6]}")
        if missing:
            print("\nnot installed on this host, the graph is still legal: " + "; ".join(sorted(set(missing))))


class OfflineGraphShape(unittest.TestCase):
    def test_every_link_lands_on_a_node(self):
        for path in sorted((ROOT / "assets").glob("*.json")):
            graph = json.loads(path.read_text())
            for node_id, node in graph.items():
                for name, value in node["inputs"].items():
                    if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                        self.assertIn(value[0], graph, f"{path.name}: {node_id}.{name} links to missing node")

    def test_committed_schema_fixture_matches_this_server(self):
        fixture = json.loads((ROOT / "tests" / "fixtures" / "object_info.json").read_text())
        info = comfy.http("GET", f"{BASE}/object_info", timeout=60)
        for name, entry in fixture.items():
            self.assertIn(name, info, f"{name} is in the fixture but not on this server")
            live = set(info[name]["input"].get("required", {}))
            self.assertEqual(set(entry["required"]), live,
                             f"{name} inputs changed; rerun the fixture generator in AGENTS.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
