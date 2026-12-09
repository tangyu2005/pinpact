# PinPact 检查报告

- 工程：`weather-station`
- 目标：**esp32s3** / `wroom-1-n8r8`
- 置信级：规则表 draft（引脚未复核）
- 时间：2026-12-10 03:08
- 结论：**致命 2 · 警告 2 · 建议 2**，共 6 条

> 约束表状态为 `draft`，引脚编号尚未逐条复核，结论仅供参考；复核后会把状态改为 `verified`。

> **有致命项，不建议现在下单打样。**

## 致命（2）

### F1 · 引脚脱钩

- **位置**：GPIO5 · sensors.h:5
- **说明**：图纸把 RAIN_PULSE 放在 GPIO5，代码写的是 GPIO4（RAIN_PIN）。
- **处理**：改代码为 5，或把该器件改接 GPIO4。

### F2 · Octal PSRAM 占用 GPIO33–37

- **位置**：U1 · GPIO35, GPIO36, GPIO37
- **说明**：GPIO35（SD_CS），GPIO36（SD_SCK），GPIO37（SD_MISO）：该模组的 PSRAM 走 Octal 模式，固定占用这五脚，外接外设会导致不启动。
- **处理**：改到 GPIO40 / 41 / 42 或 47 / 48。
- **规则来源**：ESP32-S3-WROOM-1 datasheet · R8 变体

## 警告（2）

### W1 · 电源网络命名分裂

- **说明**：同一电压出现多种写法：3V3 / VCC_3V3，它们之间不连通。
- **处理**：统一成一个网络名；若确实需要隔离，请在两段之间放磁珠或 0Ω 并注明。

### W2 · strapping 引脚被外部电路占用

- **位置**：U1 · GPIO45
- **说明**：GPIO45（BOOT_KEY）：上电电平决定启动模式与 VDD_SPI 电压，外接上拉/下拉可能改变启动路径。
- **处理**：确认上电电平，或换到普通 IO（如 GPIO47 / 48）。
- **前提**：模组 eFuse 未固定 VDD_SPI 时，GPIO45 上电为高会切到 1.8V，3.3V Flash 起不来
- **规则来源**：ESP32-S3 datasheet · Strapping Pins

## 建议（2）

### I1 · 固件引脚在网表中无连接

- **位置**：sensors.h:6
- **说明**：WIND_PIN = GPIO6，但工程里没有网络连到这个脚。
- **处理**：确认该外设是否漏画，或该引脚是否仅为软件占位。

### I2 · 默认 UART0 引脚被占用

- **位置**：U1 · GPIO43, GPIO44
- **说明**：GPIO43（UART0_TX），GPIO44（UART0_RX）：GPIO43/44 是 ROM 启动日志的默认 UART0，接外设会干扰启动日志与下载。
- **处理**：确认下载时不会被外设拉死；否则换脚。
- **规则来源**：ESP32-S3 datasheet · UART0 默认管脚
