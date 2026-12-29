# CAD Workbench

**English** · [简体中文](README.zh-CN.md) · [MIT](LICENSE)

Turn a hole pattern into a DXF drawing and a STEP solid from the same JSON file. Check hole clearances, compare a parts list with assembly blocks, and measure gaps between solids from the command line. All commands work on local files without starting a CAD application.

![A 160 × 90 × 12 mm plate shown as a dimensioned DXF plan and a shaded STEP model. Four 8 mm holes surround a 20 mm centre hole.](docs/images/plate.png)

[Input JSON](examples/plate.json) · [DXF drawing](examples/plate.dxf) · [STEP solid](examples/plate.step) · [Raw SVG preview](examples/plate.svg)

The image uses geometry read back from the example DXF and STEP files. Dimensions, centre marks and shading are annotations for this page. The exported DXF contains the outline and five circles.

## Try it on a plate

Download the source or clone the repository. Open a terminal in its root. The commands below use Python 3.12 and a virtual environment. On Windows, `py -3.12` can replace `python` in the first command.

```sh
python -m venv .venv
```

Activate the environment with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash. Install from this checkout.

```sh
python -m pip install .
cad-workbench doctor
cad-workbench plate examples/plate.json demo.dxf
cad-workbench inspect demo.dxf
cad-workbench render demo.dxf demo.svg
```

Open `demo.svg` in a browser. The plate command reports a minimum edge clearance of **11 mm** and a minimum web of **52 mm**. The inspector should find one closed outline (`LWPOLYLINE`) and five `CIRCLE` entities. Choose fresh output filenames on the next run. The parent directory must exist.

To export a solid and run the assembly checks, install the optional STEP dependencies in the same environment.

```sh
python -m pip install ".[step]"
cad-workbench plate examples/plate.json solid.dxf --step solid.step
cad-workbench interference examples/assembly.json
```

The STEP export checks the solid and its volume on readback. The sample volume is **166,617.35 mm³**. The assembly examples refer to [the included STEP file](examples/plate.step), so you can also run them before generating your own part.

## What changes when you lower the upper plate?

![Sections through the centre bore. A 15 mm vertical translation leaves a 3 mm gap. An 11 mm translation produces 1 mm of overlap.](docs/images/clearance.png)

Each plate is 12 mm thick. The two examples differ only in the vertical translation of the upper plate. The diagram shows a section through the centre bore. The overlap volume covers the full solids.

| Input | Upper plate Z | Result | Exit code |
| --- | ---: | --- | ---: |
| [assembly.json](examples/assembly.json) | 15 mm | `separate` · 3 mm gap | 0 |
| [overlap.json](examples/overlap.json) | 11 mm | `overlap` · 13,884.78 mm³ shared volume | 2 |

```sh
cad-workbench interference examples/overlap.json
```

Exit code **2** is intentional here. At exactly 12 mm the faces touch, so the pair is flagged as `contact_or_close` for review.

## Adapt the examples

### Change a hole or use a template

Edit a copy of [plate.json](examples/plate.json). All lengths are in millimetres. `origin` places the lower-left corner of the plate. Hole coordinates are relative to that corner. For example, `[40, 20]` plus the first local hole centre `[15, 15]` places it at `[55, 35]` in the drawing.

| Field | Meaning |
| --- | --- |
| `units`, `width`, `height`, `thickness` | Use `"mm"` and positive dimensions. |
| `holes` | One or more circular through-holes, each with `x`, `y` and `diameter`. |
| `min_edge_clearance` | Minimum distance from a hole rim to the plate edge. |
| `min_hole_clearance` | Minimum remaining material between two hole rims. |
| `layer` | Defaults to `"0"` for new drawings. A template requires an explicit existing, visible, unlocked, plottable layer. |

The clearance limits default to zero. Touching or intersecting holes and holes touching the edge are always rejected. To add the outline to an existing drawing, use `--template template.dxf` with a separate output file. Templates must be text DXF from R2000 through R2018 with `$INSUNITS` set to 4, valid layer references, and the standard `0` and `Defpoints` layers. Check the insertion position against the existing geometry yourself.

### Check the parts list

```sh
cad-workbench bom examples/bom.csv --assembly examples/assembly.dxf
```

The [CSV](examples/bom.csv) lists two plates. The [assembly drawing](examples/assembly.dxf) places two `PLATE` blocks side by side for counting. The STEP examples above use a separate stacked arrangement.

Keep the Chinese headers `图号` (part number), `名称` (name), `数量` (quantity), `零件图` (drawing path), and optionally `块名` (block name). Use UTF-8 or GB18030. Relative paths start at the CSV directory. The checker verifies that each part drawing exists and has content. With `--assembly` it also counts named model-space inserts, including rectangular arrays. It does not expand nested blocks. Some validation messages are in Chinese.

### Describe a STEP assembly

Supply 2–64 instances. Each needs a unique `id`, a relative `file` inside the assembly folder and an `xyz` translation. Optional `rxyz` rotations are in degrees around the fixed X, Y and Z axes through the world origin, in that order, before translation. The JSON report includes the nearest separated pair and up to 40 overlaps or near contacts. Check `truncated` when processing the report.

## Command reference

Run `cad-workbench --help` or `cad-workbench plate --help`. You can also use `python -m cad_workbench`. The included `Cad.ps1` is a Windows shortcut. Commands report JSON. The nonzero codes below distinguish findings from execution errors.

| Command | Purpose | Nonzero exit codes |
| --- | --- | --- |
| `plate` | Generate a DXF and optionally STEP | 1 for invalid geometry or export failure |
| `inspect` | Read DXF units, layers and entity counts | 2 for layer issues, 1 for read failure |
| `render` | Write an SVG of model space or `--layout NAME` | 1 for render failure |
| `bom` | Check CSV rows and optional block counts | 1 for discrepancies, 2 for input errors |
| `interference` | Check one STEP assembly pose | 2 for overlap, 1 for input or geometry errors |
| `doctor` | List Python and installed CAD libraries | 1 for missing base packages |

The public edition reads DXF directly. Convert DWG to a separate DXF before inspection. SVG output is a preview. The checks cover the supplied geometry and a single assembly pose. Verify tolerances, fit, travel and drawings separately before manufacture.

## Development

From the repository root, run `python -m unittest discover -s tests -v`. Tests use synthetic parts and temporary directories. The base install skips solid-model tests. Install `".[step]"` to exercise the full suite. For a reproducible bug report, include the command, `doctor` output and a minimal synthetic example. Keep customer drawings private.

Released under the [MIT License](LICENSE).
