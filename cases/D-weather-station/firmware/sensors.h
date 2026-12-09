#pragma once

/* 传感器引脚与参数 */

#define RAIN_PIN     4   /* 雨量计干簧管：图纸实际接 GPIO5 → 脱钩 */
#define WIND_PIN     6   /* 风速计脉冲：工程里没有网络连到 GPIO6 */

#define BME280_ADDR  0x76
#define SD_LOG_EVERY_MS 60000
