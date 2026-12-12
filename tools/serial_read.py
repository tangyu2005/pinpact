"""读串口：复位板子并抓一段启动日志。

用法：
    python tools/serial_read.py --port COM4 --seconds 8
    python tools/serial_read.py --port COM4 --send i --seconds 3

为什么不用 arduino-cli monitor：它是交互式的、会一直挂着；
这个脚本"复位 → 读 N 秒 → 退出"，适合脚本化与抓启动横幅。
"""
from __future__ import annotations

import argparse
import sys
import time

try:
    import serial
except ImportError:
    print("需要 pyserial：pip install pyserial", file=sys.stderr)
    raise SystemExit(2)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--send", default=None, help="复位后发送的字符串，如 'i' 或 's'")
    args = ap.parse_args()

    try:
        ser = serial.Serial(args.port, args.baud, timeout=0.2)
    except Exception as e:  # noqa: BLE001
        print(f"打不开 {args.port}：{e}", file=sys.stderr)
        return 2

    # 标准复位时序：DTR 控 GPIO0，RTS 控 EN
    ser.setDTR(False)   # GPIO0 高 → 正常启动
    ser.setRTS(True)    # EN 拉低 → 复位
    time.sleep(0.12)
    ser.setRTS(False)   # 释放复位
    time.sleep(0.3)

    if args.send:
        time.sleep(0.6)
        ser.write(args.send.encode())
        ser.flush()

    deadline = time.time() + args.seconds
    buf = bytearray()
    while time.time() < deadline:
        chunk = ser.read(4096)
        if chunk:
            buf.extend(chunk)
    ser.close()

    text = buf.decode("utf-8", errors="replace")
    if not text.strip():
        print(f"（{args.seconds} 秒内没有收到任何数据）", file=sys.stderr)
        return 1
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
