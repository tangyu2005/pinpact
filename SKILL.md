---
name: pinpact
description: 检查嘉立创EDA 工程（.eprj3 / 网表 JSON）与固件源码的引脚是否一致，报出引脚脱钩、strapping 误用、模组 PSRAM/Flash 抢占、只输入脚当输出、电源网络孤立等问题。当用户问"板子和代码对不对得上""投板前帮忙看看""为什么这个脚没反应"，或提到引脚、原理图、网表、BOM、嘉立创EDA 时使用。
---

# PinPact · 引脚契约检查

## 什么时候用

- 投板前／打样前，想确认「图纸和代码说的是同一件事」
- 改版后（硬件挪了脚），怀疑固件没跟上
- 接手别人的工程，不熟悉引脚分配
- 只有原理图、还没写固件——仍可检查芯片级约束（strapping、PSRAM、UART0）

## 前置条件

1. 装了 **嘉立创EDA 专业版 ≥ 4.1.70**（CLI 内置）；网页版不行
2. 查网表时**客户端必须开着**并打开工程——CLI 无法自己启动客户端（Win11 缺 WMIC）
3. 装 Python ≥ 3.10 与 `pyyaml`

## 怎么用

**A. 已有网表文件（最简单，不需要客户端）**

```bash
python -m pinpact check --project <案例目录或 netlist.json> \
  --firmware <固件目录> --mcu esp32s3 --module wroom-1-n8r8 \
  --out report.md --expect expected.json
```

**B. 从客户端抓网表**

```bash
python tools/fetch_netlist.py --list-sessions
python tools/fetch_netlist.py --session <id> --out cases/X/jlc_netlist.json
```

**C. Agent 模式**（模型自己决定查什么、改不改、何时停）

```bash
python -m pinpact agent --project cases/D-weather-station \
  --firmware cases/D-weather-station/firmware --mcu esp32s3 \
  --goal "这块板能不能打样"
```

- 有 `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` → 模型决策（真 Agent）
- 无密钥 或 `--no-ai` → 确定性流程（同样能出结论，CI 用这条）
- 默认**只读**：只出修复计划；要真改文件加 `--apply`
- 给了 `--port COM3` 时，Agent 会**自己去读这块板子的 eFuse**（只读，会让板子复位一次）；
  读失败它会如实说“状态未知、按最坏情况评估”，而不是假装读过

## 输出

- `report.md`：中文分级报告（致命/警告/建议），每条带位号、引脚、`文件:行号`
- `pins.h`：由网表反向生成，可作为固件引脚定义的唯一来源
- 退出码：有致命项返回 1，可直接做 CI 门禁

## 坑（都踩过）

1. **`--code` 别内联**：PowerShell 会吞双引号，一律用 `--code-file`
2. **`getNetlist` 返回空串不是坏了**：说明当前 session 没有工程，或原理图没内容
3. **一个工程可能有多个 session**：只有一个能返回非空网表，空串就换下一个
4. **`.eprj`（V2 单文件）打不开**：`BRIDGE_NOT_READY`，必须是 `.eprj3` V3 工程
5. **规则表是 `draft`**：引脚编号未逐条复核，报告顶部会提示，别当最终结论
6. **别在真工程上跑 `--apply` 试手**：先看 dry-run 计划

## 判定口径

- `fatal`：会让板子不启动或功能必失效（如 Flash 引脚被占、引脚脱钩）
- `warn`：需要确认上电电平或外部电路（如 strapping 被占）
- `info`：可选优化或信息提示（如 UART0 被占用）

工具只判断**图纸/代码/约束三者的一致性**，不判断电路设计好坏，不算阻抗、不看纹波。
