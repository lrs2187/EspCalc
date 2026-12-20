#ifndef MICROPY_HW_BOARD_NAME
#define MICROPY_HW_BOARD_NAME               "EspCalc ESP32-S3-WROOM-1-N16R8"
#endif
#define MICROPY_HW_MCU_NAME                 "ESP32-S3"

// Match the upstream ESP32_GENERIC_S3 defaults until the board is tested in hardware.
#define MICROPY_HW_ENABLE_UART_REPL         (1)

#define MICROPY_HW_I2C0_SCL                 (9)
#define MICROPY_HW_I2C0_SDA                 (8)
