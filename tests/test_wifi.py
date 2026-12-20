"""EspCalc board-side Wi-Fi scan self-test for MicroPython on ESP32-S3."""

import network
import os
import sys
import time


AUTH_NAMES = {
    0: 'OPEN', 1: 'WEP', 2: 'WPA_PSK', 3: 'WPA2_PSK',
    4: 'WPA_WPA2_PSK', 5: 'WPA2_ENTERPRISE', 6: 'WPA3_PSK',
    7: 'WPA2_WPA3_PSK', 8: 'WAPI_PSK', 9: 'WPA3_ENT_192',
    10: 'WPA3_EXT_PSK', 11: 'WPA3_EXT_PSK_MIXED_MODE', 12: 'OWE',
}


def main():
    print('WIFI_BUILD release=%s board=%s' % (os.uname().release, sys.implementation._build))
    w = network.WLAN(network.STA_IF)
    was_active = w.active()
    print('WIFI_SCAN_BEFORE active=%d connected=%d' % (was_active, w.isconnected()))
    try:
        w.active(True)
        mac = ':'.join('%02x' % v for v in w.config('mac'))
        print('WIFI_STA_READY active=%d mac=%s hostname=%s' % (w.active(), mac, network.hostname()))
        t0 = time.ticks_ms()
        raw = w.scan()
        scan_ms = time.ticks_diff(time.ticks_ms(), t0)
        rows = []
        for item in raw:
            ssid, bssid, channel, rssi, auth, hidden = item[:6]
            name = ssid.decode('utf-8', 'replace') if isinstance(ssid, (bytes, bytearray)) else str(ssid)
            rows.append((rssi, channel, auth, bool(hidden), name, bytes(bssid)))
        rows.sort(key=lambda r: -r[0])
        print('WIFI_SCAN_RESULT reports=%d named_unique=%d scan_ms=%d' % (len(rows), len(set(r[4] for r in rows if r[4])), scan_ms))
        for i, (rssi, channel, auth, hidden, name, bssid) in enumerate(rows, 1):
            print('WIFI_AP index=%d rssi=%d channel=%d auth=%d auth_name=%s hidden_flag=%d ssid=%r' % (i, rssi, channel, auth, AUTH_NAMES.get(auth, 'UNKNOWN'), hidden, name))
        if not rows:
            raise RuntimeError('Wi-Fi scan returned no access points')
        channels = sorted(set(r[1] for r in rows))
        print('WIFI_SCAN_SUMMARY reports=%d named_unique=%d blank_name=%d rssi_min=%d rssi_max=%d channels=%s' % (len(rows), len(set(r[4] for r in rows if r[4])), sum(not r[4] for r in rows), min(r[0] for r in rows), max(r[0] for r in rows), ','.join(str(c) for c in channels)))
        print('WIFI_SCAN_NOT_CONNECTED status=%d connected=%d' % (w.status(), w.isconnected()))
    finally:
        if not was_active:
            w.active(False)
        print('WIFI_SCAN_RESTORED active=%d' % w.active())
    print('RESULT PASS WIFI_SCAN_AND_RADIO reports=%d' % len(rows))


main()