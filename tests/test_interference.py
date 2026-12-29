"""Use synthetic STEP boxes to test clearance, contact and positive-volume overlap."""

import io
import json
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "cad_workbench" / "interference.py"
api = runpy.run_path(str(SCRIPT))


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "assembly.json"
        self.base = dict(id="base", file="box.step", xyz=[0, 0, 0])
        self.other = dict(id="other", file="box.step", xyz=[0, 0, 0])

    def write(self, *parts, units="mm"):
        self.file.write_text(json.dumps(dict(units=units, parts=parts)), encoding="utf-8")

    def run_cli(self, expected_status):
        stream = io.StringIO()
        with redirect_stdout(stream):
            status = api["main"]([str(self.file)])
        self.assertEqual(status, expected_status, stream.getvalue())
        return json.loads(stream.getvalue())

    def test_bad_input(self):
        self.write(self.base, self.other, units="in")
        self.assertIn("units=mm", self.run_cli(1)["error"])
        self.write(self.base)
        self.assertIn("2..64", self.run_cli(1)["error"])
        self.write(dict(self.base, file="../outside.step"), self.other)
        self.assertIn("relative STEP", self.run_cli(1)["error"])

    def test_missing_optional_dependency(self):
        self.write(self.base, self.other)
        (self.root / "box.step").touch()
        with patch.dict(sys.modules, {"cadquery": None}):
            self.assertIn('python -m pip install ".[step]"', self.run_cli(1)["error"])

    @unittest.skipUnless(find_spec("cadquery"), "requires STEP support")
    def test_three_states_and_exit_codes(self):
        import cadquery as cq

        cq.exporters.export(cq.Workplane("XY").box(10, 10, 10), str(self.root / "box.step"))
        for z, status, state in [
            (11, 0, "separate"),
            (10, 0, "contact_or_close"),
            (9, 2, "overlap"),
        ]:
            with self.subTest(z=z):
                self.write(self.base, dict(self.other, xyz=[0, 0, z]))
                report = self.run_cli(status)
                self.assertEqual(report["pairs"], 1)
                self.assertTrue(report["pose_only"])
                pair = report["nearest_separated"] or report["review"][0]
                self.assertEqual(pair["state"], state)
                self.assertAlmostEqual(pair["gap_mm"], max(z - 10, 0))
                self.assertAlmostEqual(pair["overlap_mm3"], max(10 - z, 0) * 100)

    @unittest.skipUnless(find_spec("cadquery"), "requires STEP support")
    def test_full_containment(self):
        import cadquery as cq

        for filename, size in [("box.step", 10), ("inner.step", 2)]:
            cq.exporters.export(cq.Workplane("XY").box(size, size, size), str(self.root / filename))
        inner = dict(self.other, file="inner.step")
        for parts in [(self.base, inner), (inner, self.base)]:
            self.write(*parts)
            report = api["check"](self.file)
            self.assertEqual(report["overlaps"], 1)
            self.assertAlmostEqual(report["review"][0]["overlap_mm3"], 8)


if __name__ == "__main__":
    unittest.main()
