"""Check one rigid STEP assembly pose in mm. World X, Y, Z rotations are in degrees."""

import json
import math
import sys
from itertools import combinations
from pathlib import Path

GAP_TOL_MM = 1e-7
VOLUME_TOL_MM3 = 1e-7


def _vector(value):
    if (
        not isinstance(value, list)
        or len(value) != 3
        or not all(type(x) in (float, int) and math.isfinite(x) for x in value)
    ):
        raise ValueError("expected [x,y,z] with finite numbers")
    return value


def _read_step(path, tag):
    try:
        import cadquery as cq
    except ImportError as exc:
        raise ImportError('Install STEP support with python -m pip install ".[step]"') from exc

    solids = cq.importers.importStep(str(path)).solids().vals()
    if not solids or not all(s.isValid() and s.Volume() > 0 for s in solids):
        raise ValueError(f"invalid solids in {tag}")
    return cq.Compound.makeCompound(solids)


def _instances(rows, folder):
    parts, shapes = {}, {}
    for row in rows:
        tag = row["id"]
        if not isinstance(tag, str) or not tag.strip() or tag in parts:
            raise ValueError("missing or duplicate instance id")
        filename = Path(row["file"])
        if (
            filename.is_absolute()
            or ".." in filename.parts
            or filename.suffix.lower() not in (".step", ".stp")
        ):
            raise ValueError("use relative STEP files inside the assembly folder")
        path = (folder / filename).resolve(strict=True)
        if not path.is_relative_to(folder) or not path.is_file():
            raise ValueError("STEP file outside assembly directory")
        if path not in shapes:
            shapes[path] = _read_step(path, tag)
        obj = shapes[path]
        angles = _vector(row.get("rxyz", [0, 0, 0]))
        for axis, angle in zip(((1, 0, 0), (0, 1, 0), (0, 0, 1)), angles):
            if angle:
                obj = obj.rotate((0, 0, 0), axis, angle)
        parts[tag] = obj.translate(_vector(row["xyz"]))
    return parts


def _pair(a, sa, b, sb):
    # Compound distance can be positive for a solid fully enclosed in another.
    # Compare individual solids so containment reaches the volume check too.
    left, right = sa.Solids(), sb.Solids()
    gap = min(x.distance(y) for x in left for y in right)
    if not math.isfinite(gap):
        raise ArithmeticError("invalid pair distance")
    volume = 0.0
    state = "separate"
    if gap <= GAP_TOL_MM:
        volume = sum(abs(x.Volume()) for x in sa.intersect(sb).Solids())
        if not math.isfinite(volume):
            raise ArithmeticError("invalid intersection")
        state = "overlap" if volume > VOLUME_TOL_MM3 else "contact_or_close"
    return dict(pair=[a, b], state=state, gap_mm=round(gap, 9), overlap_mm3=round(volume, 9))


def check(file):
    """Return a pairwise report for the instances in an assembly JSON file."""
    path = Path(file).resolve(strict=True)
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = doc.get("parts")
    if doc.get("units") != "mm" or not isinstance(rows, list) or not 2 <= len(rows) <= 64:
        raise ValueError("require units=mm and 2..64 STEP instances")
    parts = _instances(rows, path.parent)
    pairs = [_pair(a, sa, b, sb) for (a, sa), (b, sb) in combinations(parts.items(), 2)]
    conflicts = [p for p in pairs if p["state"] == "overlap"]
    close = [p for p in pairs if p["state"] == "contact_or_close"]
    clear = [p for p in pairs if p["state"] == "separate"]
    return {
        "parts": len(parts),
        "pairs": len(pairs),
        "overlaps": len(conflicts),
        "contact_or_close": len(close),
        "nearest_separated": min(clear, key=lambda p: p["gap_mm"], default=None),
        "review": (conflicts + close)[:40],
        "truncated": len(conflicts) + len(close) > 40,
        "pose_only": True,
    }


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print("Usage: interference ASSEMBLY.json\n" + __doc__)
        return 0
    try:
        if len(args) != 1:
            raise ValueError("interference ASSEMBLY.json")
        result = check(args[0])
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
        return 2 if result["overlaps"] else 0
    except Exception as exc:
        print(json.dumps({"error": str(exc)[:250]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
