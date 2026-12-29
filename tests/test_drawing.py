"""Exercise file-only commands without a desktop session."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

import ezdxf

from cad_workbench.__main__ import main
from cad_workbench.drawing import inspect
from cad_workbench.plate import parse_spec

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class DrawingTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def cli(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(list(map(str, args)))
        self.assertEqual(status, expected, out.getvalue() + err.getvalue())
        return json.loads(out.getvalue() or err.getvalue())

    def test_examples(self):
        spec = EXAMPLES / "plate.json"
        report = self.cli("plate", spec, self.folder / "五孔板.dxf")
        self.assertEqual(report["holes"], 5)
        self.assertEqual(report["min_edge_mm"], 11)
        self.assertEqual(report["min_web_mm"], 52)
        summary = self.cli("inspect", EXAMPLES / "plate.dxf")
        self.assertEqual(summary["insunits"], 4)
        self.assertEqual(summary["modelspace"], {"CIRCLE": 5, "LWPOLYLINE": 1})
        bom = self.cli("bom", EXAMPLES / "bom.csv", "--assembly", EXAMPLES / "assembly.dxf")
        self.assertTrue(bom["ok"])
        self.assertEqual(bom["assembly"]["checked"], 1)

    def test_svg_preview_and_no_overwrite(self):
        target = self.folder / "model.svg"
        args = ("render", EXAMPLES / "plate.dxf", target)
        self.assertTrue(self.cli(*args)["preview_only"])
        before = target.read_bytes()
        root = ElementTree.fromstring(before)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertTrue(any(node.tag.endswith("path") for node in root.iter()))
        self.assertIn("error", self.cli(*args, expected=1))
        self.assertEqual(target.read_bytes(), before)

    def test_missing_layer_in_model_space(self):
        doc = ezdxf.new("R2010", units=4)
        doc.modelspace().add_line((0, 0), (1, 1), dxfattribs={"layer": "UNDECLARED"})
        path = self.folder / "missing-layer.dxf"
        doc.saveas(path)
        result = self.cli("inspect", path, expected=2)
        self.assertEqual(result["undefined_layers"], ["UNDECLARED"])
        self.assertFalse(result["ok"])

    def test_duplicate_spec_key(self):
        path = self.folder / "ambiguous.json"
        path.write_text('{"units":"mm","units":"in"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "units"):
            parse_spec(path)

    def test_inspect_rejects_non_dxf(self):
        with self.assertRaisesRegex(ValueError, "DXF"):
            inspect(self.folder / "input.dwg")
