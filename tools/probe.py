"""探针：摸清 .eprj3 工程目录结构。

用法：
    python tools/probe.py "D:\\path\\to\\project.eprj3"
    python tools/probe.py "D:\\path\\to\\project.eprj3" --sample 2000

输出：文件清单 + 每个 JSON 的顶层键 + 可能含网络/引脚的文件（命中关键词）+ 样例片段。
跑完把输出贴回来，据此实现 pinpact/netlist.py 的 load_eprj3()。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

# 命中这些词的文件，大概率含网表/器件/引脚数据
KEYWORDS = (
    "net", "nets", "pin", "pins", "pad", "pads", "line", "lines",
    "wire", "wires", "component", "components", "device", "devices",
    "footprint", "symbol", "sheet", "board", "pcb", "schematic",
)

MAX_PREVIEW_KEYS = 14


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024 or unit == "MB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n / 1:.1f} {unit}"
        n /= 1024.0
    return f"{n} B"


def _scan(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file())


def _describe_json(path: Path) -> tuple[str, str]:
    """返回 (摘要, 命中信息)。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception as e:  # noqa: BLE001
        return f"[JSON 解析失败: {type(e).__name__}]", ""
    if isinstance(data, dict):
        keys = [str(k) for k in data.keys()]
        hits = [k for k in keys if any(w in k.lower() for w in KEYWORDS)]
        head = ", ".join(keys[:MAX_PREVIEW_KEYS])
        more = "" if len(keys) <= MAX_PREVIEW_KEYS else f" …(+{len(keys) - MAX_PREVIEW_KEYS})"
        return f"object keys: {head}{more}", ("命中: " + ", ".join(hits)) if hits else ""
    if isinstance(data, list):
        sample = ""
        if data and isinstance(data[0], dict):
            sample = " sample keys: " + ", ".join(str(k) for k in list(data[0])[:8])
        return f"array len={len(data)}{sample}", ""
    return f"{type(data).__name__}", ""


def main() -> int:
    ap = argparse.ArgumentParser(description="探查 .eprj3 工程结构")
    ap.add_argument("path", help="工程目录（.eprj3 通常是文件夹）")
    ap.add_argument("--sample", type=int, default=1200, help="样例字符数上限")
    ap.add_argument("--max-files", type=int, default=60, help="最多列多少个文件")
    args = ap.parse_args()

    root = Path(args.path).expanduser()
    if not root.is_dir():
        print(f"不是目录：{root}\n（.eprj3 是文件夹工程，不是单文件）")
        return 2

    files = _scan(root)
    total = sum(p.stat().st_size for p in files)
    print(f"# 工程：{root}")
    print(f"# 文件 {len(files)} 个，合计 {_size(total)}")
    print()

    suspects: list[Path] = []
    for p in files[: args.max_files]:
        rel = p.relative_to(root).as_posix()
        size = p.stat().st_size
        suffix = p.suffix.lower()
        line = f"{size:>10}  {rel}"
        if suffix == ".json":
            summary, hit = _describe_json(p)
            print(line)
            if summary:
                print(f"            {summary}")
            if hit:
                print(f"            {hit}")
                suspects.append(p)
        else:
            print(line)
    if len(files) > args.max_files:
        print(f"... 还有 {len(files) - args.max_files} 个文件未列出")

    print()
    print("=" * 70)
    if suspects:
        print(f"# 最值得先看的 {len(suspects)} 个文件（顶键命中网络/引脚关键词）")
        for p in suspects[:3]:
            print()
            print(f"--- {p.relative_to(root).as_posix()} ---")
            text = p.read_text(encoding="utf-8", errors="replace")
            print(text[: args.sample])
    else:
        print("# 没有文件的顶键命中关键词，试试 --sample 调大后人工看前几个 JSON")

    print()
    print("# 下一步：把上面的结构贴回对话，据此实现 load_eprj3()")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
