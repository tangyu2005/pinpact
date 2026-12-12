/*
 * Lora 板 · 整板自检固件（boardtest）
 *
 * 为什么不是普通 blink：
 *   ESP32 有 brownout（欠压）检测器。如果 3V3 不稳，芯片会**自己复位**，
 *   并在复位原因里留下 BROWNOUT。这比万用表更能说明"电源在带载时崩了"。
 *
 * 开机先报三件事：复位原因 / 累计欠压次数 / 芯片信息
 * 然后进入交互：b 闪灯  l 读LoRa  s 压力测试  i 再打印信息
 *
 * 引脚全部来自 pins.h（网表生成）。
 */
#include <Arduino.h>
#include <SPI.h>
#include "esp_system.h"
#include "pins.h"

#ifdef ESP32
#include <WiFi.h>
#endif

// RTC 内存：普通复位不会清，只有断电才清 —— 用来数"复位了几次"
RTC_NOINIT_ATTR uint32_t bootMagic;
RTC_NOINIT_ATTR uint32_t bootCount;
RTC_NOINIT_ATTR uint32_t brownoutCount;

static const uint32_t BOOT_MAGIC = 0xB0A7D3E1;

static const char* resetReasonName(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON:   return "POWERON（正常上电）";
    case ESP_RST_EXT:       return "EXT（外部复位脚）";
    case ESP_RST_SW:        return "SW（软件复位）";
    case ESP_RST_PANIC:     return "PANIC（程序崩溃）";
    case ESP_RST_INT_WDT:   return "INT_WDT（中断看门狗）";
    case ESP_RST_TASK_WDT:  return "TASK_WDT（任务看门狗）";
    case ESP_RST_WDT:       return "WDT（看门狗）";
    case ESP_RST_BROWNOUT:  return "BROWNOUT（欠压复位！电源有问题）";
    case ESP_RST_DEEPSLEEP: return "DEEPSLEEP（深睡唤醒）";
    default:                return "UNKNOWN";
  }
}

static void printInfo() {
  Serial.println("---------- 板卡信息 ----------");
  Serial.printf("复位原因 : %s\n", resetReasonName(esp_reset_reason()));
  Serial.printf("启动次数 : %lu（RTC 内存计数）\n", (unsigned long)bootCount);
  Serial.printf("欠压次数 : %lu\n", (unsigned long)brownoutCount);
  Serial.printf("芯片型号 : %s  rev %d  核心 %d\n",
                ESP.getChipModel(), ESP.getChipRevision(), ESP.getChipCores());
  Serial.printf("主频     : %u MHz\n", getCpuFrequencyMhz());
  Serial.printf("Flash    : %u KB\n", ESP.getFlashChipSize() / 1024);
  Serial.printf("空闲堆   : %u KB\n", ESP.getFreeHeap() / 1024);
  Serial.println("------------------------------");
  if (brownoutCount > 0) {
    Serial.println("!! 检测到欠压复位：3V3 在带载时被拉低了，先查电源再谈功能");
  }
}

static uint8_t loraVersion() {
  pinMode(PIN_NSS, OUTPUT);
  digitalWrite(PIN_NSS, HIGH);
  pinMode(PIN_RESET, OUTPUT);
  digitalWrite(PIN_RESET, LOW);
  delay(10);
  digitalWrite(PIN_RESET, HIGH);
  delay(50);

  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_NSS);
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_NSS, LOW);
  SPI.transfer(0x42 | 0x80);           // RegVersion，读操作置最高位
  uint8_t v = SPI.transfer(0x00);
  digitalWrite(PIN_NSS, HIGH);
  SPI.endTransaction();
  return v;
}

static void blink(int times) {
  for (int i = 0; i < times; i++) {
    digitalWrite(PIN_LED3_2, HIGH);
    delay(120);
    digitalWrite(PIN_LED3_2, LOW);
    delay(120);
  }
}

// 压力测试：WiFi 扫描是这块板上最强的电流脉冲源（几十到几百 mA）
static void stressTest() {
  Serial.println("[压力测试] 开始 10 秒：WiFi 扫描 + LED + LoRa 复位循环");
  Serial.println("           如果电源不稳，这里会复位；复位后看'欠压次数'是否 +1");
#ifdef ESP32
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
#endif
  int rounds = 0;
  uint32_t t0 = millis();
  while (millis() - t0 < 10000) {
    rounds++;
#ifdef ESP32
    WiFi.scanNetworks(true, true);   // 异步扫描，持续拉电流
#endif
    digitalWrite(PIN_LED3_2, rounds & 1);
    (void)loraVersion();
    delay(300);
  }
#ifdef ESP32
  WiFi.scanDelete();
#endif
  Serial.printf("[压力测试] 完成 %d 轮，未复位 —— 这一档负载撑住了\n", rounds);
}

void setup() {
  Serial.begin(115200);
  delay(500);

  // RTC 内存首次上电是随机值，用魔数判断
  if (bootMagic != BOOT_MAGIC) {
    bootMagic = BOOT_MAGIC;
    bootCount = 0;
    brownoutCount = 0;
  }
  bootCount++;
  if (esp_reset_reason() == ESP_RST_BROWNOUT) brownoutCount++;

  pinMode(PIN_LED3_2, OUTPUT);
  pinMode(PIN_BOOT, INPUT_PULLUP);

  Serial.println("\n\n[boardtest] 启动");
  printInfo();

  uint8_t ver = loraVersion();
  if (ver == 0x12) {
    Serial.println("[OK]   LoRa RegVersion = 0x12（SPI 通了）");
  } else {
    Serial.printf("[FAIL] LoRa RegVersion = 0x%02X（期望 0x12）—— 查 SPI 接线/供电\n", ver);
  }

  Serial.println("\n命令：b=闪灯  l=重读LoRa  s=压力测试10秒  i=重新打印信息");
}

void loop() {
  if (Serial.available()) {
    char c = Serial.read();
    switch (c) {
      case 'b': blink(3); break;
      case 'l': {
        uint8_t v = loraVersion();
        Serial.printf("LoRa RegVersion = 0x%02X\n", v);
        break;
      }
      case 's': stressTest(); break;
      case 'i': printInfo(); break;
      default: break;
    }
  }
  // 心跳：慢闪，证明主循环还活着
  static uint32_t last = 0;
  if (millis() - last > 1000) {
    last = millis();
    digitalWrite(PIN_LED3_2, !digitalRead(PIN_LED3_2));
  }
}
