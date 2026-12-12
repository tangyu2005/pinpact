"""PinPact 数据模型。

设计原则：三层分离（事实层 / 规则层 / 语义层）。
本文件只放数据结构，不含判断逻辑，便于后面接 .eprj3 解析器与 LLM 语义层。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

SEVERITY_ORDER = {"fatal": 0, "warn": 1, "info": 2}
SEVERITY_LABEL = {"fatal": "致命", "warn": "警告", "info": "建议"}

# 非 GPIO 的常见引脚名，避免把 3V3 里的 3 当成 IO3
_NON_GPIO = {
    "3V3", "5V", "GND", "VCC", "VDD", "VBUS", "VBAT", "VIN", "EN", "RST",
    "TX", "RX", "SDA", "SCL", "SCK", "MISO", "MOSI", "CS", "SS",
}

_GPIO_RE = re.compile(r"(?:GPIO|IO|P)?(\d{1,2})")


def gpio_of(pin_name: str) -> int | None:
    """从引脚名（IO5 / GPIO5 / 5）解析出 GPIO 编号；非 GPIO 返回 None。"""
    s = (pin_name or "").strip().upper()
    if not s or s in _NON_GPIO:
        return None
    m = _GPIO_RE.fullmatch(s)
    if not m:
        return None
    v = int(m.group(1))
    return v if 0 <= v <= 48 else None


@dataclass(frozen=True)
class PinRef:
    """一个器件引脚，及其连接的网络名。"""

    ref: str
    pin: str
    name: str = ""
    net: str = ""

    @property
    def gpio(self) -> int | None:
        # 有名字就以名字为准：3V3 / GND 这类电源脚不能回退去解析 pin 号
        if self.name:
            return gpio_of(self.name)
        return gpio_of(self.pin)


@dataclass
class Component:
    ref: str
    value: str
    footprint: str = ""
    pins: list[PinRef] = field(default_factory=list)
    props: dict[str, str] = field(default_factory=dict)


@dataclass
class Netlist:
    """规范化网表。.eprj3 解析器与 CLI 适配层都产出这个结构。"""

    name: str
    components: list[Component]
    source: str = ""

    def nets(self) -> dict[str, list[PinRef]]:
        out: dict[str, list[PinRef]] = {}
        for c in self.components:
            for p in c.pins:
                if p.net:
                    out.setdefault(p.net, []).append(p)
        return out

    def find_mcu(self) -> Component:
        """找主控：先看型号/厂商/属性里有没有 ESP32，再退回「引脚名像 GPIO」的判据。

        实测坑：ESP32-WROOM-32E 的 Name 字段可能被供应商写成 "2.4GHz"，
        真正型号在 Manufacturer Part 里，所以必须扫全部属性。
        """

        def haystack(c: Component) -> str:
            return " ".join([c.value, c.footprint, *c.props.values()]).upper()

        for c in self.components:
            if "ESP32" in haystack(c):
                return c
        for c in self.components:
            gpio_like = sum(
                1 for p in c.pins if re.fullmatch(r"(?:IO|GPIO)\d{1,2}", p.name.strip().upper())
            )
            if gpio_like >= 8:
                return c
        raise ValueError("工程里找不到 ESP32 器件，请确认 U1 的 value 字段")

    def gpio_map(self, aliases: dict[str, int] | None = None) -> dict[int, str]:
        """MCU 的 GPIO 编号 -> 网络名。aliases 用于 TXD0→1、SENSOR_VP→36 这类别名。"""
        mcu = self.find_mcu()
        out: dict[int, str] = {}
        for p in mcu.pins:
            g = p.gpio
            if g is None and aliases:
                g = aliases.get(p.name.strip().upper())
            if g is not None and p.net:
                out[g] = p.net
        return out


@dataclass(frozen=True)
class PinFact:
    """从固件源码抽出的引脚事实（确定性层，不含推断）。"""

    name: str
    value: int
    kind: str            # define / const / pinmode
    file: str
    line: int
    raw: str = ""
    direction: str = ""  # pinmode 专用：OUTPUT / INPUT / INPUT_PULLUP

    @property
    def where(self) -> str:
        return f"{self.file}:{self.line}"


@dataclass
class Diagnostic:
    """一条诊断。字段与评审模板对齐：必须有位号或代码位置。"""

    id: str
    severity: str
    title: str
    message: str
    ref: str = ""
    pin: str = ""
    gpio: int | None = None
    code: str = ""
    hint: str = ""
    precondition: str = ""
    rule_source: str = ""

    def sort_key(self) -> tuple[int, str]:
        return (SEVERITY_ORDER.get(self.severity, 9), self.id)

    def location(self) -> str:
        parts = []
        if self.ref:
            parts.append(self.ref)
        if self.pin:
            parts.append(self.pin)
        if self.code:
            parts.append(self.code)
        return " · ".join(parts)


@dataclass
class RuleGroup:
    """YAML 里的一条芯片级规则。"""

    id: str
    severity: str
    pins: list[int]
    title: str
    message: str
    hint: str = ""
    precondition: str = ""
    source: str = ""
    applies_to: str | None = None
    enabled: bool = True
    direction_check: str = ""   # 只对 pinmode 方向做判定的规则用


@dataclass
class McuProfile:
    mcu: str
    status: str = "draft"
    source: str = ""
    groups: list[RuleGroup] = field(default_factory=list)
    input_only: list[int] = field(default_factory=list)
    uart0: list[int] = field(default_factory=list)
    pin_aliases: dict[str, int] = field(default_factory=dict)
    # 决定 Flash 电压的那个脚：经典 ESP32 是 GPIO12(MTDI)，S3 是 GPIO45；C3 没有
    vdd_pin: int | None = None
    # strapping 脚上电需要的电平：{"down": 低, "up": 高}
    strapping_pull: dict[int, str] = field(default_factory=dict)
