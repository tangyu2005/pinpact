/*
 * Lora 开发板 · 上电自检固件（bring-up）
 *
 * 目的：一次上电确认三件事
 *   1. 电源与串口正常（能打印）
 *   2. 主控 IO 正常（LED 闪）
 *   3. LoRa（SX1278）SPI 通（读到版本号 0x12）
 *
 * 引脚全部来自 pins.h（由网表生成），不手写任何数字。
 * 若这里能跑，说明"图纸 → 代码"是通的。
 */
#include <Arduino.h>
#include <SPI.h>
#include "pins.h"

static void printPins() {
  Serial.println("---- pins from netlist ----");
  Serial.printf("LoRa  NSS=%d SCK=%d MISO=%d MOSI=%d RESET=%d DIO0=%d\n",
                PIN_NSS, PIN_SCK, PIN_MISO, PIN_MOSI, PIN_RESET, PIN_RADIO0);
  Serial.printf("WS2812 DIN=%d  LED=%d  BOOT=%d\n", PIN_U8_4, PIN_LED3_2, PIN_BOOT);
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n[bringup] boot");

  pinMode(PIN_LED3_2, OUTPUT);
  pinMode(PIN_NSS, OUTPUT);
  digitalWrite(PIN_NSS, HIGH);
  pinMode(PIN_RESET, OUTPUT);
  pinMode(PIN_RADIO0, INPUT);

  printPins();

  // LoRa 硬复位
  digitalWrite(PIN_RESET, LOW);
  delay(10);
  digitalWrite(PIN_RESET, HIGH);
  delay(50);

  // SPI：SCK/MISO/MOSI/NSS 全部用宏，顺序别写反
  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_NSS);
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_NSS, LOW);
  SPI.transfer(0x42 | 0x80);        // RegVersion，读操作要置最高位
  uint8_t ver = SPI.transfer(0x00);
  digitalWrite(PIN_NSS, HIGH);
  SPI.endTransaction();

  if (ver == 0x12) {
    Serial.printf("[OK]   SX1278 RegVersion = 0x%02X\n", ver);
  } else {
    Serial.printf("[FAIL] SX1278 RegVersion = 0x%02X（期望 0x12）——查 SPI 接线/供电/焊点\n", ver);
  }
}

void loop() {
  digitalWrite(PIN_LED3_2, HIGH);
  delay(400);
  digitalWrite(PIN_LED3_2, LOW);
  delay(400);
}
