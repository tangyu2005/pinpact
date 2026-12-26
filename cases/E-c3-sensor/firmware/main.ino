/*
 * 案例 E · ESP32-C3 传感器节点（合成）
 *
 * 只做一件事：证明 C3 的引脚表能用、检查器能跑。
 * 引脚全部来自 pins.h（由网表生成），代码里没有手写数字。
 */
#include <Arduino.h>
#include "pins.h"

void setup() {
  Serial.begin(115200);
  pinMode(PIN_KEY, INPUT_PULLUP);    // 按键（strapping 脚 GPIO2）
  pinMode(PIN_BOOT, INPUT_PULLUP);   // BOOT（strapping 脚 GPIO9）
  pinMode(PIN_LED, OUTPUT);          // LED（strapping 脚 GPIO8）
}

void loop() {
  // 按键按下时点亮 LED
  digitalWrite(PIN_LED, digitalRead(PIN_KEY) == LOW ? HIGH : LOW);
  delay(50);
}
