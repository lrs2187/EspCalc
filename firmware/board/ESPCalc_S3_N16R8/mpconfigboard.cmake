# EspCalc custom board derived from the upstream ESP32_GENERIC_S3 board.
# Target: ESP32-S3-WROOM-1-N16R8 (16 MiB quad flash, 8 MiB octal PSRAM).
include("${CMAKE_CURRENT_LIST_DIR}/../ESP32_GENERIC_S3/mpconfigboard.cmake")

# N16R8 = 8 MiB Octal PSRAM; select it explicitly because this board has no
# separate variant. Applied last so these values override generic defaults.
list(APPEND SDKCONFIG_DEFAULTS
    boards/sdkconfig.240mhz
    boards/sdkconfig.spiram_oct
    "${CMAKE_CURRENT_LIST_DIR}/sdkconfig.board"
)
