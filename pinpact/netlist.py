"""网表载入层。

当前主路径是规范化后的 ``netlist.json``（由 .eprj3 解析器或 EDA CLI 适配层产出）。
``load_eprj3`` 先留桩，等 W2 探针跑完再填真实解析——解析器只负责"翻译成
NetlistModel"，上层的规则与报告完全不需要改。
"""
from __future__ import annotations

import json
from pathlib import Path

from .model import Component, Netlist, PinRef


def _looks_like_jlc(data: dict) -> bool:
    """识别嘉立创 CLI 导出的网表：components 是对象，元素里有 pinInfoMap。"""
    comps = data.get("components")
    if not isinstance(comps, dict) or not comps:
        return False
    first = next(iter(comps.values()))
    return isinstance(first, dict) and "pinInfoMap" in first


def from_jlc_netlist(data: dict, source: str = "") -> Netlist:
    """把 eda.sch_Netlist.getNetlist('EasyEDA'/'JLCEDA') 的 JSON 映射成 NetlistModel。

    原始结构（实测 V4.1.126）：
        components[内部id] = {
            props: {Designator, Name, Footprint, Supplier Part, ...},
            pinInfoMap: {引脚号: {name, number, net}}
        }
    """
    comps: list[Component] = []
    for key, c in (data.get("components") or {}).items():
        props = c.get("props") or {}
        ref = props.get("Designator") or key
        value = props.get("Name") or props.get("Manufacturer Part") or ""
        footprint = props.get("Footprint") or props.get("Supplier Footprint") or ""
        pins: list[PinRef] = []
        for pkey, p in (c.get("pinInfoMap") or {}).items():
            pins.append(
                PinRef(
                    ref=ref,
                    pin=str(p.get("number") or pkey),
                    name=p.get("name") or "",
                    net=p.get("net") or "",
                )
            )
        comps.append(
            Component(
                ref=ref,
                value=value,
                footprint=footprint,
                pins=pins,
                props={k: str(v) for k, v in props.items() if isinstance(v, (str, int, float))},
            )
        )
    name = data.get("projectName") or data.get("projectId") or "jlc-netlist"
    return Netlist(name=str(name), components=comps, source=source)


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
            return _load_json_file(candidate)
        if (path / "jlc_netlist.json").is_file():
            return _load_json_file(path / "jlc_netlist.json")
        if (path / "project.eprj3").exists() or any(path.glob("*.eprj3")):
            return load_eprj3(path)
        raise FileNotFoundError(f"{path} 里既没有 netlist.json / jlc_netlist.json，也没有 .eprj3 工程")
    if path.suffix.lower() == ".json":
        return _load_json_file(path)
    if path.suffix.lower() == ".eprj3":
        return load_eprj3(path)
    raise ValueError(f"不认识的工程输入：{path}")


def _load_json_file(path: Path) -> Netlist:
    data = json.loads(path.read_text(encoding="utf-8"))
    if _looks_like_jlc(data):
        return from_jlc_netlist(data, str(path))
    return _from_json(data, str(path))


def load_eprj3(path: Path) -> Netlist:
    """W2 探针周实现。现在给出可操作的报错，而不是假数据。"""
    raise NotImplementedError(
        "还没有实现 .eprj3 解析。请先跑 `python tools/probe.py <你的工程目录>`，"
        "把字段结构贴出来，再按真实结构实现本函数；临时可用 netlist.json 联调。"
    )
