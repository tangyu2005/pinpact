"""Agent 主循环。

两种决策者共用同一套工具：
  - LLM 决策者：模型看工具返回，自己决定下一步（真 Agent）
  - 确定性决策者：固定顺序（--no-ai，也是 CI 与无密钥时的降级路径）

差别只在"谁决定下一步"，工具与判定完全一致——所以「AI 必要性」是可测的。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from . import llm
from .tools import AgentState, ToolSpec, build_tools, call_tool

SYSTEM_PROMPT = """你是 PinPact，一个硬件工程检查助手。你的任务是检查「原理图网表」和「固件源码」是否对得上，
并检查芯片级约束（strapping 引脚、内部 Flash/PSRAM 占用、UART0）。

规则：
1. 先调用 read_netlist，否则没有数据。
2. 如果用户给了串口，**先调用 read_efuse 读这块板子**——Flash 电压是否被固定会改变结论；
   没给串口就不要猜，直接按最坏情况报。
3. 有固件目录时调用 scan_firmware；没有就跳过（无固件模式）。
4. 调用 check_rules 拿到诊断。
5. 只有在存在引脚脱钩（PIN_MISMATCH）且有固件时才用 apply_fix；改完必须调用 verify 复检。
6. 最后调用 write_report 落盘。
7. 不要凭空推断引脚，一切结论必须来自工具返回。
8. 完成后用中文给出一句话结论：能打样 / 不能打样 / 需人工确认，并说明依据的条数。
最多 8 步。"""


@dataclass
class Step:
    tool: str
    args: dict
    why: str = ""
    result: dict = field(default_factory=dict)
    ms: int = 0


@dataclass
class Run:
    steps: list[Step]
    final: str
    mode: str


def _run_tool(tools: list[ToolSpec], state: AgentState, name: str, args: dict, why: str = "") -> Step:
    t0 = time.time()
    result = call_tool(tools, name, args, state)
    return Step(tool=name, args=args, why=why, result=result, ms=int((time.time() - t0) * 1000))


def run_deterministic(state: AgentState, goal: str) -> Run:
    """固定流程：读 → 扫 → 判 →（有脱钩就改 → 复检）→ 出报告。"""
    tools = build_tools()
    steps: list[Step] = []
    steps.append(_run_tool(tools, state, "read_netlist", {}, "先拿网表"))
    if state.port:
        steps.append(_run_tool(tools, state, "read_efuse", {}, "有串口，先读这块板子"))
    steps.append(_run_tool(tools, state, "scan_firmware", {}, "再扫固件"))
    steps.append(_run_tool(tools, state, "check_rules", {}, "跑规则"))
    has_mismatch = any(d.id == "PIN_MISMATCH" for d in state.diags)
    if has_mismatch and state.firmware is not None:
        steps.append(_run_tool(tools, state, "apply_fix", {}, "发现脱钩，尝试修复"))
        steps.append(_run_tool(tools, state, "verify", {}, "修复后复检"))
    steps.append(_run_tool(tools, state, "write_report", {}, "落盘报告"))
    c = _counts(state)
    verdict = "能打样" if c["fatal"] == 0 else "不能打样"
    return Run(
        steps=steps,
        final=f"{verdict}：致命 {c['fatal']} · 警告 {c['warn']} · 建议 {c['info']}（确定性流程）",
        mode="deterministic",
    )


def run_llm(state: AgentState, goal: str, cfg: dict) -> Run:
    tools = build_tools()
    schemas = [t.schema() for t in tools]
    messages: list[dict] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"目标：{goal}\n"
                f"工程：{state.project}\n固件：{state.firmware or '（未提供）'}\n"
                f"芯片：{state.mcu}  模组：{state.module or '未指定'}\n"
                f"串口：{state.port or '（未提供，不要调用 read_efuse）'}"
            ),
        },
    ]
    steps: list[Step] = []
    final = ""
    for _ in range(8):
        msg = llm.chat(cfg, messages, schemas)
        calls = msg.get("tool_calls") or []
        if not calls:
            final = (msg.get("content") or "").strip()
            break
        messages.append(
            {"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls}
        )
        for call in calls:
            fn = call.get("function") or {}
            name = fn.get("name") or ""
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            step = _run_tool(tools, state, name, args, why="模型决定")
            steps.append(step)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id") or name,
                    "content": json.dumps(step.result, ensure_ascii=False)[:2000],
                }
            )
    if not final:
        c = _counts(state)
        final = f"致命 {c['fatal']} · 警告 {c['warn']} · 建议 {c['info']}（达到步数上限）"
    return Run(steps=steps, final=final, mode="llm")


def _counts(state: AgentState) -> dict:
    c = {"fatal": 0, "warn": 0, "info": 0}
    for d in state.diags:
        c[d.severity] = c.get(d.severity, 0) + 1
    return c


def run(state: AgentState, goal: str, use_ai: bool = True) -> Run:
    cfg = llm.config() if use_ai else None
    if cfg is None:
        return run_deterministic(state, goal)
    return run_llm(state, goal, cfg)
