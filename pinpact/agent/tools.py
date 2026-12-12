"""Agent 的工具层。

每个工具做一件确定的事，输入输出都必须是可 JSON 序列化的小对象——
因为它们要进 LLM 的上下文。判断留给模型，计算留在这里。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .. import fix, report
from ..model import Diagnostic, McuProfile, Netlist, PinFact
from ..netlist import load_netlist
from ..rules import load_profile, run_all
from ..scan import scan_dir


@dataclass
class AgentState:
    """一次任务的全部上下文。工具读它、改它，模型只看摘要。"""

    project: Path
    firmware: Path | None
    mcu: str
    module: str
    rules_dir: Path
    netlist: Netlist | None = None
    facts: list[PinFact] = field(default_factory=list)
    profile: McuProfile | None = None
    diags: list[Diagnostic] = field(default_factory=list)
    fixed: list[str] = field(default_factory=list)
    allow_write: bool = False  # 默认只读：不加 --apply 不许改文件
    efuse: object | None = None  # 板子的 eFuse 事实，用来抑制前提不成立的告警
    port: str = ""               # 串口；给了才允许 Agent 自己读板子


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    fn: object

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


# ---------------- 具体工具 ----------------


def tool_read_netlist(state: AgentState) -> dict:
    state.netlist = load_netlist(state.project)
    gpio = {}
    try:
        state.profile = state.profile or load_profile(state.rules_dir, state.mcu)
        gpio = state.netlist.gpio_map(state.profile.pin_aliases)
        mcu_ref = state.netlist.find_mcu().ref
    except ValueError:
        mcu_ref = ""
    return {
        "components": len(state.netlist.components),
        "nets": len(state.netlist.nets()),
        "mcu": mcu_ref,
        "mcu_pins_used": len(gpio),
        "source": state.netlist.source,
    }


def tool_scan_firmware(state: AgentState) -> dict:
    if state.firmware is None:
        return {"skipped": True, "reason": "未提供固件目录（无固件模式）"}
    state.facts = scan_dir(state.firmware)
    return {
        "files": len({f.file for f in state.facts}),
        "facts": len(state.facts),
        "sample": [
            {"name": f.name, "value": f.value, "where": f.where} for f in state.facts[:5]
        ],
    }


def tool_check_rules(state: AgentState) -> dict:
    if state.netlist is None:
        return {"error": "先调用 read_netlist"}
    if state.profile is None:
        state.profile = load_profile(state.rules_dir, state.mcu)
    state.diags = run_all(state.netlist, state.facts, state.profile, state.module, state.efuse)
    c = report.counts(state.diags)
    return {
        "counts": c,
        "items": [
            {
                "id": d.id,
                "severity": d.severity,
                "title": d.title,
                "location": d.location(),
            }
            for d in state.diags
        ],
    }


def tool_apply_fix(state: AgentState) -> dict:
    if state.firmware is None:
        return {"skipped": True, "reason": "无固件目录，没有可改的代码"}
    patches = fix.plan(state.diags)
    if not patches:
        return {"applied": [], "reason": "没有可自动修复的项（只处理引脚脱钩）"}
    planned = [f"{p.file}:{p.line} {p.old}->{p.new}" for p in patches]
    if not state.allow_write:
        return {
            "dry_run": True,
            "planned": planned,
            "note": "只读模式：加 --apply 才会真的改文件",
        }
    applied = fix.apply(patches, state.firmware)
    state.fixed = [f"{p.file}:{p.line} {p.old}->{p.new}" for p in applied if p.ok]
    failed = [f"{p.file}:{p.line} {p.note}" for p in applied if not p.ok]
    return {"applied": state.fixed, "failed": failed}


def tool_verify(state: AgentState) -> dict:
    if state.netlist is None or state.profile is None:
        return {"error": "先调用 read_netlist 与 check_rules"}
    facts = scan_dir(state.firmware) if state.firmware else []
    state.diags = run_all(state.netlist, facts, state.profile, state.module, state.efuse)
    c = report.counts(state.diags)
    return {"counts": c, "passed": c["fatal"] == 0}


def tool_write_report(state: AgentState, out: str | None = None) -> dict:
    if state.netlist is None or state.profile is None:
        return {"error": "先调用 read_netlist"}
    tier = "L1 实物验证" if state.profile.status == "verified" else "规则表 draft（引脚未复核）"
    md = report.render_markdown(
        state.diags, state.netlist, state.mcu, state.module, tier,
        state.profile.status != "verified",
    )
    if not state.allow_write:
        import tempfile

        target = Path(tempfile.gettempdir()) / "pinpact-report.md"
        target.write_text(md, encoding="utf-8")
        return {"dry_run": True, "path": str(target), "bytes": len(md)}
    target = Path(out) if out else state.project / "report.md"
    if state.project.is_file():
        target = state.project.parent / (out or "report.md")
    target.write_text(md, encoding="utf-8")
    return {"path": str(target), "bytes": len(md)}


def tool_read_efuse(state: AgentState) -> dict:
    """读板子的 eFuse（只读，会让板子复位一次）。

    这是唯一一个"要看真实硬件"的工具——用来把"前提"从猜测变成事实：
    Flash 电压若已被 eFuse 固定，GPIO12/45 那条告警就不该报。
    """
    if not state.port:
        return {
            "skipped": True,
            "reason": "没有给串口（--port）。eFuse 状态未知，规则会按最坏情况报。",
        }
    from .. import efuse as efuse_mod

    try:
        facts = efuse_mod.read_from_port(state.port, state.mcu)
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}", "port": state.port}
    if not facts.ok:
        return {"error": "读不到数据（板子没插好或端口不对）", "port": state.port}
    state.efuse = facts
    return {
        "chip": facts.chip,
        "flash_size": facts.flash_size,
        "mac": facts.mac,
        "flash_voltage": facts.state_text(),
        "applicable": facts.applicable,
        "forced": facts.forced,
    }


def build_tools() -> list[ToolSpec]:
    return [
        ToolSpec(
            "read_netlist",
            "读取工程网表（.eprj3 或嘉立创 CLI 导出的网表 JSON），返回元件数、网络数、主控位号。必须先调用。",
            {"type": "object", "properties": {}, "required": []},
            tool_read_netlist,
        ),
        ToolSpec(
            "scan_firmware",
            "扫描固件源码里的引脚定义（#define / const / pinMode），返回文件数与定义数。没有固件目录时返回 skipped。",
            {"type": "object", "properties": {}, "required": []},
            tool_scan_firmware,
        ),
        ToolSpec(
            "read_efuse",
            "读连接在串口上的这块板子的 eFuse（只读，会让板子复位一次），拿到 Flash 电压是否已固定。"
            "没给串口时返回 skipped。读到结果后再跑 check_rules，能避免'前提不成立'的假警报。",
            {"type": "object", "properties": {}, "required": []},
            tool_read_efuse,
        ),
        ToolSpec(
            "check_rules",
            "运行芯片约束与一致性规则，返回按严重度分组的诊断列表。",
            {"type": "object", "properties": {}, "required": []},
            tool_check_rules,
        ),
        ToolSpec(
            "apply_fix",
            "自动修复引脚脱钩：只改引脚相关的数字字面量，改前备份。",
            {"type": "object", "properties": {}, "required": []},
            tool_apply_fix,
        ),
        ToolSpec(
            "verify",
            "修复后复检：重新跑规则，返回是否通过（无致命项即通过）。",
            {"type": "object", "properties": {}, "required": []},
            tool_verify,
        ),
        ToolSpec(
            "write_report",
            "把当前诊断渲染成中文 Markdown 报告并落盘。",
            {
                "type": "object",
                "properties": {"out": {"type": "string", "description": "输出路径，可省略"}},
                "required": [],
            },
            tool_write_report,
        ),
    ]


def call_tool(tools: list[ToolSpec], name: str, args: dict, state: AgentState) -> dict:
    for t in tools:
        if t.name == name:
            try:
                return t.fn(state, **(args or {}))
            except TypeError:
                return t.fn(state)
            except Exception as e:  # noqa: BLE001
                return {"error": f"{type(e).__name__}: {e}"}
    return {"error": f"没有名为 {name} 的工具"}
