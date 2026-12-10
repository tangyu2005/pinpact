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
import urllib.error
import urllib.request


def config() -> dict | None:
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
    return {"key": key, "base": base.rstrip("/"), "model": model}


def chat(cfg: dict, messages: list[dict], tools: list[dict], timeout: int = 60) -> dict:
    """一次对话。返回 message（可能带 tool_calls）。"""
    body = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": 0,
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
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"LLM 返回 {e.code}：{detail}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"连不上 LLM：{e.reason}") from e
    return (data.get("choices") or [{}])[0].get("message") or {}
