"""从运行中的嘉立创EDA 客户端抓网表，落成 JSON。

前置：客户端必须已经打开并加载了工程（CLI 无法自己拉起，缺 WMIC）。

用法：
    python tools/fetch_netlist.py --list-sessions
    python tools/fetch_netlist.py --session <id> --out cases/A-ams1117/jlc_netlist.json
    python tools/fetch_netlist.py --session <id> --format Protel2 --out net.txt
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_EXE = r"D:\lceda\lceda-pro\lceda-pro.exe"
FORMATS = ["EasyEDA", "JLCEDA", "Protel2", "PADS", "Allegro", "DISA", "DSNET"]


def _run(exe: str, args: list[str]) -> tuple[int, str]:
    p = subprocess.run(
        [exe, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return p.returncode, (p.stdout or "").strip()


def _envelope(out: str) -> dict:
    try:
        return json.loads(out)
    except json.JSONDecodeError as e:
        raise SystemExit(f"CLI 返回的不是 JSON：{e}\n原始输出前 500 字：\n{out[:500]}")


def list_sessions(exe: str) -> int:
    rc, out = _run(exe, ["session", "list"])
    env = _envelope(out)
    sessions = env.get("value") or []
    if not sessions:
        print("没有活动 session。先在客户端里打开一个工程窗口（CLI 不能自己启动客户端）。")
        return 1
    for s in sessions:
        print(f"{s.get('sessionId')}  status={s.get('status')}  path={s.get('path')}  title={s.get('title')}")
    return 0


def fetch(exe: str, session: str, fmt: str, out_path: Path) -> int:
    code = f'return await eda.sch_Netlist.getNetlist("{fmt}");'
    with tempfile.TemporaryDirectory() as tmp:
        js = Path(tmp) / "net.js"
        js.write_text(code, encoding="utf-8")
        rc, out = _run(exe, ["invoke", "--session", session, "--code-file", str(js), "--timeout", "120000"])
    env = _envelope(out)
    if not env.get("ok"):
        err = env.get("error") or {}
        raise SystemExit(f"invoke 失败：{err.get('code')} {err.get('message')}")
    value = env.get("value")
    if not isinstance(value, str):
        raise SystemExit(f"返回类型异常：{type(value).__name__}")
    if not value:
        raise SystemExit(
            "返回空字符串。常见原因：session 是裸编辑器（没有工程）、或工程里没有原理图内容。"
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(value, encoding="utf-8")
    print(f"已写入 {out_path}  {len(value):,} 字符  格式={fmt}")
    if fmt in ("EasyEDA", "JLCEDA"):
        try:
            data = json.loads(value)
            comps = data.get("components") or {}
            pins = sum(len((c or {}).get("pinInfoMap") or {}) for c in comps.values())
            nets = set()
            for c in comps.values():
                for p in ((c or {}).get("pinInfoMap") or {}).values():
                    if p.get("net"):
                        nets.add(p["net"])
            print(f"元件 {len(comps)} 个，引脚 {pins} 个，网络 {len(nets)} 个")
        except json.JSONDecodeError:
            print("警告：返回的不是 JSON，无法统计")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="抓取嘉立创EDA 网表")
    ap.add_argument("--exe", default=DEFAULT_EXE, help="lceda-pro.exe 路径")
    ap.add_argument("--session", help="session id")
    ap.add_argument("--format", default="EasyEDA", choices=FORMATS)
    ap.add_argument("--out", help="输出文件路径")
    ap.add_argument("--list-sessions", action="store_true", help="列出当前 session")
    args = ap.parse_args()

    if not Path(args.exe).is_file():
        print(f"找不到 {args.exe}，用 --exe 指定", file=sys.stderr)
        return 2
    if args.list_sessions:
        return list_sessions(args.exe)
    if not args.session or not args.out:
        ap.error("需要 --session 和 --out（或 --list-sessions）")
    return fetch(args.exe, args.session, args.format, Path(args.out))


if __name__ == "__main__":
    raise SystemExit(main())
