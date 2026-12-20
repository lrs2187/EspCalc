"""EspCalc microSD self-test for ESP32-S3-WROOM-1-N16R8.

Run through tests/board_runner.py over the USB REPL. This uses the board's
SPI3 SD slot (MicroPython slot=2) on CS=IO9, MISO=IO48, MOSI=IO6, SCK=IO18.
It creates only a temporary file under /sd, checks it after a full unmount
and fresh card-object initialization, then removes it.
"""
import gc
import machine
import os
import time

MISO, MOSI, SCK, CS = 48, 6, 18, 9
INIT_HZ = 400_000
TEST_HZ = 4_000_000
TEST_FILE = '/sd/espcalc_sd_selftest.bin'
TEST_BYTES = 64 * 1024
data = bytes((i * 73 + 19) & 255 for i in range(TEST_BYTES))
sd = None
mounted = False

def new_card(freq):
    return machine.SDCard(slot=2, width=1, miso=MISO, mosi=MOSI, sck=SCK, cs=CS, freq=freq)

def mount():
    global mounted
    os.mount(sd, '/sd')
    mounted = True

def unmount():
    global mounted
    os.umount('/sd')
    mounted = False

def release():
    global sd
    if sd is not None:
        sd.deinit()
        sd = None
        gc.collect()

try:
    # A previous raw-REPL run may have left an unreachable SDCard object.
    # Reclaim it before allocating SPI3 again.
    gc.collect()
    print('ESP_ESP32_S3_WROOM_1_N16R8 microSD self-test')
    sd = new_card(INIT_HZ)
    info = sd.info()
    # SDCard.info() returns (logical capacity in bytes, sector size) on this port.
    print('CARD_INIT PASS freq=%d capacity_bytes=%d sector_bytes=%d' % (INIT_HZ, info[0], info[1]))
    mount()
    root_before = sorted(os.listdir('/sd'))
    sv = os.statvfs('/sd')
    print('MOUNT PASS root_before=%r' % (root_before,))
    print('FILESYSTEM block=%d blocks=%d free=%d' % (sv[1], sv[2], sv[3]))
    unmount()
    release()
    time.sleep_ms(50)

    sd = new_card(TEST_HZ)
    mount()
    print('REINIT PASS freq=%d' % TEST_HZ)
    t0 = time.ticks_ms()
    with open(TEST_FILE, 'wb') as f:
        written = f.write(data)
    write_ms = time.ticks_diff(time.ticks_ms(), t0)
    print('WRITE bytes=%d ms=%d' % (written, write_ms))
    assert written == TEST_BYTES, 'short write'
    unmount()
    release()
    time.sleep_ms(50)

    # A fresh SDCard object must find the same bytes: not just a RAM cache.
    sd = new_card(TEST_HZ)
    mount()
    actual_size = os.stat(TEST_FILE)[6]
    t0 = time.ticks_ms()
    with open(TEST_FILE, 'rb') as f:
        got = f.read(TEST_BYTES + 1)
    read_ms = time.ticks_diff(time.ticks_ms(), t0)
    print('READ bytes=%d stat_size=%d ms=%d' % (len(got), actual_size, read_ms))
    assert actual_size == TEST_BYTES, 'wrong file size'
    assert got == data, 'read-back mismatch'
    print('VERIFY PASS unmount_remount=1 byte_compare=equal')
    print('THROUGHPUT write_kib_per_s=%.1f read_kib_per_s=%.1f' % (TEST_BYTES * 1000.0 / write_ms / 1024.0, TEST_BYTES * 1000.0 / read_ms / 1024.0))
    os.remove(TEST_FILE)
    assert TEST_FILE.rsplit('/', 1)[1] not in os.listdir('/sd')
    print('CLEANUP PASS temporary file removed')
    unmount()
    release()
    print('RESULT PASS SD_INIT_MOUNT_WRITE_REMOUNT_READ_CLEANUP')
except Exception as exc:
    print('RESULT FAIL %s: %s' % (type(exc).__name__, exc))
    raise
finally:
    if mounted:
        try:
            os.umount('/sd')
        except Exception:
            pass
    if sd is not None:
        try:
            sd.deinit()
        except Exception:
            pass
        sd = None
    gc.collect()