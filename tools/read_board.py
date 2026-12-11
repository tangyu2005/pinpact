"""读一块板子的 eFuse，产出 JSON + Markdown 表格行（填 docs/板卡清单.md 用）。

用法：
    python tools/read_board.py --port COM30 --chip esp32s3 --row S3
    python tools/read_board.py --port COM7  --chip esp32  --row WROOM-32

说明：
    - 只读，不改板子；会让板子复位一次
    - 需要 esptool（`pip install esptool`），不需要 ESP-IDF
    - 串口号用设备管理器看：CH340/CH343/CP210x 那几个
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pinpact.efuse import read_from_port  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True, help="串口，如 COM30")
    ap.add_argument("--chip", default="esp32s3", choices=["esp32", "esp32s2", "esp32s3", "esp32c3", "esp32c6"])
    ap.add_argument("--row", default="", help="板卡清单里的行名，如 S3 / WROOM-32E")
    ap.add_argument("--out-dir", default="docs/samples")
    args = ap.parse_args()

    facts = read_from_port(args.port, args.chip)
    if not facts.ok:
        print(
            f"❌ 读不到数据（{args.port} 上可能没有板子，或连接失败）。\n"
            "   不会覆盖已有缓存——请确认板子插好、端口号正确后重试。",
            file=sys.stderr,
        )
        return 2
    if not facts.applicable:
        print(
            "ℹ️ 这块芯片没有 VDD_SPI/SDIO 电压 eFuse（例如 C3 的 Flash 在片内），"
            "「eFuse 是否固定」对它是 N/A，不是「未固定」。",
            file=sys.stderr,
        )
    elif not facts.forced:
        print(
            f"⚠️ 这块板的 Flash 电压**未固定**"
            + (f"，由 {facts.by_pin} 上电电平决定" if facts.by_pin else "")
            + " —— strapping 规则对它是**真风险**，不是假警报。",
            file=sys.stderr,
        )

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    # 按 MAC 命名：不同板子可能插在同一个 COM 口上，按端口命名会互相覆盖
    tag = (facts.mac or "").replace(":", "") or args.port.lower()
    js = out / f"efuse-{args.chip}-{tag}.json"
    js.write_text(facts.to_json(), encoding="utf-8", newline="")
    print(f"已存 {js}")
    print()
    print("表行（粘进 docs/板卡清单.md）：")
    force_col = "N/A" if not facts.applicable else (1 if facts.forced else 0)
    tieh_col = "N/A" if not facts.applicable else ("已固定" if facts.forced else f"未固定（{facts.by_pin or '引脚'}）")
    volt_col = "不适用" if not facts.applicable else (facts.flash_voltage or "由引脚决定")
    print(
        f"| {args.row or args.chip} | {facts.chip or args.chip} | {facts.flash_size} | "
        f"{force_col} | {tieh_col} | {volt_col} | "
        f"正常（{args.port}） | MAC {facts.mac} |"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
