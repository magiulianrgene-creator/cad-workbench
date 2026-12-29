import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import cadquery as cq
except ModuleNotFoundError as exc:
    if exc.name != "cadquery":
        raise
    cq = None
import ezdxf

from cad_workbench import plate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def sample():
    return json.loads((ROOT / "examples" / "plate.json").read_text(encoding="utf8"))


def parse(d):
    class Spec:
        def read_text(self, encoding):
            return json.dumps(d, ensure_ascii=False)

    return plate.parse_spec(Spec())


def fixture(version="R2010", units=4, locked=False):
    doc = ezdxf.new(version, units=units)
    if version == "R2000":
        doc.encoding = "gbk"
    layer = doc.layers.add("零件", color=3)
    if locked:
        layer.lock()
    doc.modelspace().add_line((1, 2), (3, 4))
    doc.layouts.get("Layout1").add_circle((2, 2), 1)
    block = doc.blocks.new("装配")
    block.add_circle((2, 3), 2)
    doc.modelspace().add_blockref("装配", (30, 20))
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode(doc.output_encoding)


class Synthetic:
    suffix = ".dxf"

    def __init__(self, raw):
        self.raw = raw

    def read_bytes(self):
        return self.raw


class PlateTests(unittest.TestCase):
    def test_units_and_dimensions(self):
        for field, bad in (
            ("units", "in"),
            ("width", 0),
            ("height", -1),
            ("height", True),
            ("thickness", math.inf),
            ("holes", []),
            ("extra", 1),
            ("origin", [1]),
            ("origin", [math.nan, 1]),
            ("min_hole_clearance", -1),
        ):
            with self.subTest(field=field, bad=bad):
                with self.assertRaises(ValueError):
                    parse({**sample(), field: bad})

    def test_hole_checks(self):
        for x, y, d in (
            (4, 15, 8),
            (8, 15, 8),
            (15, 15, 0),
            (15, 15, 8),
            (23, 15, 8),
            (30, 15, 8),
            (165, 15, 8),
            (140, 80, -1),
        ):
            design = sample()
            design["holes"][1] = dict(x=x, y=y, diameter=d)
            with self.subTest(x=x, y=y, d=d):
                with self.assertRaises(ValueError):
                    parse(design)
        spec = sample()
        spec["holes"][1] = dict(x=31, y=15, diameter=8)
        self.assertEqual(parse(spec)[2]["min_web_mm"], 8)

    def test_templates(self):
        for version, codec in (("R2010", "utf8"), ("R2000", "gbk")):
            source = fixture(version)
            raw, layer = plate.draw(Synthetic(source), "零件", parse(sample())[1])
            self.assertEqual(layer, "零件")
            saved = ezdxf.read(io.StringIO(raw.decode(codec)))
            self.assertEqual({entry.dxf.name for entry in saved.layers}, {"0", "Defpoints", "零件"})
            self.assertEqual(saved.layers.get(layer).dxf.color, 3)
            self.assertEqual(len(saved.layouts.get("Layout1")), 1)
            self.assertEqual(len(saved.blocks.get("装配")), 1)
            space = saved.modelspace()
            self.assertEqual(len(space), 8)
            self.assertEqual(space[0].dxftype(), "LINE")
            self.assertEqual(space[1].dxftype(), "INSERT")
            self.assertTrue(space[2].closed)
            self.assertEqual(
                list(space[2].get_points("xy")), [(40, 20), (200, 20), (200, 110), (40, 110)]
            )
            self.assertEqual(tuple(space[3].dxf.center), (55, 35, 0))
            self.assertTrue(all(e.dxf.layer == layer for e in list(space)[2:]))

    def test_template_guards(self):
        original = fixture()
        for blob, layer in (
            (original, None),
            (original, "新图层"),
            (fixture(locked=True), "零件"),
            (original, "Defpoints"),
            (fixture(units=1), "零件"),
            (original.replace(b"Defpoints", b"Other"), "零件"),
        ):
            with self.subTest(layer=layer):
                with self.assertRaises(ValueError):
                    plate.draw(Synthetic(blob), layer, parse(sample())[1])

    def test_dxf_only(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "part.dxf"
            args = [str(ROOT / "examples" / "plate.json"), str(out)]
            report = plate.generate(args)
            self.assertEqual(report["holes"], 5)
            self.assertEqual(report["min_edge_mm"], 11)
            self.assertEqual(report["min_web_mm"], 52)
            self.assertEqual(ezdxf.readfile(out).units, 4)
            before = out.read_bytes()
            with self.assertRaises(ValueError):
                plate.generate(args)
            self.assertEqual(out.read_bytes(), before)

    @unittest.skipIf(cq is None, "optional STEP dependencies not installed")
    def test_cli_and_protection(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        spec = ROOT / "examples" / "plate.json"
        out, step = root / "board.dxf", root / "board.step"
        with patch.object(sys, "argv", ["plate.py", str(spec), str(out), "--step", str(step)]):
            result = plate.generate()
            before = out.read_bytes(), step.read_bytes()
            with self.assertRaises(ValueError):
                plate.generate()
            self.assertEqual((out.read_bytes(), step.read_bytes()), before)
        blocked = root / "blocked.dxf"
        with patch.object(sys, "argv", ["plate.py", str(spec), str(blocked), "--step", str(step)]):
            with self.assertRaises(ValueError):
                plate.generate()
            self.assertFalse(blocked.exists())
        self.assertEqual(result["min_edge_mm"], 11)
        self.assertEqual(result["min_web_mm"], 52)
        self.assertEqual(len(ezdxf.readfile(out).modelspace()), 6)
        solid = cq.importers.importStep(str(step)).val()
        self.assertTrue(solid.isValid())
        self.assertTrue(
            math.isclose(solid.Volume(), (160 * 90 - math.pi * (4 * 16 + 100)) * 12, rel_tol=1e-8)
        )
        bbox = solid.BoundingBox()
        self.assertAlmostEqual(bbox.xmin, 40, places=5)
        self.assertAlmostEqual(bbox.ymin, 20, places=5)
        self.assertAlmostEqual(bbox.zmax, 12, places=5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
