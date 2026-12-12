"""LLM 接入层：OpenAI 兼容协议，只用标准库（不引入 requests）。

支持的模型厂商（都走 OpenAI 兼容接口，换 base 即可）：
    DeepSeek   PINPACT_LLM_BASE=https://api.deepseek.com/v1   model=deepseek-chat
    通义千问    https://dashscope.aliyuncs.com/compatible-mode/v1
    智谱 GLM   https://open.bigmodel.cn/api/paas/v4
    月之暗面    https://api.moonshot.cn/v1
    OpenAI     https://api.openai.com/v1

环境变量（任一即可）：
    PINPACT_LLM_KEY / DEEPSEEK_API_KEY / OPENAI_API_KEY
    PINPACT_LLM_BASE（可选）、PINPACT_LLM_MODEL（可选）
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request


def config() -> dict | None:
    # mock 模式：不联网、不需要密钥，用来测多轮循环与工具回填的代码路径
    mock = os.getenv("PINPACT_LLM_MOCK")
    if mock:
        return {"key": "mock", "base": "mock://local", "model": "mock", "mock": mock}
    key = (
        os.getenv("PINPACT_LLM_KEY")
        or os.getenv("DEEPSEEK_API_KEY")
        or os.getenv("OPENAI_API_KEY")
    )
    if not key:
        return None
    base = os.getenv("PINPACT_LLM_BASE")
    if not base:
        base = "https://api.deepseek.com/v1" if os.getenv("DEEPSEEK_API_KEY") else "https://api.openai.com/v1"
    model = os.getenv("PINPACT_LLM_MODEL")
    if not model:
        model = "deepseek-chat" if "deepseek" in base else "gpt-4o-mini"
    # 有的厂商对 temperature 有硬要求（如 Kimi k3 只接受 1），所以做成可配
    temp_env = os.getenv("PINPACT_LLM_TEMPERATURE")
    temperature = float(temp_env) if temp_env not in (None, "") else 0.0
    return {
        "key": key,
        "base": base.rstrip("/"),
        "model": model,
        "temperature": temperature,
    }


# mock 脚本：按顺序调完六个工具，最后给结论
_MOCK_SCRIPT = [
    "read_netlist",
    "scan_firmware",
    "check_rules",
    "apply_fix",
    "verify",
    "write_report",
]


def _mock_chat(messages: list[dict]) -> dict:
    used = sum(1 for m in messages if m.get("role") == "assistant")
    if used < len(_MOCK_SCRIPT):
        name = _MOCK_SCRIPT[used]
        return {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": f"call_{used}",
                    "type": "function",
                    "function": {"name": name, "arguments": "{}"},
                }
            ],
        }
    return {
        "role": "assistant",
        "content": "不能打样：仍有致命项未消除，需人工确认（mock 结论）。",
    }



def chat(cfg: dict, messages: list[dict], tools: list[dict], timeout: int = 60) -> dict:
    """一次对话。返回 message（可能带 tool_calls）。

    429（限流）按退避重试：不同厂商的 RPM 差别很大（Kimi k3 只有 3 次/分），
    而 Agent 一轮要 5–8 次调用，不退避就一定撞墙。
    """
    if cfg.get("mock"):
        if cfg["mock"] == "fail":
            raise RuntimeError("mock：模拟模型调用失败（用于测试错误分支）")
        return _mock_chat(messages)
    body = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": cfg.get("temperature", 0.0),
        "tools": tools,
        "tool_choice": "auto",
    }
    req = urllib.request.Request(
        cfg["base"] + "/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['key']}",
        },
        method="POST",
    )
    wait = float(os.getenv("PINPACT_LLM_RPM_WAIT") or 22)
    attempts = 4
    for i in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return (data.get("choices") or [{}])[0].get("message") or {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:300]
            if e.code == 429 and i < attempts - 1:
                time.sleep(wait)
                continue
            raise RuntimeError(f"LLM 返回 {e.code}：{detail}") from e
        except urllib.error.URLError as e:
            if i < attempts - 1:
                time.sleep(5)
                continue
            raise RuntimeError(f"连不上 LLM：{e.reason}") from e
    raise RuntimeError("LLM 调用失败：已重试多次")
