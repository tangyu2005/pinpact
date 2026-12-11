"""读板子的 eFuse 状态，喂给规则层，用来抑制假阳性。

为什么需要：
    规则表里 `S3_STRAPPING` 说的是"GPIO45 上电为高 → VDD_SPI 切 1.8V → Flash 起不来"，
    但这条只在 **eFuse 未固定 VDD_SPI** 时成立。很多量产模组出厂就把 VDD_SPI 烧成 3.3V，
    这时拉高 GPIO45 没有任何后果——如果工具还报，就是假警报。

用法：
    python -m pinpact check ... --efuse COM30          # 现场读
    python -m pinpact check ... --efuse efuse.json     # 读缓存

依赖：esptool（`pip install esptool`），不需要整套 ESP-IDF。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

_VOLT = re.compile(r"Flash voltage \(VDD_(?:SPI|SDIO)\) set to ([\d.]+)\s*V", re.I)
_BY_PIN = re.compile(r"Flash voltage \(VDD_(?:SPI|SDIO)\) determined by GPIO(\d+)", re.I)


@dataclass
class EfuseFacts:
    """只放规则真正会用到的几个事实，不存全量 eFuse。

    三种状态必须分开（混在一起会误判）：
      1. applicable=False        —— 芯片没有这套机制（C3：Flash 在片内）
      2. applicable=True, forced=False —— 有机制，但电压由引脚上电电平决定（32E）
      3. applicable=True, forced=True  —— eFuse 已固定电压（S3-WROOM-1）
    """

    chip: str = ""
    flash_voltage: str = ""      # "3.3V" / "1.8V" / ""（由引脚决定或未知）
    forced: bool = False         # 电压是否已被 eFuse 固定
    applicable: bool = True      # 该芯片是否有 VDD_SPI/SDIO 这套机制
    by_pin: str = ""             # 由哪个脚决定（如 "GPIO12"）
    flash_size: str = ""
    mac: str = ""
    port: str = ""
    ok: bool = False             # 是否真的读到了东西（连接失败的兜底判断）

    @property
    def known(self) -> bool:
        return self.applicable

    def state_text(self) -> str:
        if not self.applicable:
            return "N/A（该芯片无此 eFuse）"
        if self.forced:
            return f"{self.flash_voltage or '已固定'}"
        if self.by_pin:
            return f"未固定（由 {self.by_pin} 决定）"
        return "未固定"

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)


def _run(args: list[str], timeout: int = 60) -> tuple[int, str]:
    p = subprocess.run(
        [sys.executable, "-m", *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
    )
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def read_from_port(port: str, chip: str = "esp32s3") -> EfuseFacts:
    """现场读一块板子的 eFuse。只读，不改任何东西，但会让板子复位一次。"""
    facts = EfuseFacts(chip=chip, port=port)

    rc, out = _run(["espefuse", "--port", port, "--chip", chip, "summary"])
    if rc != 0 and "Traceback" in out:
        raise RuntimeError(f"espefuse 调用失败：\n{out[-600:]}")

    m = _VOLT.search(out)
    if m:
        facts.flash_voltage = m.group(1) + "V"
        facts.forced = True
        facts.applicable = True
    else:
        m2 = _BY_PIN.search(out)
        if m2:
            facts.applicable = True
            facts.forced = False
            facts.by_pin = "GPIO" + m2.group(1)
        else:
            # 既没有 "set to" 也没有 "determined by"，看是否存在相关位
            facts.applicable = bool(re.search(r"XPD_SDIO_(?:FORCE|TIEH|REG)|VDD_SPI_(?:FORCE|TIEH)", out))
            if facts.applicable:
                facts.forced = bool(
                    re.search(r"VDD_SPI_FORCE[^\n]*=\s*True|XPD_SDIO_FORCE[^\n]*=\s*True", out)
                )
                if facts.forced and "1.8V" in out:
                    facts.flash_voltage = "1.8V"

    rc2, out2 = _run(["esptool", "--port", port, "--chip", chip, "flash_id"])
    m2 = re.search(r"Detected flash size:\s*(\S+)", out2)
    if m2:
        facts.flash_size = m2.group(1)
    m3 = re.search(r"MAC:\s*([0-9a-f:]{17})", out2, re.I)
    if m3:
        facts.mac = m3.group(1)
    m4 = re.search(r"Chip is (\S+[^\n(]*)", out2)
    if m4:
        facts.chip = m4.group(1).strip()
    facts.ok = bool(facts.flash_size or facts.mac or facts.by_pin or facts.forced)
    return facts


def load(path: Path) -> EfuseFacts:
    data = json.loads(path.read_text(encoding="utf-8"))
    return EfuseFacts(**{k: v for k, v in data.items() if k in EfuseFacts.__annotations__})


def resolve(value: str | None) -> EfuseFacts | None:
    """--efuse 的值可以是 COM 口，也可以是 json 文件路径。"""
    if not value:
        return None
    p = Path(value)
    if p.is_file():
        return load(p)
    if re.fullmatch(r"COM\d+", value, re.I) or value.startswith("/dev/"):
        return read_from_port(value)
    raise ValueError(f"--efuse 不认识的值：{value}（给 COM 口或 json 文件）")
