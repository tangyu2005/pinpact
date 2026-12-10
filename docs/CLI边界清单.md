# CLI 边界清单（B1 产出）

> 目的：在写代码前，先搞清楚嘉立创EDA CLI **到底能给什么、不给什么**。
> 过关标准：≥20 条，其中至少 3 条是"原来不能这样"。
> 状态：环境与命令面已实测（2026-12-10，v4.1.126）；网表相关待 B2 验证。

## 环境

| 项 | 值 |
|---|---|
| 客户端版本 | **4.1.126.e878aa07** |
| CLI 版本（`doctor` 输出） | `bridgeVersion: 4.1.126.e878aa07`，`versionMatch: true` |
| 可执行文件 | `D:\lceda\lceda-pro\lceda-pro.exe`（不在 PATH，需完整路径） |
| 操作系统 | Windows 11 |
| 是否 headless 可用 | **是**，`open --headless`（隐藏渲染） |
| 是否必须先开 GUI | 否，CLI 自己起 server；`doctor.connected` 反映是否有活着的编辑器端点 |

## 命令清单

| # | 命令 | 想拿什么 | 结果 | 备注 |
|---|---|---|---|---|
| 1 | `lceda-pro doctor` | 端点是否就绪 | ✅ 可用 | 返回 `{"ok":true,"value":{"endpoint":"JLCEDAProf…","connected":true,"versionMatch":true,"resultChannel":true}}` |
| 2 | `lceda-pro --help` | 命令面 | ✅ 可用 | 8 组：`activate` / `open` / `stop` / `doctor` / `session` / `mode` / `invoke` / … |
| 3 | `session list` | 当前窗口 | ✅ 可用 | 每条含 `sessionId` / `status` / `headless` / `origin(cli\|user)` / `path` / `title` |
| 4 | `open --path <x>` | 打开工程拿 session | 待测 | 支持 `.eprj` / `.eprj2` / `.eprj3` / `.elib` |
| 5 | `open`（无 `--path`） | 开裸编辑器 | 待测 | `--headless true` 可隐藏窗口 |
| 6 | `invoke --session <id> --code <js>` | 在编辑器里跑代码 | 待测 | `--code` 是 **async function body**，参数走 `__CLI__.args`；返回值原样返回 |
| 7 | | | | |
| 8 | | | | |
| 9 | | | | |
| 10 | | | | |

## 已知的坑

1. **3.2.149 没有 CLI。** 旧版 `resources\app\cli.js` 只有 46 字节（`"use strict";` 加一行 sourcemap），`lceda-pro doctor` 不会报错，而是**直接把 GUI 启动起来**。CLI 需要 **≥4.1.70**，本次升级到 4.1.126 后正常。
2. **`ok:true` 只代表代码跑了，不代表业务成功。** `invoke` 的官方说明写得很清楚：返回值原样上报，必须在 JS 源码里自己校验结果并 `throw`，否则 CLI 会认为成功。
3. **`--code` 受 Windows 命令行长度限制（约 32 KB）。** 超了会在启动阶段报 `ENAMETOOLONG`，且没有 JSON 返回；大段代码用 `--code-file`。

## 结论（给 B2 探针周用）

- **能不能拿到网表（网络 / 位号 / 引脚）**：待验证 —— 唯一通道是 `open` 拿 session 后 `invoke` 调编辑器 JS API
- **能不能拿到器件封装与型号**：待验证
- **能不能拿到芯片 / 模组型号**：待验证
- **主路径判断**：**CLI 为主**（`open` + `invoke`），`.eprj3` 直解保留为离线兜底
- **额外收益**：`--headless` 可用 → 未来可进 CI（Linux/Windows runner 无窗口跑）
