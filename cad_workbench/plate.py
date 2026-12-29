"""Create a new mm plate outline DXF and optional STEP. Hole XY is local to origin.

Usage: cad-workbench plate spec.json OUT.dxf [--template sheet.dxf] [--step OUT.step]
The outline is a plan view only. No drawing standards, machining tolerances, or
minimum web widths are inferred. A template must supply a usable, named layer.
"""

import argparse
import io
import json
import math
import os
import sys
from pathlib import Path

import ezdxf
from ezdxf.lldxf.tagwriter import TagWriter
from ezdxf.lldxf.validator import dxf_info
from shapely.geometry import Point, box


def check(ok, message):
    if not ok:
        raise ValueError(message)


def unique_fields(pairs):
    d = {}
    for key, value in pairs:
        check(key not in d, f"JSON 重复字段 {key}")
        d[key] = value
    return d


def number(value, name, *, positive=False):
    check(type(value) in (int, float) and math.isfinite(value), f"{name} 必须为有限数字")
    check(not positive or value > 0, f"{name} 必须大于零")
    return float(value)


def parse_spec(path):
    d = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields)
    req = {"units", "width", "height", "thickness", "holes"}
    allowed = req | {"layer", "origin", "min_edge_clearance", "min_hole_clearance"}
    check(isinstance(d, dict), "参数必须是 JSON 对象")
    check(req <= d.keys(), f"缺少字段 {sorted(req - d.keys())}")
    check(d.keys() <= allowed, f"未知字段 {sorted(d.keys() - allowed)}")
    check(d["units"] == "mm", "仅支持显式毫米单位 mm")
    w, h, t = [number(d[k], k, positive=True) for k in ("width", "height", "thickness")]
    xy = d.get("origin", [0, 0])
    check(isinstance(xy, list) and len(xy) == 2, "origin 需要 [X,Y]")
    x0, y0 = [number(v, "origin") for v in xy]
    check(
        math.isfinite(x0 + w) and math.isfinite(y0 + h) and x0 + w > x0 and y0 + h > y0,
        "坐标跨度不适合浮点表示",
    )
    e = number(d.get("min_edge_clearance", 0), "min_edge_clearance")
    g = number(d.get("min_hole_clearance", 0), "min_hole_clearance")
    check(min(e, g) >= 0, "净距不可为负")
    check(isinstance(d["holes"], list) and d["holes"], "holes 需要至少一个通孔")
    plate = box(0, 0, w, h)
    holes = []
    min_edge, min_web = math.inf, math.inf
    for i, item in enumerate(d["holes"], 1):
        check(
            isinstance(item, dict) and set(item) == {"x", "y", "diameter"},
            f"孔 {i} 只能包含 x、y 和 diameter",
        )
        p = Point(number(item["x"], "x"), number(item["y"], "y"))
        r = number(item["diameter"], "diameter", positive=True) / 2
        check(plate.contains(p) and r > 0, f"孔 {i} 圆心不在板内或直径过小")
        # Exact radius subtraction avoids polygon approximation of circular holes.
        edge = plate.boundary.distance(p) - r
        check(edge > 0 and edge >= e, f"孔 {i} 触边、越界或边缘净距不足，实测 {edge:g} mm")
        min_edge = min(min_edge, edge)
        for j, (x, y, radius) in enumerate(holes, 1):
            web = math.hypot(p.x - x, p.y - y) - r - radius
            check(web > 0 and web >= g, f"孔 {j}/{i} 相交、相切或净距不足，实测 {web:g} mm")
            min_web = min(min_web, web)
        holes.append((p.x, p.y, r))
    stats = {"min_edge_mm": min_edge, "min_web_mm": min_web if len(holes) > 1 else None}
    return d.get("layer"), (x0, y0, w, h, t, holes), stats


