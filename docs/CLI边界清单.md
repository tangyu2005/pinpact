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

> 详细现象与原因见 [探针日志](探针日志.md)。

1. **3.2.149 没有 CLI。** 旧版 `resources\app\cli.js` 只有 46 字节（`"use strict";` 加一行 sourcemap），`lceda-pro doctor` 不会报错，而是**直接把 GUI 启动起来**。CLI 需要 **≥4.1.70**。
2. **`ok:true` 只代表代码跑了，不代表业务成功。** `invoke` 的返回值原样上报，必须在 JS 源码里自己校验结果并 `throw`。
3. **`--code` 受 Windows 命令行长度限制（约 32 KB）**，超了报 `ENAMETOOLONG` 且无 JSON 返回；大段代码用 `--code-file`。
4. **PowerShell 会吞掉 `--code` 里的双引号。** `return "hello"` 会变成 `return hello`，报 `hello is not defined`。**一律用 `--code-file`。**
5. **PowerShell 写 UTF-8 文件会带 BOM**（`-Encoding utf8`），BOM 混进 JS 开头可能直接语法错误。用 `[IO.File]::WriteAllText($p, $s, [Text.UTF8Encoding]::new($false))`。
6. **PowerShell 不捕获本程序的 stdout**（官方明示），`$x = & lceda-pro --help` 得到空。必须 `| Out-String` 或 `Start-Process -RedirectStandardOutput`。
7. **`open --path` 对 `.eprj`（V2 单文件）永远失败**：`BRIDGE_NOT_READY`，20 秒硬超时，`--timeout` 无效。只有 `.eprj3`（V3 文件夹工程）能暴露 CLI 命令空间。
8. **`getNetlist()` 返回空字符串不是接口坏**，而是当前 session 没有工程（`path: null` 的裸编辑器）。
9. **`session list` 返回 `[]`** 说明没有编辑器窗口注册，不是 server 挂了。
10. **WMIC 缺失**（Win11 24H2 起移除）导致 CLI 无法自己拉起 server（`SPAWN_OWNER_FAILED`）→ **必须先手动打开客户端**。

## 结论（给 B2 探针周用）

- **能不能拿到网表（网络 / 位号 / 引脚）**：✅ **机制已确认**。`SCH_Netlist.getNetlist()` 默认 `JLCEDA` 格式返回 **JSON，连接关系在 `components[].pins`**；传 `Protel2` 得按网络分组的文本网表。待一个真 V3 工程实测。
- **能不能拿到器件封装与型号**：待验证（大概率在 `components[]` 里一并返回）
- **能不能拿到芯片 / 模组型号**：待验证
- **主路径判断**：**CLI 为主**（`open` + `invoke`），`.eprj3` 直解保留为离线兜底
- **额外收益**：`--mcp stdio|http` 原生支持 MCP，Agent Skill 层可直接挂 Claude Code / Cursor，无需自研
- **额外约束**：必须先手动开客户端（WMIC 缺失，CLI 无法自启 server）
