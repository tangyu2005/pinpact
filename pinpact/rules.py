"""规则层：芯片约束库 + 一致性检查 + 电源网络检查。

规则数据放在 rules/*.yaml，本文件只做加载与判定。
判定结果一律是 Diagnostic，且必须能指到"位号 / 引脚 / 文件:行号"。
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path

import yaml

from .model import (
    Diagnostic,
    McuProfile,
    Netlist,
    PinFact,
    RuleGroup,
)

# ---------- 名字相似度：用 token 重叠粗匹配，宁少报不乱猜 ----------

_STOP = {"pin", "p", "io", "gpio", "num", "port", "n"}


def tokenize(name: str) -> set[str]:
    raw = re.split(r"[^A-Za-z0-9]+", (name or "").lower())
    tokens: set[str] = set()
    for t in raw:
        if not t or t in _STOP:
            continue
        # LED_STATUS -> 不拆；但 SDA1 -> sda
        m = re.fullmatch(r"([a-z]+)(\d+)", t)
        tokens.add(m.group(1) if m else t)
    return tokens


def similarity(a: str, b: str) -> float:
    ta, tb = tokenize(a), tokenize(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


# ---------- 规则加载 ----------


def load_profile(rules_dir: Path, mcu: str) -> McuProfile:
    path = rules_dir / f"{mcu}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"没有 {mcu} 的约束表：{path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    groups = [
        RuleGroup(
            id=g["id"],
            severity=g.get("severity", "warn"),
            pins=[int(x) for x in g.get("pins", [])],
            title=g.get("title", g["id"]),
            message=g.get("message", ""),
            hint=g.get("hint", ""),
            precondition=g.get("precondition", ""),
            source=g.get("source", ""),
            applies_to=g.get("applies_to"),
            enabled=bool(g.get("enabled", True)),
        )
        for g in data.get("groups", [])
    ]
    return McuProfile(
        mcu=data.get("mcu", mcu),
        status=data.get("status", "draft"),
        source=data.get("source", ""),
        groups=groups,
        input_only=[int(x) for x in data.get("input_only", [])],
        uart0=[int(x) for x in data.get("uart0", [])],
        pin_aliases={
            str(k).strip().upper(): int(v)
            for k, v in (data.get("pin_aliases") or {}).items()
        },
        vdd_pin=(int(data["vdd_pin"]) if data.get("vdd_pin") is not None else None),
        strapping_pull={
            int(k): str(v).lower() for k, v in (data.get("strapping_pull") or {}).items()
        },
    )


# ---------- 检查一：图纸与代码的引脚契约 ----------


def check_consistency(
    netlist: Netlist,
    facts: list[PinFact],
    threshold: float = 0.30,
    aliases: dict[str, int] | None = None,
) -> list[Diagnostic]:
    out: list[Diagnostic] = []
    if not facts:
        # 无固件模式：没有代码侧可比，逐条报"未定义"只会淹没真正的芯片约束问题
        return out
    gpio_map = netlist.gpio_map(aliases)
    mcu = netlist.find_mcu()
    nets = netlist.nets()

    def net_ref(name: str) -> str:
        for p in nets.get(name, []):
            if p.ref != mcu.ref:
                return p.ref
        return ""

    define_facts = [f for f in facts if f.kind in ("define", "const")]
    matched_nets: set[str] = set()

    for fact in define_facts:
        best_net, best_gpio, best_score = "", -1, 0.0
        for gpio, net in gpio_map.items():
            score = similarity(fact.name, net)
            if score > best_score:
                best_net, best_gpio, best_score = net, gpio, score

        if best_score >= threshold and best_gpio >= 0:
            matched_nets.add(best_net)
            expect = best_gpio
            if fact.value != expect:
                out.append(
                    Diagnostic(
                        id="PIN_MISMATCH",
                        severity="fatal",
                        title="引脚脱钩",
                        message=(
                            f"图纸把 {best_net} 放在 GPIO{expect}，"
                            f"代码写的是 GPIO{fact.value}（{fact.name}）。"
                        ),
                        ref=net_ref(best_net),
                        pin=f"GPIO{expect}",
                        gpio=expect,
                        code=fact.where,
                        hint=f"改代码为 {expect}，或把该器件改接 GPIO{fact.value}。",
                    )
                )
            continue

        # 名字对不上但 GPIO 已被占用：可能是同一总线的别名（如 OLED 与传感器共用 I2C），不报
        if fact.value in gpio_map:
            matched_nets.add(gpio_map[fact.value])
            continue

        out.append(
            Diagnostic(
                id="FACT_NO_NET",
                severity="info",
                title="固件引脚在网表中无连接",
                message=f"{fact.name} = GPIO{fact.value}，但工程里没有网络连到这个脚。",
                code=fact.where,
                hint="确认该外设是否漏画，或该引脚是否仅为软件占位。",
            )
        )

    # 反向：网表里有信号，但固件里找不到对应定义
    for gpio, net in gpio_map.items():
        if net in matched_nets:
            continue
        if any(f.value == gpio for f in define_facts):
            continue
        out.append(
            Diagnostic(
                id="NET_NO_FACT",
                severity="info",
                title="网表信号在固件中未定义",
                message=f"{net}（GPIO{gpio}）在工程里有连接，固件里找不到对应引脚定义。",
                ref=net_ref(net),
                pin=f"GPIO{gpio}",
                gpio=gpio,
                hint="确认是否需要为该信号补一个引脚宏；若由库自行管理可忽略。",
            )
        )
    return out


# ---------- 检查二：芯片级 / 模组级约束 ----------


def check_chip(
    netlist: Netlist,
    profile: McuProfile,
    module: str,
    facts: list[PinFact],
    efuse=None,
) -> list[Diagnostic]:
    out: list[Diagnostic] = []
    gpio_map = netlist.gpio_map(profile.pin_aliases)
    mcu = netlist.find_mcu()

    # eFuse 说电压已固定 3.3V 时，那颗"电压选择脚"不再构成风险
    # （经典 ESP32 = GPIO12/MTDI，S3 = GPIO45；由各芯片 yaml 的 vdd_pin 指定）
    vdd_fixed_33 = bool(efuse and getattr(efuse, "forced", False)
                        and str(getattr(efuse, "flash_voltage", "")) == "3.3V")
    suppressed_pins = {profile.vdd_pin} if (vdd_fixed_33 and profile.vdd_pin is not None) else set()

    for g in profile.groups:
        if not g.enabled:
            continue
        if g.applies_to and not fnmatch.fnmatch(module.lower(), g.applies_to.lower()):
            continue
        pins = [p for p in g.pins if p not in suppressed_pins]
        used = [p for p in pins if p in gpio_map]
        if not used:
            continue
        detail = "，".join(f"GPIO{p}（{gpio_map[p]}）" for p in used)
        note = g.precondition
        if vdd_fixed_33 and len(pins) != len(g.pins):
            note = (note + "；" if note else "") + "本板 eFuse 已把 VDD_SPI 固定为 3.3V，GPIO45 不再构成该风险"
        out.append(
            Diagnostic(
                id=g.id,
                severity=g.severity,
                title=g.title,
                message=f"{detail}：{g.message}",
                ref=mcu.ref,
                pin=", ".join(f"GPIO{p}" for p in used),
                gpio=used[0],
                hint=g.hint,
                precondition=note,
                rule_source=g.source,
            )
        )

    # 只输入引脚被当输出用（经典 ESP32 的 34–39）
    for f in facts:
        if f.kind == "pinmode" and f.direction.startswith("OUTPUT") and f.value in profile.input_only:
            out.append(
                Diagnostic(
                    id="INPUT_ONLY_AS_OUTPUT",
                    severity="fatal",
                    title="只输入引脚被当输出用",
                    message=f"GPIO{f.value} 只能输入，pinMode 里却设成 {f.direction}，不会有任何输出。",
                    pin=f"GPIO{f.value}",
                    gpio=f.value,
                    code=f.where,
                    hint="换一个可输出引脚，或改成 INPUT 后只读。",
                )
            )
    return out


# ---------- 检查三：电源网络的契约 ----------

_POWER_RE = re.compile(r"(?:^|_)(3V3|3\.3V|5V|VCC|VDD|VBUS|VIN|VBAT|\+3V3|\+5V)(?:_|$)", re.I)


def _is_power(name: str) -> bool:
    if not name or "GND" in name.upper():
        return False
    return bool(_POWER_RE.search(name))


def _voltage_of(name: str) -> str:
    u = name.upper()
    if "3V3" in u or "3.3" in u:
        return "3V3"
    if "5V" in u:
        return "5V"
    if "VBAT" in u or u.endswith("BAT"):
        return "VBAT"
    if "VBUS" in u:
        return "VBUS"
    return "OTHER"


def check_power(netlist: Netlist, min_connections: int = 2) -> list[Diagnostic]:
    out: list[Diagnostic] = []
    nets = netlist.nets()
    power = {n: pins for n, pins in nets.items() if _is_power(n)}

    for name, pins in power.items():
        if len(pins) < min_connections:
            out.append(
                Diagnostic(
                    id="PWR_ORPHAN",
                    severity="fatal",
                    title="电源网络孤立",
                    message=f"{name} 只连了 {len(pins)} 个点，等于画了没用。",
                    ref=pins[0].ref if pins else "",
                    pin=pins[0].name if pins else "",
                    hint="确认是否漏连，或把该网络与同名电源合并。",
                )
            )

    # 同一电压两种写法：疑似改名漏连
    by_voltage: dict[str, set[str]] = {}
    for name in power:
        by_voltage.setdefault(_voltage_of(name), set()).add(name)
    for volt, names in by_voltage.items():
        if volt != "OTHER" and len(names) > 1:
            out.append(
                Diagnostic(
                    id="PWR_NAME_SPLIT",
                    severity="warn",
                    title="电源网络命名分裂",
                    message=f"同一电压出现多种写法：{' / '.join(sorted(names))}，它们之间不连通。",
                    pin="",
                    hint="统一成一个网络名；若确实需要隔离，请在两段之间放磁珠或 0Ω 并注明。",
                )
            )
    return out


# ---------- 检查四：5V 器件被 3.3V IO 直驱 ----------

_FIVE_V = re.compile(r"(?:^|[^A-Z0-9])(?:\+?5V|VBUS)(?:[^A-Z0-9]|$)", re.I)


def check_level_mismatch(netlist: Netlist, profile: McuProfile) -> list[Diagnostic]:
    """5V 供电的有源器件，信号脚直接接 3.3V MCU → 高电平可能够不到 VIH。

    只对引脚数 ≥3 的器件判定（LED/电阻/电容这类两端器件排除），
    避免把「MCU 灌电流点灯」这种正常设计误报成电平问题。
    """
    out: list[Diagnostic] = []
    try:
        mcu = netlist.find_mcu()
    except ValueError:
        return out
    gpio_map = netlist.gpio_map(profile.pin_aliases)
    mcu_nets = {net: gpio for gpio, net in gpio_map.items()}

    for c in netlist.components:
        if c.ref == mcu.ref or len(c.pins) < 3:
            continue
        # 连接器不是"5V 器件"：USB-C 有 VBUS 5V，但 D+/D- 属于 3.3V 信号域（C3 的原生 USB 就是接它）
        if _CONNECTOR_REF.match(c.ref):
            continue
        nets = {p.net for p in c.pins if p.net}
        if not any(_FIVE_V.search(n) for n in nets):
            continue
        hits = [p for p in c.pins if p.net in mcu_nets]
        if not hits:
            continue
        detail = "，".join(
            f"{p.name or p.pin}(GPIO{mcu_nets[p.net]})" for p in hits
        )
        out.append(
            Diagnostic(
                id="LEVEL_5V_INPUT",
                severity="warn",
                title="5V 器件由 3.3V IO 直驱",
                message=(
                    f"{c.ref}（{c.value}）由 5V 供电，但 {detail} 直接接 MCU；"
                    f"3.3V 高电平可能低于它的 VIH（典型 0.7×VDD≈3.5V）。"
                ),
                ref=c.ref,
                pin=", ".join(f"GPIO{mcu_nets[p.net]}" for p in hits),
                hint="信号线串 330Ω 并确认门限；要求稳就加 3.3V→5V 电平转换（如 74HCT245）。",
                precondition="部分 5V 器件输入兼容 3.3V（施密特/低 VIH），需查该器件 datasheet 的 VIH",
                rule_source="通用电平匹配常识",
            )
        )
    return out


# 从工程的器件属性里判断它到底是哪一颗芯片（顺序敏感：S3/C3 要排在 ESP32 前面）
_MCU_FAMILIES: list[tuple[tuple[str, ...], str]] = [
    (("ESP32-S3", "ESP32S3"), "esp32s3"),
    (("ESP32-C3", "ESP32C3"), "esp32c3"),
    (("ESP32-S2", "ESP32S2"), "esp32s2"),
    (("ESP32-C6", "ESP32C6"), "esp32c6"),
    (("ESP32-P4", "ESP32P4"), "esp32p4"),
    (("ESP32",), "esp32"),
]


def detect_mcu_family(netlist: Netlist) -> str | None:
    """从网表判断主控属于哪个系列；判断不出来返回 None。"""
    try:
        c = netlist.find_mcu()
    except ValueError:
        return None
    hay = " ".join([c.value, c.footprint, *c.props.values()]).upper()
    for keys, fam in _MCU_FAMILIES:
        if any(k in hay for k in keys):
            return fam
    return None


def check_mcu_match(netlist: Netlist, profile: McuProfile) -> Diagnostic | None:
    """工程主控与 --mcu 不一致时报警：宁可停下，也不要用错规则表得出结论。"""
    fam = detect_mcu_family(netlist)
    if fam is None or not profile.mcu or fam == profile.mcu:
        return None
    return Diagnostic(
        id="MCU_MISMATCH",
        severity="fatal",
        title="芯片型号与规则表不一致",
        message=(
            f"这个工程的主控是 {fam}，但本次按 {profile.mcu} 的规则检查——"
            f"两条约束表完全不同（例如 GPIO6–11 在经典 ESP32 上是 Flash 总线，在 S3 上是普通 IO）。"
        ),
        hint=f"改用 --mcu {fam} 重跑；在此之前，芯片级结论一律不可信。",
        rule_source="工程型号探测",
    )


_CONNECTOR_REF = re.compile(r"^(?:CN|H|J|P|X|CON|HEADER|USB)\d+$", re.I)


def check_strapping_pull(netlist: Netlist, profile: McuProfile) -> list[Diagnostic]:
    """strapping 脚只连到连接器、没有任何外部上下拉 → 上电电平全靠芯片内部弱上下拉。

    为什么要单列一条：芯片内部只有 ~45kΩ，一个带上拉的模块（10k）就能把电平顶到
    2.5V 以上，于是 MTDI 被采成 1 → Flash 供电切 1.8V → 板子起不来。
    **判据只看"有没有电阻"**：连了电阻就不报，避免和"脚被占用"那条重复刷屏。
    """
    out: list[Diagnostic] = []
    try:
        mcu = netlist.find_mcu()
    except ValueError:
        return out
    gpio_map = netlist.gpio_map(profile.pin_aliases)
    nets = netlist.nets()

    strapping: set[int] = set()
    for g in profile.groups:
        if "STRAPPING" in g.id.upper():
            strapping |= set(g.pins)

    for gpio in sorted(strapping & set(gpio_map)):
        net = gpio_map[gpio]
        peers = [p for p in nets.get(net, []) if p.ref != mcu.ref]
        if not peers:
            continue
        has_resistor = any(p.ref.upper().startswith("R") for p in peers)
        only_connectors = all(_CONNECTOR_REF.match(p.ref) for p in peers)
        if has_resistor or not only_connectors:
            continue

        want = profile.strapping_pull.get(gpio, "")
        how = {"down": "10k 下拉到 GND", "up": "10k 上拉到 3V3"}.get(want, "10k 上下拉到确定电平")
        out.append(
            Diagnostic(
                id="STRAPPING_NO_PULL",
                severity="warn",
                title="strapping 脚只引到连接器，无外部上下拉",
                message=(
                    f"GPIO{gpio}（{net}）只连到 {', '.join(p.ref for p in peers)}，"
                    f"网络上没有任何电阻——上电电平全靠芯片内部约 45kΩ 的弱上下拉。"
                ),
                ref=mcu.ref,
                pin=f"GPIO{gpio}",
                gpio=gpio,
                hint=f"建议加 {how}；或干脆不把这颗脚引到排针。",
                precondition="芯片内部弱上下拉不足以对抗外部 10k 级上拉；模块插上后上电电平可能被判错",
                rule_source="ESP32 datasheet · Strapping Pins 默认上下拉",
                )
        )
    return out


# ---------- 汇总 ----------


def run_all(
    netlist: Netlist,
    facts: list[PinFact],
    profile: McuProfile,
    module: str,
    efuse=None,
) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    try:
        netlist.find_mcu()
        has_mcu = True
    except ValueError:
        has_mcu = False

    if has_mcu:
        mismatch = check_mcu_match(netlist, profile)
        if mismatch is not None:
            # 用错规则表时，芯片级结论一律不可信 → 只报这一条，不跑芯片规则
            diags.append(mismatch)
        else:
            if facts:
                diags += check_consistency(netlist, facts, aliases=profile.pin_aliases)
            else:
                diags.append(
                    Diagnostic(
                        id="NO_FIRMWARE",
                        severity="info",
                        title="未提供固件",
                        message="跳过引脚契约对比，本次只做芯片/模组约束与电源连通性检查（无固件模式）。",
                        hint="补上 --firmware 目录即可启用「图纸 ↔ 代码」对比。",
                    )
                )
            diags += check_chip(netlist, profile, module, facts, efuse)
            diags += check_strapping_pull(netlist, profile)
            diags += check_level_mismatch(netlist, profile)
    else:
        diags.append(
            Diagnostic(
                id="NO_MCU",
                severity="info",
                title="工程里没有 MCU",
                message="找不到 value 含 ESP32 的器件，跳过引脚契约与芯片约束检查，只做网表连通性检查。",
                hint="若这块板确实不含 MCU（如电源模块），可忽略；否则检查器件的型号字段是否为空。",
            )
        )
    diags += check_power(netlist)
    diags.sort(key=lambda d: d.sort_key())
    return diags
