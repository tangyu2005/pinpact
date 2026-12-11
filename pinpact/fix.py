"""修复器：只改引脚相关的数字字面量。

纪律（写死在这里，不接受调用方放宽）：
1. 只处理 PIN_MISMATCH，且必须带 文件:行号；
2. 改前写 .bak，改完由调用方复检，复检不过可回滚；
3. 不新增、不删除行，只替换行内的那个数字。
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from .model import Diagnostic


def _read(path: Path) -> tuple[str, str]:
    """按 UTF-8 优先、GBK 兜底读取，返回 (文本, 编码)。

    Arduino 工程里有大量 GBK 注释，若一律按 UTF-8 解再写回，
    中文注释会被替换成问号——这是不可接受的副作用。
    """
    raw = path.read_bytes()
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8"


@dataclass
class Patch:
    file: str
    line: int
    old: int
    new: int
    ok: bool = False
    note: str = ""


def plan(diags: list[Diagnostic]) -> list[Patch]:
    patches: list[Patch] = []
    for d in diags:
        if d.id != "PIN_MISMATCH" or not d.code or d.gpio is None:
            continue
        m = re.fullmatch(r"(.+):(\d+)", d.code)
        if not m:
            continue
        old = None
        mm = re.search(r"GPIO(\d+)", d.hint or "")
        # 从消息里取"代码写的是 GPIOx"
        m2 = re.search(r"代码写的是 GPIO(\d+)", d.message or "")
        if m2:
            old = int(m2.group(1))
        elif mm:
            old = int(mm.group(1))
        if old is None:
            continue
        patches.append(Patch(file=m.group(1), line=int(m.group(2)), old=old, new=d.gpio))
    return patches


def apply(patches: list[Patch], firmware_dir: Path, dry_run: bool = False) -> list[Patch]:
    for p in patches:
        path = (firmware_dir / p.file).resolve()
        if not path.is_file():
            p.note = "文件不存在"
            continue
        try:
            path.relative_to(firmware_dir.resolve())
        except ValueError:
            p.note = "拒绝修改工程目录之外的文件"
            continue
        text, encoding = _read(path)
        lines = text.splitlines(keepends=True)
        if p.line < 1 or p.line > len(lines):
            p.note = "行号越界"
            continue
        line = lines[p.line - 1]
        new_line, n = re.subn(rf"(?<![\w]){p.old}(?![\w])", str(p.new), line, count=1)
        if n == 0:
            p.note = "该行找不到要替换的数字"
            continue
        if dry_run:
            p.ok = True
            p.note = "dry-run"
            continue
        backup = path.with_suffix(path.suffix + ".bak")
        if not backup.exists():
            shutil.copy2(path, backup)  # 原样备份，不做转码
        lines[p.line - 1] = new_line
        # newline="" 关键：默认文本模式会把 \n 再翻译成 \r\n，
        # 导致原本的 CRLF 变成 \r\r\n（每行多一个空行，行号全乱）
        with path.open("w", encoding=encoding, newline="") as fh:
            fh.write("".join(lines))
        p.ok = True
    return patches
