#include <Arduino.h>
#include "pins.h"
#include "sensors.h"

static volatile uint32_t rainTicks = 0;
static volatile uint32_t windTicks = 0;

void IRAM_ATTR onRain() { rainTicks++; }
void IRAM_ATTR onWind() { windTicks++; }

void setup() {
  Serial.begin(115200);

  pinMode(PIN_SD_CS, OUTPUT);     /* 宏形式，扫描器不追，交给 LLM 语义层 */
  pinMode(45, INPUT_PULLUP);      /* 启动键 */
  pinMode(6, INPUT);              /* 风速计 */

  attachInterrupt(digitalPinToInterrupt(RAIN_PIN), onRain, FALLING);
  attachInterrupt(digitalPinToInterrupt(WIND_PIN), onWind, FALLING);
}

void loop() {
  Serial.printf("rain=%lu wind=%lu\n", rainTicks, windTicks);
  delay(1000);
}
