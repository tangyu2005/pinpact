"""固件静态扫描：从 C / Arduino 源码里抽出引脚事实。

只做确定性抽取，不做语义推断。抽不到、或写法怪异的地方留空，
由 LLM 语义层补漏（并必须附 evidence），而不是在这里猜。
"""
from __future__ import annotations

import re
from pathlib import Path

from .model import PinFact

SUFFIXES = {".ino", ".c", ".cpp", ".cc", ".h", ".hpp"}

# #define LED_PIN 4      / #define BTN GPIO_NUM_0
_DEFINE = re.compile(
    r"^\s*#\s*define\s+([A-Za-z_]\w*)\s+(?:GPIO_NUM_)?(\d{1,2})\s*(?://.*)?$"
)
# const int ledPin = 4;  / constexpr uint8_t PIN = 4;
_CONST = re.compile(
    r"^\s*(?:static\s+)?(?:const|constexpr)\s+[\w:]+\s+([A-Za-z_]\w*)\s*=\s*(\d{1,2})\s*;"
)
# pinMode(4, OUTPUT)   / pinMode(PIN_LED, OUTPUT) —— 只取字面量那种
_PINMODE = re.compile(r"pinMode\s*\(\s*(\d{1,2})\s*,\s*(INPUT_PULLUP|INPUT_PULLDOWN|INPUT|OUTPUT)\s*\)")

_BLOCK_COMMENT = re.compile(r"/\*.*?\*/")
_LINE_COMMENT = re.compile(r"//.*$")


def _strip_comments(line: str) -> str:
    """去掉行内注释，避免 /* ... */ 挡掉整行匹配。"""
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", line)).rstrip()


def _rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def scan_file(path: Path, root: Path) -> list[PinFact]:
    facts: list[PinFact] = []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for i, line in enumerate(lines, 1):
        code = _strip_comments(line)
        if not code.strip():
            continue
        for m in _PINMODE.finditer(code):
            facts.append(
                PinFact(
                    name=f"pinMode:{m.group(2)}",
                    value=int(m.group(1)),
                    kind="pinmode",
                    file=_rel(path, root),
                    line=i,
                    raw=line.strip(),
                    direction=m.group(2),
                )
            )
        if code.lstrip().startswith("#"):
            m = _DEFINE.match(code)
            if m:
                facts.append(
                    PinFact(
                        name=m.group(1),
                        value=int(m.group(2)),
                        kind="define",
                        file=_rel(path, root),
                        line=i,
                        raw=line.strip(),
                    )
                )
            continue
        m = _CONST.match(code)
        if m:
            facts.append(
                PinFact(
                    name=m.group(1),
                    value=int(m.group(2)),
                    kind="const",
                    file=_rel(path, root),
                    line=i,
                    raw=line.strip(),
                )
            )
    return facts


def scan_dir(root: Path) -> list[PinFact]:
    """扫描固件目录，跳过构建产物与隐藏目录。"""
    skip = {"build", ".git", ".pio", "node_modules", ".vscode", "__pycache__"}
    facts: list[PinFact] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUFFIXES:
            continue
        if any(part in skip for part in path.parts):
            continue
        facts.extend(scan_file(path, root))
    # 同一个 (名字, 值, 位置) 去重
    seen = set()
    uniq: list[PinFact] = []
    for f in facts:
        key = (f.name, f.value, f.file, f.line)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(f)
    return uniq
