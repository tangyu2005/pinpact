"""冒烟测试：不依赖 pytest，直接 python tests/run_smoke.py。

覆盖三条断言：
1. 案例 D 的诊断计数与 ID 集合符合 expected.json；
2. 有致命项时退出码为 1；
3. --fix 能改对那行，且复检后脱钩消失。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pinpact import cli, fix, report  # noqa: E402
from pinpact.netlist import load_netlist  # noqa: E402
from pinpact.rules import load_profile, run_all  # noqa: E402
from pinpact.scan import scan_dir  # noqa: E402

CASE = ROOT / "cases" / "D-weather-station"
FW = CASE / "firmware"
RULES = ROOT / "rules"
MCU, MODULE = "esp32s3", "wroom-1-n8r8"


def _diags(fw: Path):
    netlist = load_netlist(CASE)
    facts = scan_dir(fw)
    profile = load_profile(RULES, MCU)
    return run_all(netlist, facts, profile, MODULE), netlist


def main() -> int:
    diags, netlist = _diags(FW)
    c = report.counts(diags)
    ids = {d.id for d in diags}

    assert c == {"fatal": 2, "warn": 2, "info": 2}, f"计数不对：{c}"
    for want in ("PIN_MISMATCH", "S3_PSRAM_OCTAL", "S3_STRAPPING", "PWR_NAME_SPLIT",
                 "FACT_NO_NET", "S3_UART0"):
        assert want in ids, f"缺少 {want}"
    for bad in ("PWR_ORPHAN", "S3_FLASH", "NET_NO_FACT", "INPUT_ONLY_AS_OUTPUT"):
        assert bad not in ids, f"不该出现 {bad}"

    mismatch = next(d for d in diags if d.id == "PIN_MISMATCH")
    assert mismatch.code.endswith("sensors.h:5"), f"定位不对：{mismatch.code}"
    assert "GPIO5" in mismatch.message and "GPIO4" in mismatch.message

    pins_h = report.render_pins_h(netlist)
    assert "PIN_RAIN_PULSE" in pins_h and " 5 " in pins_h, pins_h

    rc = cli.main([
        "check", "--project", str(CASE), "--firmware", str(FW),
        "--mcu", MCU, "--module", MODULE,
        "--expect", str(CASE / "expected.json"),
    ])
    assert rc == 1, f"退出码应为 1，实际 {rc}"

    tmp_root = ROOT / ".tmp_smoke"
    if tmp_root.exists():
        shutil.rmtree(tmp_root, ignore_errors=True)
    tmp_root.mkdir(parents=True)
    try:
        tmp_fw = tmp_root / "firmware"
        shutil.copytree(FW, tmp_fw)
        patches = fix.plan(diags)
        applied = fix.apply(patches, tmp_fw)
        assert applied and applied[0].ok, f"修复失败：{applied}"
        text = (tmp_fw / "sensors.h").read_text(encoding="utf-8")
        assert "#define RAIN_PIN     5" in text, text
        assert (tmp_fw / "sensors.h.bak").is_file(), "没留备份"
        # 回归：写回不得把 CRLF 变成 \r\r\n
        assert b"\r\r\n" not in (tmp_fw / "sensors.h").read_bytes(), "修复把换行写坏了"
        after, _ = _diags(tmp_fw)
        assert "PIN_MISMATCH" not in {d.id for d in after}, "修复后仍有脱钩"
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)

    # Agent 只读模式不得改动仓库里的任何文件
    before = {p: p.stat().st_mtime for p in FW.rglob("*") if p.is_file()}
    rc_agent = cli.main([
        "agent", "--project", str(CASE), "--firmware", str(FW),
        "--mcu", MCU, "--module", MODULE, "--no-ai",
    ])
    after = {p: p.stat().st_mtime for p in FW.rglob("*") if p.is_file()}
    assert before == after, "Agent 只读模式改动了固件文件！"
    assert rc_agent == 1, f"案例 D 有致命项，agent 应返回 1，实际 {rc_agent}"

    # LLM 决策路径：用 mock 把多轮循环、工具回填、终止判断跑一遍（不联网）
    os.environ["PINPACT_LLM_MOCK"] = "script"
    try:
        from pinpact.agent import AgentState, run as run_agent
        from pinpact.agent import llm

        state = AgentState(
            project=CASE, firmware=FW, mcu=MCU, module=MODULE,
            rules_dir=RULES, allow_write=False,
        )
        res = run_agent(state, "检查这块板", use_ai=True)
        assert res.mode == "llm", f"应走 LLM 路径，实际 {res.mode}"
        names = [s.tool for s in res.steps]
        assert names[0] == "read_netlist", f"第一步必须是 read_netlist，实际 {names}"
        assert len(names) >= 5, f"工具调用太少：{names}"
        assert res.final, "缺少最终结论"
        assert any(s.result.get("dry_run") for s in res.steps), "只读模式应返回 dry_run"
        assert llm.config()["mock"] == "script"
    finally:
        os.environ.pop("PINPACT_LLM_MOCK", None)

    # eFuse 前提抑制：VDD_SPI 已固定 3.3V 时，S3 的 GPIO45 不该再报
    from pinpact import efuse as efuse_mod

    netlist = load_netlist(CASE)
    profile = load_profile(RULES, MCU)
    facts_list = scan_dir(FW)
    no_e = {d.id for d in run_all(netlist, facts_list, profile, MODULE)}
    with_e = {
        d.id
        for d in run_all(
            netlist, facts_list, profile, MODULE,
            efuse_mod.EfuseFacts(flash_voltage="3.3V", forced=True),
        )
    }
    assert "S3_STRAPPING" in no_e, "没有 eFuse 时应该报 GPIO45"
    assert "S3_STRAPPING" not in with_e, "eFuse 固定 3.3V 后不该再报 GPIO45"

    print("SMOKE OK · 6 条诊断 / 退出码 1 / 修复后脱钩消失 / Agent 只读不改文件 / mock LLM 循环通过 / eFuse 抑制生效")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