def template_source(path):
    """Preserve all source bytes except HANDSEED and new entities in ENTITIES."""
    check(path.suffix.lower() == ".dxf", "模板须为 DXF 副本，不能直接写 DWG")
    data = path.read_bytes()
    check(not data.startswith(b"AutoCAD Binary DXF"), "请先另存为文本 DXF")
    info = dxf_info(io.StringIO(data.decode("latin1"), newline=None))
    check(
        info.version in {"AC1015", "AC1018", "AC1021", "AC1024", "AC1027", "AC1032"},
        "仅支持 R2000 至 R2018 的文本 DXF 模板",
    )
    codec = "utf-8" if info.version >= "AC1021" else info.encoding
    lines = data.splitlines(keepends=True)
    layers, refs = set(), set()
    section = record = ""
    end, seed = [], []
    for i in range(0, len(lines) - 1, 2):
        code = int(lines[i].strip())
        value = lines[i + 1].strip()
        if code == 0:
            if value == b"ENDSEC":
                if section == b"ENTITIES":
                    end.append(i)
                section = ""
            record = value
        elif not section and record == b"SECTION" and code == 2:
            section = value
        elif section == b"TABLES" and record == b"LAYER" and code == 2:
            name = value.decode(codec)
            check(name not in layers, "原图层有重名，拒绝输出")
            layers.add(name)
        elif section in (b"ENTITIES", b"BLOCKS") and code == 8:
            refs.add(value.decode(codec).casefold())
        elif section == b"HEADER" and code == 9 and value == b"$HANDSEED":
            seed.append(i + 3)
    folded = {s.casefold() for s in layers}
    check({"0", "defpoints"} <= folded, "原图缺少 0 或 Defpoints，ezdxf 可能自动补层，已拒绝")
    check(len(layers) == len(folded) and refs <= folded, "存在重名或未定义图层引用，已拒绝")
    check(
        len(seed) == len(end) == 1 and seed[0] < end[0] and int(lines[seed[0] - 1]) == 5,
        "模板需要唯一的 $HANDSEED 与 ENTITIES 段",
    )
    doc = ezdxf.read(io.StringIO(data.decode(codec), newline=None))
    check(doc.units == 4, "模板 $INSUNITS 必须明确为 4（mm）")
    check(layers == {entry.dxf.name for entry in doc.layers}, "读取模板发生图层变化，已拒绝")
    check(doc.dxfversion == info.version, "模板版本读取不一致")
    return doc, (lines, seed[0], end[0], codec)


def encode(doc, source, entities):
    stream = io.StringIO()
    if source is None:
        doc.write(stream)
        return stream.getvalue().encode(doc.output_encoding), doc.output_encoding
    lines, seed, end, codec = source
    writer = TagWriter(stream, dxfversion=doc.dxfversion)
    for entity in entities:
        entity.export_dxf(writer)
    eol = b"\r\n" if lines[seed].endswith(b"\r\n") else b"\n"
    lines[seed] = str(doc.entitydb.handles).encode("ascii") + eol
    lines.insert(end, stream.getvalue().encode(codec).replace(b"\n", eol))
    return b"".join(lines), codec


def draw(template, layer, dims):
    if template:
        doc, source = template_source(template)
    else:
        doc, source = ezdxf.new("R2010", units=4), None
        layer = "0" if layer is None else layer
    names = {entry.dxf.name for entry in doc.layers}
    check(isinstance(layer, str) and layer in names, "请明确指定模板已有的 layer，禁止补层")
    item = doc.layers.get(layer)
    check(
        layer.casefold() != "defpoints"
        and "|" not in layer
        and item.dxf.get("plot", 1)
        and not (item.is_locked() or item.is_off() or item.is_frozen()),
        "目标图层为定义点、外参、已锁定、关闭、冻结或不打印",
    )
    x, y, w, h, _, holes = dims
    attrs = {"layer": layer}
    space = doc.modelspace()
    count = len(space)
    corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    added = [space.add_lwpolyline(corners, close=True, dxfattribs=attrs)]
    added.extend(space.add_circle((x + a, y + b), r, dxfattribs=attrs) for a, b, r in holes)
    raw, codec = encode(doc, source, added)
    saved = ezdxf.read(io.StringIO(raw.decode(codec), newline=None))
    check(
        saved.units == 4 and names == {entry.dxf.name for entry in saved.layers},
        "写出时图层或单位发生变化",
    )
    check(len(saved.modelspace()) == count + len(added), "模型空间实体数复核失败")
    for entity in added:
        target = saved.entitydb.get(entity.dxf.handle)
        check(
            target and target.dxf.layer == layer and target.dxftype() == entity.dxftype(),
            "新增实体回读失败",
        )
        if entity.dxftype() == "LWPOLYLINE":
            check(target.closed and list(target.get_points("xy")) == corners, "板框回读不一致")
        else:
            check(
                target.dxf.center == entity.dxf.center and target.dxf.radius == entity.dxf.radius,
                "孔位或半径回读不一致",
            )
    audit = saved.audit()
    check(
        not audit.errors and not audit.fixes,
        f"DXF 需修复，终止输出。错误 {len(audit.errors)} 项，修复 {len(audit.fixes)} 项",
    )
    return raw, layer


