"""EspCalc board-side BLE self-test for MicroPython on ESP32-S3 (NimBLE)."""

import bluetooth
import os
import sys
import time


def main():
    print('BLE_BUILD release=%s board=%s' % (os.uname().release, sys.implementation._build))
    b = bluetooth.BLE()
    if b.active():
        raise RuntimeError('BLE already active before self-test')
    try:
        b.active(True)
        mac_cfg = b.config('mac')
        mac = bytes(mac_cfg[1]) if isinstance(mac_cfg, tuple) else bytes(mac_cfg)
        addr_type = mac_cfg[0] if isinstance(mac_cfg, tuple) else -1
        print('BLE_STARTED active=%d address=%s address_type=%d mtu=%d' % (b.active(), ':'.join('%02x' % v for v in mac), addr_type, b.config('mtu')))
        # Flags (LE General Discoverable + BR/EDR unsupported) and Complete Local Name.
        # No GATT service is advertised or claimed by this controller-only test.
        name = b'EspCalc-BLE-Test'
        adv = bytes((0x02, 0x01, 0x06, len(name) + 1, 0x09)) + name
        print('BLE_ADV_DATA hex=%s name=%s' % (adv.hex(), name.decode()))
        b.gap_advertise(100000, adv_data=adv)
        print('BLE_ADV_CALL_ACCEPTED active=%d' % b.active())
        time.sleep_ms(500)
        b.gap_advertise(None)
    finally:
        try:
            b.gap_advertise(None)
        except Exception:
            pass
        b.active(False)
        time.sleep_ms(100)
        print('BLE_RESTORED active=%d' % b.active())
    print('RESULT PASS BLE_START_READ_ADDRESS_ADVERTISE_CALL (over-air observation not included)')


main()