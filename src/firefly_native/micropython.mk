# Legacy Make build hook (used by the unix-port parity build).
# The ESP32 firmware uses micropython.cmake; both compile the same C core.
FF_NATIVE_DIR := $(USERMOD_DIR)
SRC_USERMOD_C += $(FF_NATIVE_DIR)/firefly_native.c $(FF_NATIVE_DIR)/firefly_engine.c $(FF_NATIVE_DIR)/firefly_engine_rgb666.c $(FF_NATIVE_DIR)/firefly_ttf.c
CFLAGS_USERMOD += -I$(FF_NATIVE_DIR)
