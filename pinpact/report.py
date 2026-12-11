"""报告渲染：Markdown 报告 + pins.h 生成。

报告是给人看的，所以每条必须回答三个问题：在哪、为什么错、怎么改。
"""
from __future__ import annotations

import datetime as _dt
import re as _re

from .model import Diagnostic, Netlist, SEVERITY_LABEL

_ORDER = ["fatal", "warn", "info"]
_TITLE = {"fatal": "致命", "warn": "警告", "info": "建议"}


def counts(diags: list[Diagnostic]) -> dict[str, int]:
    c = {"fatal": 0, "warn": 0, "info": 0}
    for d in diags:
        c[d.severity] = c.get(d.severity, 0) + 1
    return c


def render_markdown(
    diags: list[Diagnostic],
    netlist: Netlist,
    mcu: str,
    module: str,
    tier: str,
    draft_rules: bool,
) -> str:
    c = counts(diags)
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines: list[str] = []
    lines.append("# PinPact 检查报告")
    lines.append("")
    lines.append(f"- 工程：`{netlist.name}`")
    lines.append(f"- 目标：**{mcu}**" + (f" / `{module}`" if module else ""))
    lines.append(f"- 置信级：{tier}")
    lines.append(f"- 时间：{now}")
    lines.append(f"- 结论：**致命 {c['fatal']} · 警告 {c['warn']} · 建议 {c['info']}**，共 {len(diags)} 条")
    lines.append("")
    if draft_rules:
        lines.append("> 约束表状态为 `draft`，引脚编号尚未逐条复核，结论仅供参考；复核后会把状态改为 `verified`。")
        lines.append("")
    if c["fatal"]:
        lines.append("> **有致命项，不建议现在下单打样。**")
        lines.append("")

    for sev in _ORDER:
        group = [d for d in diags if d.severity == sev]
        if not group:
            continue
        lines.append(f"## {_TITLE[sev]}（{len(group)}）")
        lines.append("")
        for i, d in enumerate(group, 1):
            lines.append(f"### {sev[0].upper()}{i} · {d.title}")
            lines.append("")
            loc = d.location()
            if loc:
                lines.append(f"- **位置**：{loc}")
            lines.append(f"- **说明**：{d.message}")
            if d.hint:
                lines.append(f"- **处理**：{d.hint}")
            if d.precondition:
                lines.append(f"- **前提**：{d.precondition}")
            if d.rule_source:
                lines.append(f"- **规则来源**：{d.rule_source}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


_AUTO_NET = _re.compile(r"^(?:GPIO\d{1,2}|\$\S*|NET\d+)$", _re.I)


def _sanitize(name: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in name.upper()).strip("_")


def _macro_for(net: str, netlist: Netlist) -> tuple[str, str]:
    """决定宏名。自动命名的网络（GPIO12 / $1N779）改用对端位号，至少能定位。

    返回 (宏名, 备注)。
    """
    if not _AUTO_NET.match(net):
        return "PIN_" + _sanitize(net), net
    try:
        mcu_ref = netlist.find_mcu().ref
    except ValueError:
        mcu_ref = ""
    for p in netlist.nets().get(net, []):
        if p.ref != mcu_ref:
            return "PIN_" + _sanitize(f"{p.ref}_{p.pin}"), f"{net}（自动命名）"
    return "PIN_" + _sanitize(net), net


def render_pins_h(netlist: Netlist, aliases: dict[str, int] | None = None) -> str:
    """由网表反向生成引脚映射，作为唯一可信源。aliases 用于 TXD0→1 这类别名。"""
    gpio_map = netlist.gpio_map(aliases)
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    rows = []
    used: dict[str, str] = {}
    for gpio, net in sorted(gpio_map.items(), key=lambda kv: kv[1]):
        if "GND" in net.upper():
            continue
        macro, note = _macro_for(net, netlist)
        if macro in used:
            macro = f"{macro}_GPIO{gpio}"
        used[macro] = note
        rows.append((macro, gpio, note))
    lines = [
        "/* 由 PinPact 从原理图网表生成，请勿手工编辑。",
        f" * 工程：{netlist.name}",
        f" * 时间：{now}",
        " * 说明：网络名是自动生成的（如 GPIO12），宏名改用对端位号，便于定位。",
        " */",
        "#pragma once",
        "",
    ]
    for macro, gpio, note in rows:
        lines.append(f"#define {macro:<26} {gpio:<3} /* {note} */")
    return "\n".join(lines) + "\n"