def make_solid(dims):
    try:
        import cadquery as cq
    except ModuleNotFoundError as e:
        if e.name != "cadquery":
            raise
        raise RuntimeError(
            'STEP support requires CadQuery. From the repository run python -m pip install ".[step]"'
        ) from e
    x, y, w, h, thickness, holes = dims
    part = cq.Workplane("XY").box(w, h, thickness, centered=(False, False, False))
    for a, b, r in holes:
        cutter = cq.Workplane("XY").center(a, b).circle(r).extrude(thickness)
        part = part.cut(cutter)
    solid = part.translate((x, y, 0)).val()
    expected = (w * h - sum(math.pi * r * r for _, _, r in holes)) * thickness
    check(
        solid.isValid()
        and len(solid.Solids()) == 1
        and math.isclose(solid.Volume(), expected, rel_tol=1e-8),
        "实体有效性或净体积校验失败",
    )
    return solid


def encode_step(solid):
    import cadquery as cq
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer

    stream = io.BytesIO()
    writer = STEPControl_Writer()
    check(
        writer.Transfer(solid.wrapped, STEPControl_AsIs) == IFSelect_RetDone
        and writer.WriteStream(stream) == IFSelect_RetDone,
        "STEP 写出失败",
    )
    raw = stream.getvalue()
    reader = STEPControl_Reader()
    check(
        reader.ReadStream("plate.step", io.BytesIO(raw)) == IFSelect_RetDone
        and reader.TransferRoots() == 1,
        "STEP 读取失败",
    )
    saved = cq.Shape.cast(reader.OneShape())
    check(
        saved.isValid()
        and len(saved.Solids()) == 1
        and math.isclose(saved.Volume(), solid.Volume(), rel_tol=1e-8),
        "STEP 回读实体体积不符",
    )
    return raw


def generate(argv=None):
    args = argparse.ArgumentParser(prog="cad-workbench plate", description=__doc__)
    args.add_argument("spec", type=Path, help="plate parameters in JSON")
    args.add_argument("out", type=Path, help="new DXF file")
    args.add_argument("--template", type=Path, help="existing ASCII DXF template in millimetres")
    args.add_argument("--step", type=Path, help="new STEP file (requires the step extra)")
    a = args.parse_args(argv)
    check(a.out.suffix.lower() == ".dxf", "目标图必须为 .dxf")
    check(not a.step or a.step.suffix.lower() in (".step", ".stp"), "实体须为 .step 或 .stp")
    for path in (a.out, a.step):
        if path is not None:
            check(
                not os.path.lexists(path) and path.parent.is_dir(), f"目标已存在或目录不存在 {path}"
            )
    layer, dims, result = parse_spec(a.spec)
    raw, actual = draw(a.template, layer, dims)
    if a.step:
        solid = make_solid(dims)
        step_data = encode_step(solid)
        result["volume_mm3"] = solid.Volume()
    with a.out.open("xb") as out:
        out.write(raw)
    if a.step:
        with a.step.open("xb") as out:
            out.write(step_data)
    return dict(
        result,
        dxf=str(a.out),
        layer=actual,
        holes=len(dims[-1]),
        units="mm",
        step=str(a.step) if a.step else None,
    )


def main(argv=None):
    try:
        print(json.dumps(generate(argv), ensure_ascii=False, allow_nan=False))
        return 0
    except Exception as exc:
        print(
            json.dumps({"error": str(exc) or type(exc).__name__}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
