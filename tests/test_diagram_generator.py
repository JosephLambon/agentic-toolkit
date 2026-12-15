"""Tests for skills/diagram-generator/scripts/render.py."""
import contextlib
import importlib.util
import io
import json
import re
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/diagram-generator/scripts/render.py"
_spec = importlib.util.spec_from_file_location("render", SCRIPT)
render = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render)


class RenderTest(unittest.TestCase):
    def build(self, spec):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "spec.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            svg, _, _ = render.render(*render.load(str(path)))
        ET.fromstring(svg)  # must be well-formed XML
        return svg, err.getvalue()

    def nodes(self, *labels):
        return [{"id": l.lower(), "label": l, "icon": "user"} for l in labels]

    def test_flow_chain_animates_in_house_style(self):
        svg, err = self.build({"nodes": self.nodes("A", "B", "C")})
        self.assertIn(render.BG, svg)
        self.assertEqual(svg.count('<path id="e'), 2)  # default chain
        self.assertIn("animateMotion", svg)
        self.assertIn("prefers-reduced-motion", svg)
        self.assertEqual(err, "")

    def test_static_diagram_has_no_animation(self):
        svg, _ = self.build({"animate": False, "nodes": self.nodes("A", "B")})
        self.assertNotIn("<animate", svg)

    def test_dot_speed_stays_slow(self):
        svg, _ = self.build({"nodes": self.nodes("A", "B")})
        durs = [float(d) for d in re.findall(r'animateMotion dur="([\d.]+)s"', svg)]
        self.assertTrue(durs and min(durs) >= 2.0)

    def test_quotes_in_title_keep_svg_valid(self):
        svg, _ = self.build({"title": 'He said "hi" & left', "nodes": self.nodes("A")})
        self.assertIn("&quot;hi&quot;", svg)

    def test_explicit_empty_edges_means_no_connectors(self):
        svg, _ = self.build({"edges": [], "nodes": self.nodes("A", "B")})
        self.assertNotIn('<path id="e', svg)

    def test_layer_skipping_edge_routes_round_the_side(self):
        svg, _ = self.build({"nodes": self.nodes("A", "B", "C"),
                             "edges": [["a", "b"], ["b", "c"], ["a", "c"]]})
        skip = re.search(r'<path id="e2" class="e" d="M([\d.]+) [\d.]+C([\d.]+)', svg)
        self.assertLess(float(skip.group(2)), float(skip.group(1)))  # bows left, not straight through B

    def test_unknown_icon_and_long_sub_line_warn(self):
        _, err = self.build({"nodes": [{"label": "A", "icon": "nope",
                                        "sub": "a very long sub line that keeps going and going well past "
                                               "two lines of text in this narrow layout"}]})
        self.assertIn("icon 'nope' unknown", err)
        self.assertIn("wraps to", err)

    def pr_loop(self, direction):
        return {"direction": direction, "nodes": self.nodes("Dev", "CI", "Review", "Merge"),
                "edges": [["dev", "ci"], ["ci", "review"], ["review", "merge"],
                          {"from": "review", "to": "dev", "label": "changes requested"}]}

    def label_box(self, svg):
        x, y, w = (float(v) for v in re.search(r'<rect x="(-?[\d.]+)" y="(-?[\d.]+)" width="([\d.]+)" height="24"', svg).groups())
        return x, y, w

    def test_loop_label_stays_on_canvas_and_clear_of_nodes(self):
        for direction in ("down", "right"):
            with self.subTest(direction=direction):
                svg, _ = self.build(self.pr_loop(direction))
                x, y, w = self.label_box(svg)
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, 0)
                circles = [(float(cx), float(cy)) for cx, cy in re.findall(r'<circle cx="([\d.]+)" cy="([\d.]+)" r="30"', svg)]
                for cx, cy in circles:  # pill must not overlap any node circle
                    self.assertFalse(x - 30 < cx < x + w + 30 and y - 30 < cy < y + 24 + 30, (cx, cy, x, y, w))
                self.assertGreater(svg.index("changes requested"), svg.rindex('r="30"'))  # drawn above nodes

    def test_loops_pass_outside_every_column(self):
        svg, _ = self.build({"nodes": self.nodes("A", "Left", "Right"),
                             "edges": [["a", "left"], ["a", "right"], ["right", "a"]]})
        back = re.search(r'<path id="e2" class="e" d="M[\d.]+ [\d.]+C([\d.]+)', svg)
        leftmost = min(float(cx) for cx in re.findall(r'<circle cx="([\d.]+)"[^>]*r="30"', svg))
        self.assertLess(float(back.group(1)), leftmost - 30)

    def test_cjk_text_is_measured_wide_and_wraps(self):
        self.assertGreater(render.text_w("通过网页", 19), render.text_w("abcd", 19) * 1.5)
        self.assertGreater(len(render.wrap("通过网页门户提交理赔申请材料" * 2, 19, 330)), 1)

    def test_png_preview_never_reports_a_stale_file(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        svg = Path(tmp.name) / "v#2.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>', encoding="utf-8")
        stale = svg.with_suffix(".png")
        stale.write_bytes(b"old")
        out = io.StringIO()
        with mock.patch.object(render, "BROWSERS", (sys.executable,)), \
                mock.patch.object(render.subprocess, "run") as run, contextlib.redirect_stdout(out):
            run.return_value.returncode = 1  # browser fails and writes nothing
            render.to_png(str(svg))
        self.assertFalse(stale.exists())
        self.assertIn("PNG render failed", out.getvalue())
        self.assertTrue(run.call_args[0][0][-1].endswith("v%232.svg"))  # URL-encoded file URI

    def test_invalid_specs_exit_with_a_message(self):
        for spec, msg in [({"nodes": []}, "at least one node"),
                          ({"nodes": [{"label": "A"}], "direction": "up"}, "direction"),
                          ({"nodes": self.nodes("A", "A")}, "duplicate"),
                          ({"nodes": self.nodes("A"), "edges": [["a", "a"]]}, "self-loop"),
                          ({"nodes": self.nodes("A"), "edges": [["a", "z"]]}, "unknown node")]:
            with self.subTest(msg=msg), self.assertRaises(SystemExit) as ctx:
                self.build(spec)
            self.assertIn(msg, str(ctx.exception.code))


if __name__ == "__main__":
    unittest.main()
