"""网表查询小工具：按网络名或位号查连接。

用法：
    python tools/net_query.py cases/B-lora/jlc_netlist.json --net 3V3
    python tools/net_query.py cases/B-lora/jlc_netlist.json --ref U5
    python tools/net_query.py cases/B-lora/jlc_netlist.json --ref U6 --pins
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(path: str) -> tuple[dict, list[dict]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    comps = list((data.get("components") or {}).values())
    return data, comps


def ref_of(c: dict) -> str:
    return str((c.get("props") or {}).get("Designator") or "")


def name_of(c: dict) -> str:
    p = c.get("props") or {}
    return str(p.get("Name") or p.get("Manufacturer Part") or "")


def by_net(comps: list[dict], net: str) -> None:
    hits = []
    for c in comps:
        for p in (c.get("pinInfoMap") or {}).values():
            if (p.get("net") or "") == net:
                hits.append(f"{ref_of(c)}.{p.get('number')}({p.get('name')})")
    print(f"[{net}] {len(hits)} 脚")
    for h in hits:
        print("  " + h)


def by_ref(comps: list[dict], ref: str, show_pins: bool) -> None:
    for c in comps:
        if ref_of(c) != ref:
            continue
        print(f"{ref}  {name_of(c)}  {(c.get('props') or {}).get('Footprint','')}")
        pins = c.get("pinInfoMap") or {}
        if show_pins:
            for p in pins.values():
                print(f"  {p.get('number'):>3}  {p.get('name'):<14} -> {p.get('net')}")
        else:
            nets = sorted({(p.get("net") or "") for p in pins.values() if p.get("net")})
            print("  网络: " + ", ".join(nets))
        return
    print(f"没找到 {ref}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--net")
    ap.add_argument("--ref")
    ap.add_argument("--pins", action="store_true", help="配合 --ref 打印每个引脚")
    args = ap.parse_args()
    _, comps = load(args.path)
    if args.net:
        by_net(comps, args.net)
    if args.ref:
        by_ref(comps, args.ref, args.pins)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
