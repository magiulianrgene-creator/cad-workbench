"""CLI for generating and checking local CAD files."""

import argparse
import json
import sys
from importlib.metadata import PackageNotFoundError, version

COMMANDS = {
    "plate": "Write a DXF plate outline and optionally a STEP solid",
    "inspect": "Read DXF units, layer references and model-space entity counts",
    "render": "Render a DXF layout to SVG",
    "bom": "Check a CSV parts list and optionally count DXF block inserts",
    "interference": "Measure separation and overlap in a STEP assembly",
    "doctor": "Report the Python environment and installed CAD libraries",
}


def doctor():
    modules = {}
    for package in ("ezdxf", "shapely", "Pillow", "cadquery"):
        try:
            modules[package] = version(package)
        except PackageNotFoundError:
            modules[package] = None
    ready = all(modules[name] for name in ("ezdxf", "shapely", "Pillow"))
    print(
        json.dumps(
            {
                "ok": ready,
                "python": sys.version.split()[0],
                "modules": modules,
                "step_installed": bool(modules["cadquery"]),
            }
        )
    )
    return 0 if ready else 1


def main(argv=None):
    """Run one subcommand and forward its exit status."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="cad-workbench", description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "command",
        choices=COMMANDS,
        metavar="COMMAND",
        help="\n".join(f"{key:14} {text}" for key, text in COMMANDS.items()),
    )
    if not args:
        parser.print_help()
        return 0
    command = parser.parse_args(args[:1]).command
    if command == "doctor":
        argparse.ArgumentParser(
            prog="cad-workbench doctor", description=COMMANDS[command]
        ).parse_args(args[1:])
        return doctor()
    if command in ("inspect", "render"):
        from . import drawing

        return drawing.main(args)
    if command == "plate":
        from . import plate

        return plate.main(args[1:])
    if command == "bom":
        from . import bom

        return bom.main(args[1:])
    from . import interference

    return interference.main(args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
