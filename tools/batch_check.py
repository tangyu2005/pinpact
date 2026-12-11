"""批量跑一批工程，产出一张"误报率样本表"。

用途：拿真实工程当样本，看规则会不会乱报。评审问"误报率多少"时，
     这张表就是答案——**数字小但真，比数字漂亮但没人信强**。

用法：
    python tools/batch_check.py --root cases
    python tools/batch_check.py --root D:\\samples --mcu esp32 --module wroom-32e
    python tools/batch_check.py --root cases --csv out.csv

识别规则：
    - 目录里有 netlist.json / jlc_netlist.json → 当作一个工程
    - 目录里有单个 *.json 且含 components 字段 → 当作一个工程
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pinpact.netlist import load_netlist  # noqa: E402
from pinpact.rules import detect_mcu_family, load_profile, run_all  # noqa: E402

RULES = ROOT / "rules"


def _looks_like_netlist(p: Path) -> bool:
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return False
    if not isinstance(data, dict):
        return False
    return isinstance(data.get("components"), (list, dict))


def find_projects(root: Path) -> list[Path]:
    found: list[Path] = []
    for d in sorted({p.parent for p in root.rglob("*.json")}):
        for name in ("netlist.json", "jlc_netlist.json"):
            if (d / name).is_file():
                found.append(d)
                break
    # 单文件工程（目录里没有约定名，但 json 本身像网表）
    for p in sorted(root.rglob("*.json")):
        if p.name in ("netlist.json", "jlc_netlist.json", "expected.json"):
            continue
        if p.parent in found:
            continue
        if _looks_like_netlist(p) and p.name.startswith(("jlc_", "net")):
            found.append(p)
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--mcu", default="auto", help="auto = 按工程主控自动选规则表")
    ap.add_argument("--module", default="")
    ap.add_argument("--rules", default=str(RULES))
    ap.add_argument("--csv", default=None, help="把结果写成 csv")
    args = ap.parse_args()

    root = Path(args.root)
    projects = find_projects(root)
    if not projects:
        print(f"{root} 下没找到可识别的网表", file=sys.stderr)
        return 2

    profiles: dict[str, object] = {}

    def profile_for(name: str):
        if name not in profiles:
            profiles[name] = load_profile(Path(args.rules), name)
        return profiles[name]

    rows = []
    print(f"{'工程':<28}{'芯片':<10}{'元件':>6}{'网络':>6}{'致命':>6}{'警告':>6}{'建议':>6}")
    print("-" * 74)
    for proj in projects:
        try:
            netlist = load_netlist(proj)
            fam = detect_mcu_family(netlist) if args.mcu == "auto" else args.mcu
            fam = fam or "esp32"
            profile = profile_for(fam)
            diags = run_all(netlist, [], profile, args.module)
        except Exception as e:  # noqa: BLE001
            print(f"{proj.name:<28}  读取失败：{type(e).__name__}: {e}")
            continue
        c = {"fatal": 0, "warn": 0, "info": 0}
        for d in diags:
            c[d.severity] = c.get(d.severity, 0) + 1
        ids = sorted({d.id for d in diags})
        print(
            f"{proj.name:<28}{fam:<10}{len(netlist.components):>6}{len(netlist.nets()):>6}"
            f"{c['fatal']:>6}{c['warn']:>6}{c['info']:>6}   {', '.join(ids)}"
        )
        rows.append({"project": proj.name, "mcu": fam, "path": str(proj), **c, "ids": ";".join(ids)})

    n = len(rows)
    fatal = sum(r["fatal"] for r in rows)
    clean = sum(1 for r in rows if r["fatal"] == 0 and r["warn"] == 0)
    print("-" * 64)
    print(f"合计 {n} 个工程；致命项共 {fatal} 条；零告警工程 {clean}/{n}")

    if args.csv and rows:
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"已写 {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
