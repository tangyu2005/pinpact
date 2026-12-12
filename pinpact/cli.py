"""命令行入口：check / scan / fix。

只做编排，不含判定逻辑——判定在 rules.py，渲染在 report.py。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, fix, report
from .model import SEVERITY_LABEL
from .netlist import load_netlist
from .rules import load_profile, run_all
from .scan import scan_dir

DEFAULT_RULES = Path(__file__).resolve().parent.parent / "rules"


def _summ(diags) -> dict[str, int]:
    return report.counts(diags)


def _resolve_efuse(value: str | None):
    if not value:
        return None
    from . import efuse as efuse_mod

    return efuse_mod.resolve(value)


def cmd_check(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    firmware = Path(args.firmware).resolve() if args.firmware else None
    rules_dir = Path(args.rules).resolve() if args.rules else DEFAULT_RULES

    if not project.exists():
        print(f"找不到工程：{project}", file=sys.stderr)
        return 2
    if firmware is not None and not firmware.is_dir():
        print(f"找不到固件目录：{firmware}", file=sys.stderr)
        return 2

    netlist = load_netlist(project)
    facts = scan_dir(firmware) if firmware is not None else []

    efuse = None
    if args.efuse:
        from . import efuse as efuse_mod

        try:
            efuse = efuse_mod.resolve(args.efuse)
        except Exception as e:  # noqa: BLE001
            print(f"[eFuse 读取失败] {e}", file=sys.stderr)
            return 2
        if efuse:
            print(
                f"eFuse：{efuse.chip or '?'} · Flash {efuse.flash_size or '?'} · "
                f"Flash 电压 {efuse.state_text()}"
            )
    profile = load_profile(rules_dir, args.mcu)
    module = args.module or ""

    diags = run_all(netlist, facts, profile, module, efuse)
    tier = "L1 实物验证" if profile.status == "verified" else "规则表 draft（引脚未复核）"

    if args.fix:
        patches = fix.plan(diags)
        if patches:
            before_fatal = {d.id for d in diags if d.severity == "fatal"}
            print(f"计划修复 {len(patches)} 处：")
            applied = fix.apply(patches, firmware)
            for p in applied:
                mark = "OK" if p.ok else "!!"
                extra = f"  [{p.note}]" if not p.ok else ""
                print(f"  {mark} {p.file}:{p.line}  {p.old} -> {p.new}{extra}")
            diags = run_all(netlist, scan_dir(firmware) if firmware else [], profile, module, efuse)
            after_fatal = {d.id for d in diags if d.severity == "fatal"}
            left = _summ(diags).get("fatal", 0)
            if "PIN_MISMATCH" not in after_fatal and "PIN_MISMATCH" in before_fatal:
                tail = "复检通过" if left == 0 else f"脱钩已消除，仍有 {left} 项其它致命"
                print(f"L1 静态复检：{tail}")
            else:
                print(f"L1 静态复检：仍有 {left} 项致命（脱钩未完全消除）")
        else:
            print("没有可自动修复的项（只处理引脚脱钩）。")

    c = _summ(diags)
    print()
    print(f"PinPact {__version__} · {args.mcu.upper()}" + (f" / {module}" if module else "") + f" · {tier}")
    print(f"工程 {netlist.name} " + "." * 6 + f" {len(netlist.nets())} 网络 / {len(netlist.components)} 元件")
    fw_label = f"固件 {firmware.name}" if firmware else "固件 （未提供，跳过代码侧）"
    print(fw_label + "." * 8 + f" {len({f.file for f in facts})} 文件 / {len(facts)} 处引脚定义")
    print("-" * 52)
    print(f"致命 {c['fatal']} · 警告 {c['warn']} · 建议 {c['info']}          {len(diags)} 条")
    print()
    for d in diags:
        loc = d.location() or "-"
        print(f"[{SEVERITY_LABEL.get(d.severity, d.severity)}] {d.id:<20} {d.title:<14} {loc}")

    md = report.render_markdown(diags, netlist, args.mcu, module, tier, profile.status != "verified")
    if args.out:
        out = Path(args.out)
        out.write_text(md, encoding="utf-8")
        print(f"\n报告已写入 {out}")
    if args.pins_h:
        ph = Path(args.pins_h)
        ph.write_text(
            report.render_pins_h(netlist, profile.pin_aliases), encoding="utf-8", newline=""
        )
        print(f"pins.h 已写入 {ph}")

    if args.verbose:
        print()
        print(md)

    if args.as_json:
        print(json.dumps(
            {
                "version": __version__,
                "mcu": args.mcu,
                "module": module,
                "tier": tier,
                "counts": c,
                "diagnostics": [d.__dict__ for d in diags],
            },
            ensure_ascii=False,
            indent=2,
        ))

    if args.expect:
        ok = _check_expect(Path(args.expect), diags)
        print(f"\n期望对比：{'通过' if ok else '不通过'}")
        if not ok:
            return 1

    if c["fatal"] and not args.no_fail:
        return 1
    return 0


def _check_expect(path: Path, diags) -> bool:
    exp = json.loads(path.read_text(encoding="utf-8"))
    c = _summ(diags)
    ok = True
    for sev, want in (exp.get("counts") or {}).items():
        got = c.get(sev, 0)
        if got != want:
            print(f"  [X] {sev}: 期望 {want}，实际 {got}")
            ok = False
    ids = {d.id for d in diags}
    for want_id in exp.get("ids", []):
        if want_id not in ids:
            print(f"  [X] 缺少诊断 {want_id}")
            ok = False
    for forbid in exp.get("forbid_ids", []):
        if forbid in ids:
            print(f"  [X] 不该出现 {forbid}")
            ok = False
    return ok


def cmd_agent(args: argparse.Namespace) -> int:
    """Agent 模式：由模型决定下一步；无密钥或 --no-ai 时退化为确定性流程。"""
    from .agent import AgentState, run as run_agent

    project = Path(args.project).resolve()
    firmware = Path(args.firmware).resolve() if args.firmware else None
    if not project.exists():
        print(f"找不到工程：{project}", file=sys.stderr)
        return 2
    if firmware is not None and not firmware.is_dir():
        print(f"找不到固件目录：{firmware}", file=sys.stderr)
        return 2

    state = AgentState(
        project=project,
        firmware=firmware,
        mcu=args.mcu,
        module=args.module or "",
        rules_dir=Path(args.rules).resolve() if args.rules else DEFAULT_RULES,
        allow_write=args.apply,
        efuse=_resolve_efuse(args.efuse),
        port=args.port or "",
    )
    from .agent import llm as _llm

    cfg = _llm.config() if not args.no_ai else None
    if cfg:
        # 不打印密钥任何片段：演示录屏时这一行会被录进去
        print(f"模型：{cfg['model']} @ {cfg['base']}  key=已加载（{len(cfg['key'])} 位）")
        if not (cfg["key"].startswith("sk-") or "." in cfg["key"]):
            print("提示：这个 key 不以 sk- 开头。DeepSeek 的密钥应以 sk- 开头，"
                  "你复制到的可能是密钥 ID 而不是密钥本身。", file=sys.stderr)

    try:
        result = run_agent(state, args.goal, use_ai=not args.no_ai)
    except RuntimeError as e:
        print(f"\n[模型调用失败] {e}", file=sys.stderr)
        print(
            "排查顺序：\n"
            "  1. key 是否完整（各家格式不同；DeepSeek 以 sk- 开头）；\n"
            "  2. .env 里是否有空格、引号、换行残留；\n"
            "  3. 有的模型对 temperature 有硬要求，用 PINPACT_LLM_TEMPERATURE 调；\n"
            "  4. 用 --no-ai 验证流程本身是否正常（不依赖模型）。",
            file=sys.stderr,
        )
        return 2

    label = {"llm": "模型决策", "deterministic": "确定性流程（无密钥或 --no-ai）"}
    print(f"\nPinPact Agent · {label.get(result.mode, result.mode)} · 目标：{args.goal}")
    print("-" * 60)
    for i, s in enumerate(result.steps, 1):
        ok = "ERR" if "error" in s.result else "ok "
        brief = ", ".join(f"{k}={v}" for k, v in list(s.result.items())[:3] if not isinstance(v, (list, dict)))
        print(f"{i:>2}. [{ok}] {s.tool:<16} {s.ms:>5}ms  {brief}")
    print("-" * 60)
    print(result.final)
    return 0 if not any(d.severity == "fatal" for d in state.diags) else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pinpact", description="图纸与固件的引脚契约检查器")
    p.add_argument("--version", action="version", version=f"pinpact {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="检查工程与固件的一致性")
    c.add_argument("--project", required=True, help=".eprj3 工程目录，或含 netlist.json 的案例目录")
    c.add_argument("--firmware", default=None, help="固件源码目录（可省略：只查网表）")
    c.add_argument("--mcu", default="esp32s3", help="esp32 / esp32s3 / esp32c3")
    c.add_argument("--module", default="", help="模组型号，如 wroom-1-n8r8")
    c.add_argument("--efuse", default=None, help="eFuse 来源：COM 口（现场读）或 json 文件；用于抑制前提不成立的告警")
    c.add_argument("--rules", default=None, help="规则目录，默认用仓库自带 rules/")
    c.add_argument("--out", default=None, help="把 Markdown 报告写到该路径")
    c.add_argument("--pins-h", default=None, help="生成 pins.h 到该路径")
    c.add_argument("--fix", action="store_true", help="自动修复引脚脱钩（会写 .bak）")
    c.add_argument("--expect", default=None, help="与 expected.json 比对")
    c.add_argument("--json", action="store_true", dest="as_json", help="额外输出 JSON")
    c.add_argument("--verbose", action="store_true", help="打印完整报告")
    c.add_argument("--no-fail", action="store_true", help="有致命项也返回 0（用于观察）")
    c.set_defaults(func=cmd_check)

    a = sub.add_parser("agent", help="Agent 模式：模型自己决定查什么、改不改、何时停")
    a.add_argument("--project", required=True)
    a.add_argument("--firmware", default=None)
    a.add_argument("--mcu", default="esp32s3")
    a.add_argument("--module", default="")
    a.add_argument("--goal", default="检查这块板能不能打样")
    a.add_argument("--rules", default=None)
    a.add_argument("--efuse", default=None, help="eFuse 来源：COM 口或 json 文件")
    a.add_argument("--port", default="", help="串口号（如 COM3）；给了才允许 Agent 自己读板子")
    a.add_argument("--no-ai", action="store_true", help="强制确定性流程（不使用模型）")
    a.add_argument("--apply", action="store_true", help="允许真的改文件（默认只读，只出计划）")
    a.set_defaults(func=cmd_agent)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except NotImplementedError as e:
        print(f"\n[未实现] {e}", file=sys.stderr)
        return 2
    except (FileNotFoundError, ValueError) as e:
        print(f"\n[输入有误] {e}", file=sys.stderr)
        return 2
