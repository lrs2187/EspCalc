"""EspCalc board-side live Wi-Fi link test: association, DHCP, DNS and HTTP."""

# WIFI_SSID and WIFI_PASSWORD are NOT stored in this file. The host runner
# injects them into the in-memory raw-REPL source via --define-from-env.

import network
import socket
import time


HOST = "www.baidu.com"
PORT = 80
LINK_TIMEOUT_MS = 30000
IO_TIMEOUT_S = 10
CAPTURE_BYTES = 8192  # enough for Baidu's response headers plus some body
HTTP_REQUEST = ("GET / HTTP/1.0\r\nHost: %s\r\nConnection: close\r\n\r\n" % HOST).encode()


def status_name(value):
    for attr in dir(network):
        if attr.startswith("stat_") or attr.startswith("STAT_"):
            if getattr(network, attr) == value:
                return attr
    return "UNKNOWN"


def send_all(sock, payload):
    sent = 0
    while sent < len(payload):
        count = sock.send(payload[sent:])
        if not count:
            raise OSError("socket send returned zero")
        sent += count
    return sent


def main():
    stage = "credentials"
    wlan = None
    try:
        try:
            ssid = WIFI_SSID
            password = WIFI_PASSWORD
        except NameError:
            raise RuntimeError("WIFI_SSID/WIFI_PASSWORD missing; inject with board_runner --define-from-env")
        if not isinstance(ssid, str) or not ssid or not isinstance(password, str) or not password:
            raise ValueError("injected Wi-Fi SSID and password must be non-empty strings")

        wlan = network.WLAN(network.STA_IF)
        was_active = wlan.active()
        print("WIFI_LINK_BEFORE active=%d connected=%d" % (was_active, wlan.isconnected()))
        if was_active:
            wlan.active(False)
            time.sleep_ms(150)

        stage = "radio_start"
        wlan.active(True)
        mac = ":".join("%02x" % b for b in wlan.config("mac"))
        print("WIFI_LINK_STA_READY active=%d mac=%s" % (wlan.active(), mac))

        stage = "associate"
        started = time.ticks_ms()
        wlan.connect(ssid, password)
        print("WIFI_LINK_CONNECT_CALL_MS %d" % time.ticks_diff(time.ticks_ms(), started))
        last_status = None
        while time.ticks_diff(time.ticks_ms(), started) < LINK_TIMEOUT_MS:
            status = wlan.status()
            if status != last_status:
                print("WIFI_LINK_STATUS code=%d name=%s connected=%d elapsed_ms=%d" % (status, status_name(status), wlan.isconnected(), time.ticks_diff(time.ticks_ms(), started)))
                last_status = status
            if wlan.isconnected():
                break
            time.sleep_ms(100)
        if not wlan.isconnected():
            raise RuntimeError("STA did not get an IP within %d ms (status=%d %s)" % (LINK_TIMEOUT_MS, wlan.status(), status_name(wlan.status())))
        link_ms = time.ticks_diff(time.ticks_ms(), started)

        stage = "ifconfig"
        cfg = wlan.ifconfig()
        if len(cfg) < 4 or cfg[0] == "0.0.0.0":
            raise RuntimeError("DHCP did not provide a usable IPv4 configuration")
        print("WIFI_LINK_DHCP_OK elapsed_ms=%d ip=%s netmask=%s gateway=%s dns=%s" % (link_ms, cfg[0], cfg[1], cfg[2], cfg[3]))
        print("WIFI_LINK_RSSI_DBM %s" % str(wlan.status("rssi")))

        stage = "dns"
        dns_started = time.ticks_ms()
        infos = socket.getaddrinfo(HOST, PORT)
        dns_ms = time.ticks_diff(time.ticks_ms(), dns_started)
        addresses = [info[4][0] for info in infos if info[0] == socket.AF_INET]
        if not addresses:
            raise RuntimeError("DNS returned no IPv4 address for %s" % HOST)
        print("WIFI_LINK_DNS_OK host=%s ms=%d addresses=%s" % (HOST, dns_ms, addresses))

        stage = "tcp_http"
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(IO_TIMEOUT_S)
        try:
            tcp_started = time.ticks_ms()
            sock.connect((addresses[0], PORT))
            connect_ms = time.ticks_diff(time.ticks_ms(), tcp_started)
            sent = send_all(sock, HTTP_REQUEST)
            print("WIFI_LINK_TCP_CONNECTED peer=%s:%d connect_ms=%d request_bytes=%d" % (addresses[0], PORT, connect_ms, sent))
            first = bytearray()
            total = 0
            chunks = 0
            while True:
                data = sock.recv(512)
                if not data:
                    break
                chunks += 1
                total += len(data)
                if len(first) < CAPTURE_BYTES:
                    first.extend(data[:CAPTURE_BYTES - len(first)])
            http_ms = time.ticks_diff(time.ticks_ms(), tcp_started)
        finally:
            sock.close()

        head = bytes(first)
        header, separator, body_head = head.partition(b"\r\n\r\n")
        status_line = head.split(b"\r\n", 1)[0]
        fields = status_line.split(b" ")
        ok = len(fields) >= 2 and fields[0].startswith(b"HTTP/1.") and fields[1] == b"200" and separator and len(body_head) > 0
        print("WIFI_LINK_HTTP_RECV bytes=%d chunks=%d elapsed_ms=%d status=%s body_prefix_seen=%d" % (total, chunks, http_ms, status_line.decode("ascii", "replace"), len(body_head)))
        print("WIFI_LINK_HTTP_HEADERS text/html=%d connection_close=%d" % (b"Content-Type: text/html" in header, b"Connection: close" in header))
        if not ok:
            raise RuntimeError("HTTP response was not 200 with a body")
    except Exception as exc:
        print("RESULT FAIL WIFI_LINK stage=%s error=%s: %s" % (stage, type(exc).__name__, exc))
        raise
    finally:
        if wlan is not None:
            try:
                wlan.disconnect()
            except Exception:
                pass
            try:
                wlan.active(False)
            except Exception:
                pass
            time.sleep_ms(200)
            try:
                print("WIFI_LINK_RESTORED active=%d connected=%d" % (wlan.active(), wlan.isconnected()))
            except Exception as exc:
                print("WIFI_LINK_RESTORE_STATUS_ERROR %s" % type(exc).__name__)
    print("RESULT PASS WIFI_STA_ASSOCIATION_DHCP DNS TCP_HTTP_200")


try:
    main()
finally:
    # Raw REPL shares module globals between submissions. Drop the injected
    # credential values from RAM when the test finishes (pass or fail).
    for secret_name in ("WIFI_SSID", "WIFI_PASSWORD"):
        try:
            globals().pop(secret_name, None)
        except Exception:
            pass
