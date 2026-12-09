"""网表载入层。

当前主路径是规范化后的 ``netlist.json``（由 .eprj3 解析器或 EDA CLI 适配层产出）。
``load_eprj3`` 先留桩，等 W2 探针跑完再填真实解析——解析器只负责"翻译成
NetlistModel"，上层的规则与报告完全不需要改。
"""
from __future__ import annotations

import json
from pathlib import Path

from .model import Component, Netlist, PinRef


def _from_json(data: dict, source: str = "") -> Netlist:
    comps: list[Component] = []
    for c in data.get("components", []):
        pins = [
            PinRef(
                ref=c["ref"],
                pin=str(p.get("pin", "")),
                name=p.get("name", ""),
                net=p.get("net", "") or "",
            )
            for p in c.get("pins", [])
        ]
        comps.append(
            Component(
                ref=c["ref"],
                value=c.get("value", ""),
                footprint=c.get("footprint", ""),
                pins=pins,
            )
        )
    return Netlist(name=data.get("name", "unnamed"), components=comps, source=source)


def load_netlist(path: Path) -> Netlist:
    """接受三种输入：含 netlist.json 的案例目录、netlist.json、.eprj3 工程目录。"""
    if path.is_dir():
        candidate = path / "netlist.json"
        if candidate.is_file():
            return _from_json(json.loads(candidate.read_text(encoding="utf-8")), str(candidate))
        if (path / "project.eprj3").exists() or any(path.glob("*.eprj3")):
            return load_eprj3(path)
        raise FileNotFoundError(f"{path} 里既没有 netlist.json，也没有 .eprj3 工程")
    if path.suffix.lower() == ".json":
        return _from_json(json.loads(path.read_text(encoding="utf-8")), str(path))
    if path.suffix.lower() == ".eprj3":
        return load_eprj3(path)
    raise ValueError(f"不认识的工程输入：{path}")


def load_eprj3(path: Path) -> Netlist:
    """W2 探针周实现。现在给出可操作的报错，而不是假数据。"""
    raise NotImplementedError(
        "还没有实现 .eprj3 解析。请先跑 `python tools/probe.py <你的工程目录>`，"
        "把字段结构贴出来，再按真实结构实现本函数；临时可用 netlist.json 联调。"
    )
