"""只读核对明细表、零件图文件及装配 DXF 的顶层块数量。"""

import argparse
import csv
import io
import json
import sys
from collections import Counter
from pathlib import Path

REQUIRED = ("图号", "名称", "数量", "零件图")


def local(path):
    path = Path(path)
    if str(path).startswith(("\\\\", "//")):
        raise ValueError("只接受本地文件")
    return path


def load_csv(path):
    raw = path.read_bytes()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("gb18030")
    rows = csv.reader(io.StringIO(content, newline=""), strict=True)
    fields = [x.strip() for x in next(rows, [])]
    if len(set(fields)) != len(fields) or not set(REQUIRED).issubset(fields):
        raise ValueError("表头须含图号、名称、数量、零件图，列名不可重复")
    for row in rows:
        row = [value.strip() for value in row]
        if not any(row):
            continue
        if len(row) > len(fields):
            raise ValueError(f"第 {rows.line_num} 行列数超过表头")
        yield rows.line_num, dict(zip(fields, row + [""] * (len(fields) - len(row))))


def block_counts(path):
    if path.suffix.lower() != ".dxf":
        raise ValueError("装配图须为 DXF，DWG 请先在副本上另存为 DXF")
    import ezdxf

    counts = Counter()
    drawing = ezdxf.readfile(path)
    for ref in drawing.modelspace().query("INSERT"):
        # MINSERT uses the declared rectangular grid, even if cells overlap.
        counts[ref.dxf.name.casefold()] += ref.dxf.row_count * ref.dxf.column_count
    return counts


def check(path, assembly=None):
    path = local(path)
    errors, warnings = [], []
    numbers, names, blocks = {}, {}, {}
    rows = 0
    for line, row in load_csv(path):
        rows += 1
        number, name, qty, part = (row[key] for key in REQUIRED)
        key = number.casefold()
        tag = f"第 {line} 行" + (f"（{number}）" if number else "")
        if not number:
            errors.append(f"{tag} 缺图号")
        elif key in numbers:
            errors.append(f"{tag} 图号与第 {numbers[key]} 行重复")
        else:
            numbers[key] = line
        if not name:
            errors.append(f"{tag} 缺名称")
        elif number:
            previous = names.setdefault(name.casefold(), number)
            if previous.casefold() != key:
                warnings.append(f"{tag} 与 {previous} 同名不同图号，请核对规格")
        valid_qty = qty.isdecimal() and int(qty) > 0
        if not valid_qty:
            errors.append(f"{tag} 数量须为正整数" if qty else f"{tag} 缺数量")
        if not part:
            errors.append(f"{tag} 缺零件图路径")
        else:
            file = path.parent / local(part)
            if file.suffix.lower() not in {".dxf", ".dwg"}:
                errors.append(f"{tag} 零件图须为 DXF 或 DWG")
            elif not file.is_file() or not file.stat().st_size:
                errors.append(f"{tag} 零件图不存在或为空")
        if assembly:
            block = row.get("块名", "")
            if not block:
                warnings.append(f"{tag} 未指定块名，未核对块数量")
            elif block.casefold() in blocks:
                errors.append(f"{tag} 块名重复，无法单独核对数量")
            elif valid_qty:
                blocks[block.casefold()] = (tag, block, int(qty))

    if not rows:
        errors.append("明细表没有零件行")
    result = {"rows": rows, "errors": errors, "warnings": warnings}
    if assembly:
        counts = block_counts(local(assembly))
        if not blocks:
            errors.append("已指定装配图，但没有可核对的块名与数量")
        result["assembly"] = {
            "checked": len(blocks),
            "scope": "仅核对明细表指定的模型空间顶层 INSERT。矩形 MINSERT 按行列数相乘，不判断重合，不展开嵌套块、动态块或关联阵列。",
        }
        for key, (tag, name, qty) in blocks.items():
            if counts[key] != qty:
                errors.append(f"{tag} 块 {name} 明细数量 {qty}，装配数量 {counts[key]}")
    result["ok"] = not errors
    return result


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv=None) -> int:
    """Return 0 for a pass, 1 for discrepancies, or 2 for invalid input."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = Parser(prog="cad-workbench bom", description=__doc__)
    parser.add_argument("csv", help="明细表 CSV（UTF-8 或 GB18030），零件图路径相对于此表所在目录")
    parser.add_argument("--assembly", help="装配 DXF，按明细表的块名核对顶层插入数量")
    try:
        args = parser.parse_args(argv)
        result = check(args.csv, args.assembly)
        status = 0 if result["ok"] else 1
    except SystemExit as exc:
        # argparse uses SystemExit for --help, including when called as a library.
        return int(exc.code)
    except Exception as exc:
        result = {"ok": False, "errors": [str(exc) or type(exc).__name__], "warnings": []}
        status = 2
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
