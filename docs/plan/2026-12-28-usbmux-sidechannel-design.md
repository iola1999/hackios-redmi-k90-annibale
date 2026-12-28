# 原生 USB（usbmux）零待机功耗运维侧通道设计

本文记录在持久原生 USB 模式（`annibale_usb=1`）下，为 `K90Remote` 与 `tools/k90auto/` 无人值守测试提供连续远程控制、截屏、文件传输与一键退回 `xnuloader` Fastboot 空闲态的设备侧与协议设计。关联方案见[原生 USB 设计](2026-12-20-native-usb-design.md)。

## 1. 目标与边界

1. **无人值守连续性**：开启 `annibale_usb=1` 后，宿主机经 macOS `/var/run/usbmuxd` 继续执行命令、拉取扫描输出截屏、收发文件、抓取内核日志，并可单次退回 `xnuloader` Fastboot `idle`（不依赖实体按键）。
2. **零额外待机功耗**：设备端守护进程 `annibale-remoted` 由 `launchd` `Sockets` 按需拉起，无 `RunAtLoad` 与 `KeepAlive`；所有客户端断开后 2 秒内自动退出，空闲期零常驻进程、零定时器、零额外唤醒。
3. **本机沙盒隔离**：仅接受由内核态 `AppleUSBDeviceMux` 建立的回环 TCP 连接，直接拒绝来自本机第三方沙盒应用或普通用户态进程的 `127.0.0.1:29090` 连接。

## 2. 内核安全门禁与能力接口

共新增 4 个 root 专用 `kern.annibale.*` sysctl（均在 `docs/contracts/numbers.toml` 登记）：

| sysctl | 实现位置 | 作用与安全边界 |
| --- | --- | --- |
| `kern.annibale.usbmux_peer_verify` | `bsd/dev/annibale/annibale_usbmux_guard.inc` | 仅 root 可调用；输入 `{local_port, peer_port}`，在 `annibale_usb_native_active()` 成立时通过 `in_pcblookup_hash(&tcbinfo, 127.0.0.1, htons(local_port), 127.0.0.1, htons(peer_port), 0, NULL)` 核验对端 socket 同时满足 `SOF1_IN_KERNEL_SOCKET`、`last_pid == 0`、`last_upid == 0` |
| `kern.annibale.fb_snapshot` | `iokit/Kernel/MiniFramebufferSnapshot.inc` | 仅 root 可读；空闲零常驻内存。按需在 `owner->fLock` 下拷贝当前扫描输出帧（依次覆盖 `fbd_active()`、`flip.ready && dpuScale.active`、`flip.va[flip.shown]` 与 `vinfo`），释放锁后输出 24 字节 `K90F` 帧头与原始像素并立即释放临时缓冲 |
| `kern.annibale.fastboot_next` | `bsd/dev/annibale/annibale_nvram.inc` | 仅 root 可读写；写入 `1` 时向 `darwin_nvram` 块 4（`0x4000`）写入 `"ANNFAST1"`、刷新 UFS 缓存并回读校验，不动 `[0x0000, 0x4000)` 中的 CHRP `annibale_usb=1`；下次重启由 `xnuloader` 的 `nvram_fastboot_consume()` 在进入菜单与内核前消费清除并停在 Fastboot `idle` |
| `kern.annibale.live_log` | `bsd/dev/annibale/annibale_threads.c`、`osfmk/arm64/loader_return.c` | 仅 root 可读；调用 `loader_live_log_copy()` 线性化读取最多 256 KiB 实时 `loader_log` 尾部 |

## 3. 设备侧按需守护进程与 `annsh -c`

- **按需拉起**：`userland/com.annibale.remoted.plist` 在 `127.0.0.1:29090` 声明 `Sockets.Listener`（`UserName=root`、`ThrottleInterval=0`，无 `RunAtLoad`/`KeepAlive`），并打包至 `root.apfs` 的 `/LaunchDaemons/` 与 `/xpc/launchd.plist` 缓存。
- **鉴权优先**：`annibale-remoted` 调用 `launch_activate_socket("Listener", ...)` 接收连接后，在读取首字节前执行 `kern.annibale.usbmux_peer_verify`，未通过立即 `close()`。
- **复用 `annsh` 命令语义**：`userland/src/apps/annsh.c` 新增 `-c <command>` 单次执行模式（直接写 `stdout`、无 600 行控制台截断、支持 `ANNSH_TIMEOUT_SEC`）；`annibale-remoted` 的 `EXEC` 直接 `posix_spawn("/annibale/bin/annsh", {"annsh", "-c", cmd})` 并以独立进程组控制超时，保持与 `oem sh` 完全一致的内建命令与二进制执行行为。

## 4. `K90M` v1 二进制线协议

监听端口固定为 `127.0.0.1:29090`，所有多字节整数采用小端字节序，请求与响应均采用自然对齐的 16 字节定长头：

- **请求头**（`<4sHHII`，16 字节）：`magic[4]="K90M"`、`ver(u16)=1`、`op(u16)`、`flags(u32)`、`len(u32)`（单帧负载上限 32 MiB）。
- **响应头**（`<4sHHiI`，16 字节）：`magic[4]="K90M"`、`ver(u16)=1`、`op(u16)`（原样回显）、`status(i32)`（`0` 表示成功，正数为 POSIX `errno`）、`len(u32)`。

