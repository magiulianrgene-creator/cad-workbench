"""Exercise the BOM CLI with synthetic CSV files and model-space inserts."""

import io
import json
import runpy
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

import ezdxf

SCRIPT = Path(__file__).resolve().parents[1] / "cad_workbench" / "bom.py"
HEADER = "图号,名称,数量,零件图,块名\n"
GOOD = "J-1,底板,1,part.dxf,BASE\nJ-2,定位销,2,pin.dxf,PIN\n"


def samples(folder):
    for file, kind in (("part.dxf", "BASE"), ("pin.dxf", "PIN"), ("assembly.dxf", None)):
        target = folder / file
        doc = ezdxf.new("R2000")
        if kind:
            doc.modelspace().add_circle((0, 0), 3 if kind == "PIN" else 20)
        else:
            doc.blocks.new("PIN").add_circle((0, 0), 3)
            base = doc.blocks.new("BASE")
            base.add_circle((0, 0), 20)
            base.add_blockref("PIN", (0, 0))  # intentionally nested
            doc.modelspace().add_blockref("BASE", (0, 0))
            doc.modelspace().add_blockref("PIN", (0, 0)).grid((1, 2), (1, 10))
        doc.saveas(target)
    files = {
        "valid.csv": (HEADER + GOOD, "utf-8-sig"),
        "gb.csv": (HEADER + GOOD, "gb18030"),
        "same.csv": (HEADER + GOOD.replace("定位销", "底板"), "utf-8"),
        "bad.csv": (HEADER + "A,销钉,,none.dwg,PIN\na,销钉,0,,PIN\n", "utf-8"),
        "mismatch.csv": (HEADER + GOOD.replace("销,2", "销,3"), "utf-8"),
        "minimal.csv": ("图号,名称,数量,零件图\nA,零件,1,part.dxf\n", "utf-8"),
    }
    for file, (content, encoding) in files.items():
        (folder / file).write_bytes(content.encode(encoding))


class CheckBom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name) / "明细表 fixtures"
        cls.folder.mkdir()
        samples(cls.folder)

    def invoke(self, file, expected=0, assembly=None):
        args = [sys.executable, "-I", "-B", str(SCRIPT), str(self.folder / file)]
        if assembly:
            args.extend(["--assembly", str(self.folder / assembly)])
        proc = subprocess.run(
            args,
            cwd=self.folder.parent,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(proc.returncode, expected, proc.stderr or proc.stdout)
        self.assertEqual(len(proc.stdout.splitlines()), 1)
        out = json.loads(proc.stdout)
        self.assertEqual(out["ok"], expected == 0)
        return out

    def test_rectangular_and_nested(self):
        result = self.invoke("valid.csv", assembly="assembly.dxf")
        self.assertEqual(result["assembly"]["checked"], 2)
        self.assertFalse(result["warnings"])

    def test_gb18030(self):
        self.assertEqual(self.invoke("gb.csv")["rows"], 2)

    def test_same_name(self):
        self.assertIn("同名不同图号", self.invoke("same.csv")["warnings"][0])

    def test_row_errors(self):
        errors = str(self.invoke("bad.csv", 1)["errors"])
        for error in ("缺数量", "不存在", "重复", "正整数", "缺零件图"):
            self.assertIn(error, errors)

    def test_mismatch(self):
        result = self.invoke("mismatch.csv", 1, "assembly.dxf")
        self.assertIn("装配数量 2", result["errors"][0])

    def test_optional_column(self):
        self.assertEqual(self.invoke("minimal.csv")["rows"], 1)
        self.assertIn("块名", self.invoke("minimal.csv", 1, "assembly.dxf")["errors"][0])

    def test_input_error(self):
        self.invoke("missing.csv", 2)
        self.invoke("valid.csv", 2, "assembly.dwg")

    def test_explicit_argv(self):
        main = runpy.run_path(str(SCRIPT))["main"]
        for args, expected in ((["valid.csv"], 0), (["bad.csv"], 1), ([], 2)):
            with self.subTest(args=args), redirect_stdout(io.StringIO()) as output:
                status = main([str(self.folder / name) for name in args])
                self.assertEqual(status, expected)
                self.assertEqual(json.loads(output.getvalue())["ok"], expected == 0)


if __name__ == "__main__":
    unittest.main()
