"""Read the DXF layer table and render a monochrome preview with ezdxf."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import ezdxf


def raw_layers(path):
    # Read original records before ezdxf's default-layer repair.
    from ezdxf.lldxf.encoding import decode_dxf_unicode
    from ezdxf.lldxf.tagger import ascii_tags_loader, binary_tags_loader
    from ezdxf.lldxf.validator import dxf_info

    def tags():
        with path.open("rb") as source:
            if source.read(22).startswith(b"AutoCAD Binary DXF"):
                source.seek(0)
                yield from binary_tags_loader(source.read())
                return
        with path.open("r", encoding="latin1") as source:
            info = dxf_info(source)
        enc = "utf-8-sig" if info.version >= "AC1021" else info.encoding
        with path.open("r", encoding=enc, errors="strict") as source:
            yield from ascii_tags_loader(source)

    scope = record = ""
    defined = set()
    used = set()
    duplicate = set()
    folded = set()
    for code, val in tags():
        if code == 0:
            record = val.strip().upper()
            if record == "ENDSEC":
                scope = ""
            continue
        if code == 2 and record == "SECTION":
            scope = val.strip().upper()
            record = ""
        elif code == 2 and scope == "TABLES" and record == "LAYER":
            name = decode_dxf_unicode(val)
            if name.casefold() in folded:
                duplicate.add(name)
            folded.add(name.casefold())
            defined.add(name)
        elif code == 8 and scope in {"BLOCKS", "ENTITIES"}:
            used.add(decode_dxf_unicode(val))
    if not defined:
        raise ValueError("DXF layer table missing or unreadable")
    return defined, used, duplicate


def inspect(path):
    if path.suffix.lower() != ".dxf":
        raise ValueError("expected a DXF file")
    layers, used, duplicates = raw_layers(path)
    doc = ezdxf.readfile(path)
    counts = Counter(obj.dxftype() for obj in doc.modelspace())
    defined = {s.casefold() for s in layers}
    undefined = sorted(name for name in used if name.casefold() not in defined)
    return dict(
        ok=not (undefined or duplicates),
        version=doc.dxfversion,
        insunits=doc.units,
        layers=sorted(layers),
        modelspace=dict(sorted(counts.items())),
        undefined_layers=undefined,
        duplicate_layers=sorted(duplicates),
    )


def render(args):
    from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration

    src = Path(args.input).resolve(strict=True)
    dest = Path(args.output)
    if src.suffix.lower() != ".dxf" or dest.suffix.lower() != ".svg":
        raise ValueError("DXF to new SVG only")
    if dest.exists():
        raise FileExistsError("destination exists")
    doc = ezdxf.readfile(src)
    space = doc.layouts.get(args.layout) if args.layout else doc.modelspace()
    backend = svg.SVGBackend()
    config = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK)
    Frontend(RenderContext(doc), backend, config=config).draw_layout(space)
    xml = backend.get_string(layout.Page(0, 0))
    if "<path" not in xml:
        raise ValueError("no renderable paths")
    with dest.open("x", encoding="utf-8") as handle:
        handle.write(xml)
    return dict(ok=True, layout=space.name, svg=dest.name, preview_only=True)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="cad-workbench", description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    view = commands.add_parser("inspect", help="list units, layers and model-space entity counts")
    view.add_argument("input", type=Path)
    draw = commands.add_parser("render", help="export a monochrome SVG preview")
    draw.add_argument("input", type=Path)
    draw.add_argument("output", type=Path)
    draw.add_argument("--layout", help="paper-space layout name (default is model space)")
    args = parser.parse_args(argv)
    try:
        data = inspect(args.input) if args.operation == "inspect" else render(args)
        print(json.dumps(data, ensure_ascii=False))
        return 0 if data["ok"] else 2
    except Exception as exc:
        print(
            json.dumps({"error": str(exc) or type(exc).__name__}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
