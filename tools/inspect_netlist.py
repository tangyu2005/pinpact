"""查看嘉立创网表 JSON 的结构摘要（不依赖 pinpact 包）。

用法：
    python tools/inspect_netlist.py cases/B-lora/jlc_netlist.json
    python tools/inspect_netlist.py <file> --nets     # 额外打印每个网络的引脚
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--nets", action="store_true", help="打印网络 → 引脚明细")
    args = ap.parse_args()

    data = json.loads(Path(args.path).read_text(encoding="utf-8"))
    comps = data.get("components") or {}
    if not comps:
        print("components 为空：这个工程可能没有原理图内容")
        return 1

    net_pins: dict[str, list[str]] = {}
    total_pins = 0
    print(f"元件 {len(comps)} 个")
    print(f"{'位号':<8}{'型号':<30}{'封装':<26}{'引脚'}")
    for c in comps.values():
        props = c.get("props") or {}
        pins = c.get("pinInfoMap") or {}
        total_pins += len(pins)
        ref = str(props.get("Designator") or "")
        name = str(props.get("Name") or props.get("Manufacturer Part") or "")[:28]
        fp = str(props.get("Footprint") or props.get("Supplier Footprint") or "")[:24]
        print(f"{ref:<8}{name:<30}{fp:<26}{len(pins)}")
        for p in pins.values():
            net = (p.get("net") or "").strip()
            if net:
                net_pins.setdefault(net, []).append(f"{ref}.{p.get('number')}({p.get('name')})")

    print(f"\n引脚合计 {total_pins}，网络 {len(net_pins)} 个")
    if args.nets:
        print()
        for net, pins in sorted(net_pins.items(), key=lambda kv: -len(kv[1])):
            print(f"[{net}]  {len(pins)} 脚  " + ", ".join(pins[:12]) + (" ..." if len(pins) > 12 else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
