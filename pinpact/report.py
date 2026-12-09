"""报告渲染：Markdown 报告 + pins.h 生成。

报告是给人看的，所以每条必须回答三个问题：在哪、为什么错、怎么改。
"""
from __future__ import annotations

import datetime as _dt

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


def render_pins_h(netlist: Netlist) -> str:
    """由网表反向生成引脚映射，作为唯一可信源。"""
    gpio_map = netlist.gpio_map()
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    skip = {"GND"}
    rows = []
    for gpio, net in sorted(gpio_map.items(), key=lambda kv: kv[1]):
        if net.upper() in skip or "GND" in net.upper():
            continue
        macro = "PIN_" + "".join(ch if ch.isalnum() else "_" for ch in net.upper()).strip("_")
        rows.append((macro, gpio, net))
    lines = [
        "/* 由 PinPact 从原理图网表生成，请勿手工编辑。",
        f" * 工程：{netlist.name}",
        f" * 时间：{now}",
        " */",
        "#pragma once",
        "",
    ]
    for macro, gpio, net in rows:
        lines.append(f"#define {macro:<24} {gpio:<3} /* {net} */")
    return "\n".join(lines) + "\n"