| Opcode | 名称 | 请求负载 | 响应负载 |
| --- | --- | --- | --- |
| `0x0001` | `INFO` | 空 | UTF-8 `key=value\n`（`board=annibale`、`osversion`、`protocol=1`、`screen`、`annibale_usb`、`uptime_s`） |
| `0x0002` | `EXEC` | `timeout_ms(u32)` + UTF-8 命令 | `exit_code(i32)` + `elapsed_ms(u32)` + 合并标准输出与错误输出 |
| `0x0003` | `SCREENSHOT` | 空；`flags bit 0`: `0=raw`, `1=zlib` | `width(u32)` `height(u32)` `stride(u32)` `format(u32: 0=bgra,1=l10r)` `compression(u32: 0=raw,1=zlib)` `raw_len(u32)` + 像素负载 |
| `0x0004` | `PUSH` | `mode(u32)` `uid(u32)` `gid(u32)` `crc32(u32)` `path_len(u16)` `rsv(u16)` + 绝对路径 + 数据；`flags bit 0`: `0` 原子 `.k90tmp` 改名，`1` 追加分片（`K90M_PUSH_APPEND`） | 空 |
| `0x0005` | `PULL` | UTF-8 绝对路径 | `size(u64)` `crc32(u32)` `rsv(u32)` + 文件数据（上限 64 MiB） |
| `0x0006` | `LOG` | 可选 `max_bytes(u32)` | 最近内核日志字节 |
| `0x0007` | `RETURN_LOADER` | 空 | 空（写入并回读验证 `ANNFAST1`、`sync()`、发送响应并排空连接后再执行 `reboot(RB_AUTOBOOT)`） |
| `0x0008` | `SAFEMODE_REBOOT` | `level(u32: 1 或 2)` | 空（写 `IODTNVRAM` `annibale-safemode` 并同步、`sync()`、发送响应后再重启） |

## 5. 宿主与真机验证

- **内核宿主测试**：`hackios-xnu-kernel/tools/tests/test-annibale-usbmux-guard.py` 覆盖 `annibale_usbmux_peer_is_trusted()` 全状态矩阵、`in_pcblookup_hash` 参数顺序与字节序校验、`ANNFAST1` 与 `xnuloader` 字节一致性，以及 `MiniFramebufferSnapshot.inc` 锁与内存边界检查。
- **用户态宿主测试**：`hackios-xnu-userland/tools/tests/test-annibale-remoted.py` 在 ASan+UBSan 下经真实 `socketpair` 验证全部 8 个 opcode、`<4sHHII`/`<4sHHiI` 对齐、IEEE CRC-32 与 `K90M_PUSH_APPEND` 分片、ACK 先于重启顺序、`com.annibale.remoted.plist` 零常驻约束，以及真实 iPhoneOS `arm64e` 编译链接。
- **Wave 34 K90 真机双启验收（2026-12-28）**：
  - **Fastboot 常规态（Boot 1）**：空闲期 `ps` 不含 `annibale-remoted`；`kern.annibale.fb_snapshot` 61 ms 返回 `1206x2622` `BGRA`（`12,753,408 B`），`kern.annibale.live_log` 22 ms 返回 `262,144 B`；本机直连 `127.0.0.1:29090` 被立即重置（`ECONNRESET`，`errno=54`），空闲 3.5 秒后退出至零常驻。
  - **原生 USB 实机态 — 命令、安全门禁与截屏（Boot 2，`usb_handoff=device-hs`）**：macOS `/var/run/usbmuxd` 枚举 `ProductID=0x12a8`，`usbmux.discover()` 读出 `board=annibale, osversion=23G90, protocol=1, screen=1206 2622 4864 bgra, annibale_usb=1`；`rsh.py` 经 `usbmux` 在 `59 ms` 完成 184 B 6 行命令（`rc=0`）；本机用户态直连 `127.0.0.1:29090` 在原生 USB 活跃时仍立即 `ECONNRESET`；`shotraw.py capture` `zlib` 截屏耗时 `0.35 s`。
  - **原生 USB 实机态 — 文件传输与退回引导器（Boot 2）**：`push-tree.py`（`2.9 MB/s`）与 `fetch.py`（`262,144 B`）往返 SHA-256 一致；`recover-loader.py` 经 `RETURN_LOADER` 在 `23.60 s` 内无人工干预退回 `xnuloader idle`；全轮零 panic、零 GPU 报错。
- **Wave 34B K90 复验（2026-12-28，补齐 `ThrottleInterval=0`、防挂起回退与实时 Swift 验证）**：连续两轮 `3.5 s` 全断开空闲后重连，`annibale-remoted` 由 `pid 292 -> 296 -> 299` 分别在 `0.114 s` 与 `0.085 s` 内即时拉起（零 10 秒节流停顿、零 `fastboot -s xnuloader` 挂起）；`K90Remote` Swift `UsbmuxTransport` + `Scanout` 在 `0.302 s` 内通过 `/var/run/usbmuxd` 完成实机截屏与 `2,611,457 B` PNG 渲染；`recover-loader.py` 经 `usbmux` `RETURN_LOADER` 在 `26.97 s` 退回 `xnuloader idle`（三项硬校验通过）。
