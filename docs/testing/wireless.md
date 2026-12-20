# Wi‑Fi 与 BLE 射频实测

> 实测日期：2026-12-19 · 板卡：EspCalc（ESP32-S3-WROOM-1-N16R8） · 板端：MicroPython v1.29.0-dirty
> 自检脚本：[`tests/test_wifi.py`](../../tests/test_wifi.py)、[`tests/test_wifi_link.py`](../../tests/test_wifi_link.py)、[`tests/test_ble.py`](../../tests/test_ble.py) · [实测总览](README.md) · [文档索引](../README.md) · [项目概述](../../README.md)

## 硬件与当前固件的支持范围

- 主控模组是 ESP32-S3-WROOM-1-N16R8。ESP32-S3 集成 **2.4 GHz Wi-Fi（IEEE 802.11 b/g/n）和 Bluetooth 5 LE**，还支持 Bluetooth Mesh；**不支持经典蓝牙（Bluetooth Classic / BR/EDR）**。因此不能把它当蓝牙音频或经典串口蓝牙使用。参考 Espressif 的 [ESP32-S3 产品页](https://www.espressif.com/zh-hans/products/socs/esp32-s3) 和 [BLE 架构说明](https://docs.espressif.com/projects/esp-idf/zh_CN/v6.1/esp32s3/api-guides/ble/overview.html)。本次依据芯片/模组规格，未用外部仪器核验射频认证、天线效率或不同 PHY 的速率。
- 生成配置 `E:\ESP\MicroPython\ports\esp32\build-ESPCalc_S3_N16R8\sdkconfig` 中有 `CONFIG_ESP_WIFI_ENABLED=y`、`CONFIG_BT_ENABLED=y`、`CONFIG_BT_NIMBLE_ENABLED=y`；NimBLE 的 central、peripheral、broadcaster、observer 四种角色均启用，`CONFIG_BT_NIMBLE_MAX_CONNECTIONS=4`，并含 Bluetooth 5 特性支持。不是仅靠芯片手册推测：板端实测可导入 `network`、`socket`、`ssl`、`ntptime`、`urequests` 和 `bluetooth`。`aioble` 未编入（`ImportError: no module named 'aioble'`），但底层 `bluetooth.BLE` 可用；它是可选的高层库，缺失不代表没有 BLE。
- 实际测得的地址：Wi‑Fi STA `58:e6:c5:74:4f:28`，BLE `58:e6:c5:74:4f:2a`。SoftAP 和 Wi‑Fi/BLE 同时工作此次未实测。

## Wi-Fi 扫描

正式脚本：[`tests/test_wifi.py`](../../tests/test_wifi.py)。

- 这是板端自包含的 MicroPython 自检，不保存任何 SSID 或密码，也不进行连接。用 `network.WLAN(network.STA_IF)` 打开 STA，读取 MAC，调用一次 `scan()`，按 RSSI 从强到弱打印每条记录的 SSID、信道、RSSI 和认证类型；最后恢复原先的接口开关状态。扫描时接口保持未关联，`status=1000` 即 `STAT_IDLE`、`isconnected()=0`。无扫描结果会抛异常，主机返回非 0。
- 正式实跑（COM4，`--timeout 25`）退出 0。输出含 `WIFI_STA_READY active=1 mac=58:e6:c5:74:4f:28 hostname=mpy-esp32s3`，随后：

```text
WIFI_SCAN_RESULT reports=16 named_unique=13 scan_ms=2502
WIFI_SCAN_SUMMARY reports=16 named_unique=13 blank_name=3 rssi_min=-93 rssi_max=-44 channels=1,4,5,6,7,8,9,11
WIFI_SCAN_NOT_CONNECTED status=1000 connected=0
WIFI_SCAN_RESTORED active=0
RESULT PASS WIFI_SCAN_AND_RADIO reports=16
```

- 这一结果是当次环境快照：16 条 BSSID 记录中 13 个不重复的有名称 SSID、3 条空名称记录；信道落在 1/4/5/6/7/8/9/11（均为 2.4 GHz），最强 −44 dBm、最弱 −93 dBm，扫描耗时 2502 ms。早先临时探针另一次得到 17 条记录，说明附近网络和计数会随环境/时间变化。脚本确实收到并解析了带中文和空名称的 SSID，射频扫描和基本结果解析可用。
- **扫描脚本的边界**：只验证 STA 驱动初始化、射频扫描及结果解析、资源释放；它本身不断言能关联或访问网络。关联、密码认证、DHCP、DNS、TCP/HTTP 由下方独立的 `test_wifi_link.py` 实测。主机没有无线网卡，扫描通过也不能单独当成“已联网”。

## Wi-Fi 实际联网

正式脚本：[`tests/test_wifi_link.py`](../../tests/test_wifi_link.py)。

- 用户提供了可用的 2.4 GHz 测试热点凭证后实测。`test_wifi_link.py` **不内嵌 SSID 或密码**，只读取内存中预先注入的 `WIFI_SSID`、`WIFI_PASSWORD`。主机用 `board_runner.py --define-from-env WIFI_SSID=<主机环境变量> --define-from-env WIFI_PASSWORD=<主机环境变量>` 读取环境变量，在发送给 raw REPL 的源码前加上 Python 赋值；凭证只存在于主机进程环境和 USB 内存传输/板端 RAM。没有创建含凭证的主机脚本或板载文件，运行输出也不打印凭证；脚本在 `finally` 中从 raw REPL 的模块全局变量里删除注入的两个凭证变量，成功或失败都不把明文留在 REPL 全局命名空间。
- 流程：把原为关闭的 STA 打开，调用 `connect(SSID, password)`，每 100 ms 读一次状态，最多等 30 秒；要求 `isconnected()` 且 IPv4 非 `0.0.0.0`。随后读取 IP/掩码/网关/DNS 与 RSSI，用 `socket.getaddrinfo('www.baidu.com', 80)` 做 DNS，建立带 10 秒超时的 TCP 连接，发送 58 字节的 `GET / HTTP/1.0`（`Host: www.baidu.com`、`Connection: close`），循环 `recv(512)` 到对端关闭。只有状态行是 HTTP/1.x 200 且响应头后确实捕获到响应体才成功；任何阶段异常都返回非 0，并在 `finally` 中断开、关闭 WLAN。
- 百度响应的 HTTP 头接近 1 KB。初版自检只缓存前 512 字节，虽已完整收到 18,141 字节且状态为 200，却找不到头尾分隔符而误判失败；将 `CAPTURE_BYTES` 提到 8192 后正常解析。这说明看 `bytes=` 和状态行之外还要检查响应体解析，不能把那次误报当作联网失败。
- 改用百度后的首次完整通过输出如下（COM4，主机 `--timeout 45`，退出码 0）：

```text
WIFI_LINK_BEFORE active=0 connected=0
WIFI_LINK_STA_READY active=1 mac=58:e6:c5:74:4f:28
WIFI_LINK_CONNECT_CALL_MS 2
WIFI_LINK_STATUS code=1000 name=STAT_IDLE connected=0 elapsed_ms=19
WIFI_LINK_STATUS code=1010 name=STAT_GOT_IP connected=1 elapsed_ms=1438
WIFI_LINK_DHCP_OK elapsed_ms=1439 ip=192.168.0.11 netmask=255.255.255.0 gateway=192.168.0.1 dns=192.168.1.1
WIFI_LINK_RSSI_DBM -39
WIFI_LINK_DNS_OK host=www.baidu.com ms=1 addresses=['36.152.44.132']
WIFI_LINK_TCP_CONNECTED peer=36.152.44.132:80 connect_ms=57 request_bytes=58
WIFI_LINK_HTTP_RECV bytes=18141 chunks=38 elapsed_ms=181 status=HTTP/1.0 200 OK body_prefix_seen=7194
WIFI_LINK_HTTP_HEADERS text/html=1 connection_close=0
WIFI_LINK_RESTORED active=0 connected=0
RESULT PASS WIFI_STA_ASSOCIATION_DHCP DNS TCP_HTTP_200
```

- 实跑证明：STA 成功关联到用户给定的热点并完成 DHCP，得到 `192.168.0.11`、掩码 `255.255.255.0`、网关 `192.168.0.1`、DNS `192.168.1.1`；连接建立时 RSSI 为 −39 dBm。板端 DNS 把 `www.baidu.com` 解析为公网地址 `36.152.44.132`，TCP 连接成功，58 字节 GET 发出，收到 `HTTP/1.0 200 OK`、`Content-Type: text/html`，循环 `recv(512)` 共 38 次、18,141 字节。`elapsed_ms=181` 是从 TCP connect 开始到对端关闭，其中 connect 57 ms；8192 字节缓存中有 7194 字节位于响应头之后，确认为响应体。`connection_close=0` 只表示响应头里没有显式的 `Connection: close`；这里用的是 HTTP/1.0，服务端发完后关闭连接，`recv` 正常返回空字节串结束。最后已恢复 WLAN 关闭、未连接。
- 随后又对百度连续跑了 10 轮同一正式脚本，**10/10 PASS**（加上上面首次完整通过，合计 11/11）；各轮 `finally` 都恢复关闭并清除注入变量。逐轮记录：

| 轮次 | DHCP ms | RSSI dBm | DNS ms | TCP connect ms | 从 connect 到收完 ms | recv 次数 | 收到字节 | 状态 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 1538 | −40 | 0 | 1520 | 1638 | 38 | 18141 | HTTP/1.0 200 OK |
| 2 | 1438 | −42 | 1 | 25 | 733 | 37 | 18141 | HTTP/1.0 200 OK |
| 3 | 1437 | −45 | 0 | 28 | 731 | 38 | 18141 | HTTP/1.0 200 OK |
| 4 | 1438 | −42 | 1 | 45 | 1085 | 38 | 18141 | HTTP/1.0 200 OK |
| 5 | 1539 | −38 | 0 | 24 | 5735 | 37 | 18141 | HTTP/1.0 200 OK |
| 6 | 1438 | −38 | 0 | 64 | 2079 | 37 | 18141 | HTTP/1.0 200 OK |
| 7 | 1438 | −38 | 0 | 60 | 481 | 39 | 18141 | HTTP/1.0 200 OK |
| 8 | 1437 | −43 | 1 | 51 | 750 | 38 | 18141 | HTTP/1.0 200 OK |
| 9 | 1638 | −40 | 1 | 76 | 795 | 37 | 18141 | HTTP/1.0 200 OK |
| 10 | 1438 | −44 | 0 | 41 | 2742 | 37 | 18141 | HTTP/1.0 200 OK |

- 11 次成功的整体范围：DHCP 1437–1638 ms、RSSI −38～−45 dBm、DNS 0–1 ms、TCP connect 24–1520 ms、从 connect 到收完 181–5735 ms。每轮都是 `RESULT PASS WIFI_STA_ASSOCIATION_DHCP DNS TCP_HTTP_200`、主机退出 0，响应均 18,141 字节、HTTP/1.0 200、text/html；缓存中正文前缀每次 7194 字节。**截至这些测试百度端点未出现失败**；但同一网络下耗时从约 0.18 秒到 5.7 秒波动很大，且最长等待仍小于脚本 10 秒 socket 超时，所以只能得出本轮短时可用，不能保证每次响应快或长期稳定。
- 作为此前换端点前的对比：同一正式脚本对 `example.com` 曾实跑 8 次，6 次 PASS、2 次在 `tcp_http` 阶段失败。一次是 `recv` 报 `OSError: [Errno 116] ETIMEDOUT`（10 秒 socket 超时）；另一次打印 `WIFI_LINK_TCP_CONNECTED ... connect_ms=1353 request_bytes=56` 后遇 `OSError: [Errno 104] ECONNRESET`。两次都已关联、获得同一个 DHCP 地址并完成 DNS，`finally` 恢复 WLAN 并清除凭证；随后重跑示例端点又成功。成功轮次的 DHCP 为 1436–1938 ms、TCP connect 211–302 ms、从 connect 到收完 442–610 ms、响应 891/892 字节。改测百度后本轮没有再发生这类失败，说明端点或路径表现有差异；现有证据不能把旧失败归因于热点、ESP32、CDN 或限流，也没有在换用百度后重跑旧的 8 次对照。
- 为检查是否完全上不了其他站点，换百度前还跑过已删除的一次性多站点探针：一次关联/DHCP（1403 ms，RSSI −39 dBm）后，依次对 6 个公网 HTTP 端点各请求一次，**6/6 都收到预期状态与数据**：

| 公网端点 | 解析到的 IPv4 | DNS / TCP connect / 总耗时 (ms) | 响应 | 收到字节 |
| --- | --- | --- | --- | --- |
| `cp.cloudflare.com` `/generate_204` | 104.16.133.229 | 20 / 220 / 486 | HTTP/1.1 204 No Content | 806 |
| `detectportal.firefox.com` `/success.txt` | 146.75.45.91 | 9 / 1107 / 1213 | HTTP/1.1 200 OK | 376 |
| `connect.rom.miui.com` `/generate_204` | 111.13.40.33 | 18 / 28 / 62 | HTTP/1.1 204 No Content | 104 |
| `www.baidu.com` `/` | 36.152.44.132 | 12 / 34 / 183 | HTTP/1.0 200 OK | 18141（74 次 recv） |
| `www.msftconnecttest.com` `/connecttest.txt` | 2.17.106.83 | 17 / 164 / 268 | HTTP/1.0 200 OK | 187 |
| `example.com` `/` | 172.66.147.243 | 8 / 244 / 554 | HTTP/1.1 200 OK | 891 |

- 这说明 Wi‑Fi 能访问多个不同的国内外公网主机，并非只能扫到热点；探针单次全部通过，与示例端点的偶发失败不矛盾。综合现有证据，后续应用应使用带超时和有限重试的请求，并将百度本轮 11/11 视为短时功能验证，而非长期稳定性或延迟保证。
- **边界**：只用了用户提供的单个 2.4 GHz AP；正式脚本默认访问 `www.baidu.com:80`，本次共 11 轮，多站点探针每个端点只有一次。未测 HTTPS/TLS 握手与证书校验、UDP/ICMP、其他端口或受限网络、吞吐极限/延迟分布、长时间运行、断线自动重连、Wi‑Fi 省电模式、SoftAP、MAC/PHY 细节或 Wi‑Fi 与 BLE 并发；不能把这次功能验证当作全功能/性能验收。

## BLE 广播调用

正式脚本：[`tests/test_ble.py`](../../tests/test_ble.py)。

- `test_ble.py` 要求进入时 BLE 未激活，随后调用 `bluetooth.BLE().active(True)`，读取地址与 MTU，构造一个仅用于测试的原始广播包（Flags + Complete Local Name `EspCalc-BLE-Test`，未声明任何 GATT 服务），调用 `gap_advertise` 并确认控制器仍激活，最后停止广播并将 BLE 关闭。离开时恢复 `active=0`。
- 正式实跑退出 0，关键输出：

```text
BLE_STARTED active=1 address=58:e6:c5:74:4f:2a address_type=0 mtu=256
BLE_ADV_DATA hex=020106110945737043616c632d424c452d54657374 name=EspCalc-BLE-Test
BLE_ADV_CALL_ACCEPTED active=1
BLE_RESTORED active=0
RESULT PASS BLE_START_READ_ADDRESS_ADVERTISE_CALL (over-air observation not included)
```

- 这证明 **BLE 控制器/协议栈能启动、能读地址和 MTU，MicroPython 接受了广播参数**。它**没有证明**另一台设备实际收到了无线广播，也未验证扫描/中央连接、外设连接、配对绑定、GATT 服务读写、通知/指示、吞吐或与 Wi‑Fi 并发。需要完整蓝牙应用时，还要做双设备空中实测并决定是否加入 `aioble` 之类的上层库。
