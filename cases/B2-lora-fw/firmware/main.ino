/*
 * Lora 低功耗远程通信开发板 · 最小固件（演示用例，非完整产品固件）
 *
 * 这个文件的目的不是实现功能，而是演示一件事：
 *   引脚全部来自 pins.h（由网表生成），所以"图纸 ↔ 代码"天然一致，
 *   跑 pinpact check 应该零脱钩。
 *
 * 对照案例 B2 的说明：改掉其中任意一个宏的值，就能复现"脱钩"。
 */
#include <Arduino.h>
#include "pins.h"

void setup() {
  Serial.begin(115200);

  // LoRa（SX1278）片选：空闲拉高
  pinMode(PIN_NSS, OUTPUT);
  digitalWrite(PIN_NSS, HIGH);

  // LoRa 复位与中断
  pinMode(PIN_RESET, OUTPUT);
  pinMode(PIN_RADIO0, INPUT);

  // WS2812 数据线（U8 的 DIN）
  pinMode(PIN_U8_4, OUTPUT);

  // 状态灯与用户按键
  pinMode(PIN_LED3_2, OUTPUT);
  pinMode(PIN_BOOT, INPUT_PULLUP);

  Serial.println("pinpact demo: pins from netlist");
}

void loop() {
  digitalWrite(PIN_LED3_2, HIGH);
  delay(500);
  digitalWrite(PIN_LED3_2, LOW);
  delay(500);
}
