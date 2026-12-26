# PinPact（引脚契约）

[![ci](https://github.com/tangyu2005/pinpact/actions/workflows/ci.yml/badge.svg)](https://github.com/tangyu2005/pinpact/actions/workflows/ci.yml)

把**嘉立创EDA 工程的原理图网表**和**固件源码**放在一起，找出「硬件改了、代码没改」的引脚，
并在投板前拦住那些会让板子起不来的隐性错误。

> 状态：`v0.1.0` · 骨架可跑 · 规则表为 `draft`（引脚编号待逐条复核）

---

## 设计动机

引脚这件事的麻烦不在"不会"，在"忘"：改版时硬件挪了脚、固件没跟上；从旧工程 clone 带过来旧配置；交接时说"跟上次一样"；投板前那 10 分钟永远是第一个被砍的环节；三个月后记不住当时为什么这么接。

**没有一条是能力问题，全都是遗忘问题。**

所以它做三件事，力度递增：

| 动作 | 做法 | 依赖人吗 |
|---|---|---|
| **提醒** | 把冷知识摆到眼前（GPIO12=MTDI 决定 Flash 电压；3.3V 驱 5V 器件的门限是 3.5V） | 依赖 |
| **消除** | 从网表生成 `pins.h`，让固件的引脚定义只有一个来源——脱钩长不出来 | 不依赖 |
| **拦截** | 进 CI，有致命项就 fail，物理上不允许脱钩的版本被合并 | 不依赖 |

它的定位是**硬件回归测试**，不是设计评审：不判断设计好不好，只保证**已经想清楚的东西没被改坏**。对一个人是自查，对两个人是契约，对一条产线是门禁。

**边界**：只管图纸、代码、约束三者的一致性。器件批次、温漂、EMC、工艺公差不在范围内——那些靠 DVT 测试与认证。

---

## 它能回答的唯一问题

**图纸和代码，是不是在说同一件事。**

不判断电路设计好坏，不算阻抗，不看纹波，不替你选器件。

---

## 快速开始

```bash
# 1) 检查（案例 D：ESP32-S3 气象站，故意埋了四个坑）
python -m pinpact check \
  --project cases/D-weather-station \
  --firmware cases/D-weather-station/firmware \
  --mcu esp32s3 --module wroom-1-n8r8 \
  --out cases/D-weather-station/report.md \
  --expect cases/D-weather-station/expected.json
```

期望输出：`致命 2 · 警告 2 · 建议 2`，退出码 `1`。

```bash
# 2) 自动修复引脚脱钩（会写 .bak，改完自动复检）
python -m pinpact check --project cases/D-weather-station \
  --firmware cases/D-weather-station/firmware \
  --mcu esp32s3 --module wroom-1-n8r8 --fix
```

```bash
# 3) 生成 pins.h（由网表反向生成，作为唯一可信源）
python -m pinpact check ... --pins-h out/pins.h
```

## 文档索引

| 文档 | 用途 |
|---|---|
| [立项书](docs/立项书.md) | 赛道、范围、验收标准、9 周计划、闸门 |
| [任务看板](docs/任务看板.md) | 8 个板块的推进顺序与过关标准 |
| [板卡清单](docs/板卡清单.md) | 五块板的 eFuse 记录，案例 F 的前提 |
| [案例 D 构造说明](cases/D-weather-station/构造说明.md) | 四个坑怎么造、怎么用杜邦线复现 |
| [样例报告](docs/samples/report-D.md) | 一份真实输出，六条诊断长什么样 |

## 双形态：Agent 与纯规则

同一套工具层，两个决策者——**差别只在"谁决定下一步"**。

```bash
# Agent 模式：模型自己决定查什么、改不改、何时停
python -m pinpact agent --project cases/D-weather-station \
  --firmware cases/D-weather-station/firmware --mcu esp32s3 \
  --goal "这块板能不能打样"

# 确定性模式：固定流程，不需要任何密钥（CI 走这条）
python -m pinpact agent --project cases/D-weather-station \
  --firmware cases/D-weather-station/firmware --mcu esp32s3 --no-ai
```

| 模式 | 触发条件 | 决策者 |
|---|---|---|
| Agent | 设了 `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `PINPACT_LLM_KEY` | 模型（读工具返回，自己规划） |
| 确定性 | 无密钥，或加 `--no-ai` | 固定顺序写死 |

**默认只读**：只输出修复计划，不改文件。要真改加 `--apply`。

Agent 可调用的工具（`pinpact/agent/tools.py`）：`read_netlist` / `scan_firmware` / `check_rules` / `apply_fix` / `verify` / `write_report`。
可挂载形态见 [SKILL.md](SKILL.md)。

## 误报率怎么量

```bash
# 一批工程一起跑，按工程主控自动选规则表
python tools/batch_check.py --root cases
```

```
工程                    芯片        元件  网络  致命  警告  建议
A-ams1117               esp32        8     4     0     0     1
B-lora                  esp32       50    45     0     2     2
D-weather-station       esp32s3      9    15     0     2     2
```

**用错规则表会被当场拦住**：拿 S3 的工程按经典 ESP32 检查时，工具只报一条
`MCU_MISMATCH`（"这个工程是 esp32s3，不要用 esp32 的规则"），而不是给出
"GPIO8/9 是 Flash 总线、板子不启动"这种**基于错误前提的吓人结论**。

## 案例一览

| 案例 | 工程来源 | 固件 | 验收点 | CI |
|---|---|---|---|---|
| **A** AMS1117 | 真实（自绘降压模块） | 无 | 零误报基准 | ✅ |
| **B** Lora 板 | 真实（ESP32-WROOM-32E） | 无 | 无固件模式：5 个 strapping 全占、5V 器件被 3.3V 直驱 | ✅ |
| **B2** Lora + 固件 | 同 B | **网表生成的 `pins.h`** | **零脱钩**（"消除"而非"提醒"）；改错任一宏必报并定位到行 | ✅ |
| **D** 气象站 | 合成 | 手写，含 4 个坑 | 有固件模式：6 条诊断 | ✅ |
| **E** C3 传感器节点 | 合成 | 网表生成的 `pins.h` | **第三款芯片**：C3 三条规则全中 + 零脱钩 | ✅ |

B 与 B2 用同一份网表，差别只在"有没有固件"——这组对照直接回答「板子回来才写固件，这工具有什么用」。
E 让 `rules/esp32c3.yaml` 从"写了规则"变成"有工程验证"；它第一次跑时就抓出了一个误报（USB-C 的 VBUS 被当成 5V 器件），修法见 [案例 E 说明](cases/E-c3-sensor/构造说明.md)。

## 当前支持

| 项 | 状态 |
|---|---|
| 芯片 | ESP32（经典）、ESP32-S3、ESP32-C3 —— 规则表均为 `draft` |
| 输入 | 规范化 `netlist.json`；**嘉立创 CLI 导出的原始网表 JSON（`components[].pinInfoMap`）**；`.eprj3` 直接解析**待实现**（W2 探针周） |
| 检查 | 引脚脱钩、芯片/模组约束（strapping / Flash / PSRAM / UART0 / USB）、**strapping 脚无外部上下拉**、5V 电平直驱、只输入脚当输出、电源网络孤立与命名分裂 |
| **eFuse 感知** | `--efuse COM30`（现场读）或 `--efuse x.json`（缓存）：VDD_SPI 已固定 3.3V 时，自动抑制 GPIO45 的假警报 |
| 输出 | `report.md`、`pins.h`、`--json`、退出码（可做 CI 门禁） |
| 修复 | 仅引脚脱钩，只改三类位置，改前 `.bak`，改后 L1 复检 |
| 未做 | LLM 语义层（补漏与解释）、L2 编译复检、`.eprj3` 解析 |

## 规则表状态说明

`rules/*.yaml` 顶部有 `status: draft | verified`。

- `draft`：引脚编号来自 datasheet 记忆，**未逐条复核**，报告里会打提示条；
- `verified`：已按 `arduino-esp32` 的 `variants/<board>/pins_arduino.h`
  与 `esp-idf` 的 `soc/*.h` 逐条核对过。

把 `draft` 当结论用是会翻车的——这也是本项目自己的一条工程纪律：
**带前提的规则必须在 `precondition` 字段写明，报告原样展示，不许静默按最坏情况报致命。**

## 目录

```
pinpact/
├─ pinpact/           # 源码
│   ├─ model.py       # 数据结构（无判断逻辑）
│   ├─ netlist.py     # 网表载入（.eprj3 解析待实现）
│   ├─ scan.py        # 固件静态扫描
│   ├─ rules.py       # 规则加载与判定
│   ├─ report.py      # Markdown / pins.h 渲染
│   ├─ fix.py         # 最小补丁
│   └─ cli.py         # 命令行编排
├─ rules/             # 芯片约束表 + 电源规则参数
├─ cases/             # A/B/C（ESP32）· D（S3 气象站）· E（C3）
├─ docs/
│   ├─ 立项书.md       # 唯一有效的立项文档
│   ├─ 任务看板.md     # 8 个板块 + 闸门
│   ├─ 板卡清单.md     # 五块 ESP32 板的 eFuse 记录
│   └─ samples/        # 样例报告与生成的 pins.h
├─ tools/probe.py     # .eprj3 结构探针
├─ tests/run_smoke.py
└─ .github/workflows/ci.yml
```

## 测试

```bash
python tests/run_smoke.py
```

不依赖 pytest，直接跑通案例 D 的三条断言：计数、退出码、修复后脱钩消失。

## 设计边界（写死，不接受临时放宽）

1. 诊断必须带 `severity` + 位号或 `文件:行号`，缺一视为不合格输出；
2. 修复只改 `pins.h` / `#define` 引脚宏 / `pinMode` 字面量；
3. 复检最多 3 轮，超限报「需人工介入」，不许循环；
4. 无模型、无网络时全功能降级为纯规则，不崩；
5. 报告全中文，禁用「可能」「建议考虑」这类模糊措辞。
