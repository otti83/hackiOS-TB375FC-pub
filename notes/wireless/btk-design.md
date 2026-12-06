# btk: persistent Bluetooth kernel side for iPadOS 17.7.11 (draft)

Status 2026-12-05: **draft. Not built, not run.** Needs an external review before any device run (kernel code on the
boot path, CONNSYS writes). Plan this implements: `notes/wireless/bluetoothd-17-bridge.md` §4.1 (and `bt-design.md` §10).
Everything marked UNVERIFIED below is a guess until the first run's log says otherwise.

| File | Lines | Licence | From |
|---|---|---|---|
| `Mt6897BtDrv.cpp` | 1149 | GPL-2.0-only | `package/Mt6897BtProbe.cpp` v111b (register/ring/WMT code kept), new bridge + worker |
| `HakiosBtTransport.c` | 740 | APSL-2.0 | QcaBluetooth `src/qbt_transport.c` (modifications listed in its header) |
| `HakiosBluetooth.cpp` | 140 | MIT origin | xnu-kernel-mtk-helio `HakiosBluetooth.cpp` + HakiosWLAN.cpp late registration |
| `hakios_bt.h` | 53 | own | glue (was `qbt_transport.h`) |
| `wire-btk.py` | 109 | own | `rep()` edits: `Mt6897ConnsysProbe.cpp` hook + build script (tested on copies, applies cleanly) |
| `tools/kpi-check.sh` | | own | `llvm-nm` symbol check against our `kernel.macho` |

## 1. Shape

```
bluetoothd (mobile) --kern_control com.apple.uart.sk.bluetooth (setsockopt spec 1024/63/63, getsockopt UUID)
          \--os_channel (kpipe) -- sync_tx --> TX FIFO 8 KiB --+                       +--> H2C ring 16304 B --> BGF MCU
                                   sync_rx <-- RX FIFO 8 KiB <-+  worker thread        |    + doorbell 0x1803f00c=3
                                                               |  host H4 assembler    |
                                                               |  vendor filter -------+
                                                               |  C2H reassembler <-------- C2H ring (polled 1-4 ms)
                                                               +- up-queue 32 KiB <- event filter
IOService "bluetooth" (platform child): local-mac-address [, transport-encoding 3]
```

- Bring-up runs once on the CONNSYS thread (`mt6897_bt_drv_start`), same chain and values as the v111b probe: ADD → RING →
  PWR → ROM → OWN → IRQ → WMT (antenna, **function on**, UTC, screen, calibration) → HCI_Reset → Read_Local_Version →
  Read_BD_ADDR. 60 s bound on the bring-up only. No OFF, no PDN, no fw own (0088 / 0190).
- Then one worker thread owns ring + CONN/BGF registers + all bridge state. Poll: 1 ms while anything moved in the last 100 ms
  or something is queued, else `hbtd-poll` (default 4 ms); the transport's `wake` (bluetoothd wrote) cuts the nap short.
  SW IRQ status every `hbtd-irq` ms (default 20) exactly as the probe (WAKEUP_BT on/off around it).
- After bring-up `hbt_transport_power_result(true, 0)` registers the control (unless EARLY did) and opens I/O.
- A firmware assert / dead bus = fatal: no more doorbells, the client gets EIO. No recovery in this version.

## 2. Vendor filter (bridge-17 §2.4)

Host → controller (commands only; ACL/SCO/ISO pass unchanged):

| Command | Action |
|---|---|
| any OGF 0x3f except 0xFC01 | **never sent to the chip.** Local Command Complete, status 0, data: `FD48` 1 B, `FCE2` 16 B if sub 0x15/0x36, `FD1B` 64 B (first 0x51), else 0 B (16.5 MT6631 table). Each distinct opcode logged once |
| 0xFC01 (plen 6) | sent as MediaTek **0xFC1A** with the same 6 bytes; answer rewritten to `CC FC01 status 0` (real status logged); no answer in 2 s → local `CC FC01 0` |
| 0x0c03 HCI_Reset | forwarded; on `CC status 0` and a known FC01 address: Reset completion **held**, 0xFC1A re-sent, its answer swallowed, then the held completion is released (or after 500 ms) |
| 0x0c5b | forwarded; a refusal (CC or CS, status ≠ 0) becomes `CC 0c5b 0` (16.5) |
| 0x1002 | forwarded; octets 24-28 logged once; OR-ed as 16.5 only with `hbtd` bit LECMD |

Controller → host: event 0xE4 (WMT) and 0xFF dropped (first 8 logged); completions for OGF-0x3f opcodes we did not send
dropped; Hardware Error forwarded and logged; everything else forwarded whole. Logged: first 64 host opcodes (opcode + plen,
"controller" / "answered locally" / "translated"), first 16 non-command events (code + length), a 30 s `K-btd carried:` line.
Never logged: addresses, parameters, payloads (exceptions: the FCE2 sub byte, Supported-Commands octets 24-28).

## 3. KPI check (done 2026-12-05, read-only)

`tools/kpi-check.sh` (`llvm-nm --defined-only` on `/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/kernel/kernel.macho`,
50,920 symbols): **all present** — `kern_nexus_controller_{create,register_provider,deregister_provider,alloc_provider_instance,
free_provider_instance,bind_provider_instance,destroy}`, `kern_nexus_get_default_domain_provider`, `kern_nexus_attr_{create,set,destroy}`,
`kern_nexus_get_pbufpool`, `kern_pbufpool_{create,destroy,alloc_nosleep,free}`, `kern_channel_{get_next_slot,slot_get_packet,
advance_slot,reclaim,notify,slot_attach_packet}`, `kern_packet_{get_next_buflet,get_data_length,finalize,clear_flow_uuid}`,
`kern_buflet_{get_data_offset,get_data_limit,get_data_address,set_data_offset,set_data_length}`, `ctl_register`, `ctl_deregister`,
`lck_mtx_*`, `lck_grp_startup_init`, `lck_mtx_startup_init`, `msleep`, `wakeup`, `proc_pid`, `proc_selfname`, `current_proc`,
`uuid_*`, `mbuf_freem`, `sysctl__kern_children`, `sysctl_handle_string`, `IOLockSleepDeadline`, `IOLockWakeup`,
`clock_interval_to_deadline`, `kernel_thread_start`, `ml_io_map`, `ml_phys_read_word`, `OSMetaClass::preModLoad/postModLoad`,
`g_kernel_kmod_info`, `OSData::withBytes`, `hakios_wifi_nvram(_len)`.
Prototypes in the build tree's `EXPORT_HDRS/bsd/skywalk/os_nexus.h` (xnu feed `xnu-b7545ced`) match qbt's calls
(`register_provider(ncd, dom, name, init, len, attr, uuid*)`, `alloc_provider_instance(ncd, prov, ctx, release, uuid*, init)`,
`bind_provider_instance(ncd, uuid, port*, pid, exec_uuid, key, key_len, flags)`, `kern_pbufpool_create(init, pool*, meminfo*)`).
The BSD compile record defines `KERNEL KERNEL_PRIVATE XNU_KERNEL_PRIVATE PRIVATE BSD_KERNEL_PRIVATE`, which those headers need.
No `com.apple.uart.sk.*` control exists in the kernel today (strings). **Compile itself not tried** (no build in this task).

## 4. Integration

- `wire-btk.py <package> <scripts>`: tested on copies (removed afterwards); all 11 anchors found once; result parses.
- Copy `Mt6897BtDrv.cpp HakiosBtTransport.c HakiosBluetooth.cpp hakios_bt.h` next to `Mt6897BtProbe.cpp` (package/ and kit),
  as the probe was. Kernel check: `grep -a -c 'K-btd' kernel.macho`, `strings | grep uart.sk.bluetooth`.
- `Mt6897ConnsysProbe.cpp`: `hbtd` bit 0x1 → `mt6897_bt_drv_early()` at late-probe time (address + service, no hardware),
  `mask &= ~0x2000` (probe never with the driver), BT-only S2 radio when WF is off, and after the hwlan block in `cs_thread`
  `mt6897_bt_drv_start(gNext)` under the probe's conditions (`btOnly` after clean CI, `afterWf` after clean ROM).
- Boot-args: Wi-Fi + BT: existing `hwlan=…` + `hbtd=1`. BT-only: `hbtd=1` alone (connsys chain 0x03ff). 6 more characters.
  Options: `0x10` EARLY, `0x20` SELF, `0x40` TRACE, `0x4` LECMD, `0x8` CADDR, `0x80` TENC; `hbtd-poll=`, `hbtd-irq=`.
- Optional private address: `/root/stage2/private/bt-addr.bin` (6 raw bytes MSB first, or `AA:BB:…` text) → `HakiosBtAddr.c`.

## 5. BD address (proposal)

nvdata is not readable in-kernel. Order used (first that is a valid unicast address; never logged anywhere):
1. private `bt-addr.bin` (e.g. copied once from Android `persist`/nvdata `APCFG/APRDEB/BT_Addr` by hand) — the real identity;
2. **Wi-Fi MAC + 1** (last byte, no carry) from the already linked Wi-Fi calibration data (`hakios_wifi_nvram + 4`) — the
   16.5 MT6768 rule; stable per device and available at late-probe time, so `local-mac-address` exists before bluetoothd;
3. the controller's own `Read_BD_ADDR` (v111b: "set", origin unknown — efuse default or left by Android) — only known after
   bring-up (~45 s), so bluetoothd may already have self-generated one. `hbtd` bit CADDR makes it the only source.
Byte order: registry MSB first (as Wi-Fi's IOMACAddress and 16.5); HCI value reversed when read from the controller.
UNVERIFIED that bluetoothd 17 reads `local-mac-address` in that order (16.5 did and paired).

## 6. Unverified (all of it until the first run; the important ones)

1. Compiles at all (C file with the BSD record + skywalk headers; late C++ object; `LCK_*_DECLARE` / `SYSCTL_*` linker sets
   inside our force-loaded archive — QcaBluetooth did the same with a BSD record on 27).
2. bluetoothd 17.7.11 really opens UART.SK here (VM mode, H4BC default) and finds the control; what it does if the control is
   not registered yet when it starts (default: registered after bring-up, ~45 s into boot; EARLY registers at late probe and
   answers EAGAIN until then — bluetoothd's handling of EAGAIN on `os_channel_sync` is unknown).
3. Late class registration at late-probe time (HakiosWLAN registers at ~40 s; Tb375fcBattery's timing is the precedent).
4. 0xFC1A semantics on MT6897 firmware (`btmtk_set_bdaddr`: Linux uses it on MT79xx; this firmware is soc7_0 BGF), its answer
   form (CC vs CS), and whether HCI_Reset keeps the address (re-apply handles both).
5. The VSC reply lengths 17.7.11 needs (16.5 table); unknown opcodes answered with 0 data bytes may still stall a parser.
6. Whether MT6897 refuses 0x0c5b and whether its Supported-Commands bitmap has the LE bits bluetoothd gates on (logged first).
7. Wi-Fi + BT concurrency: the ADD SIP sequence (conninfra_wakeup, a_die_cfg, spi_master_cfg, low_power_setting) now runs
   while the **Wi-Fi driver's poll thread is live** (v111b ran it after the one-shot Wi-Fi probe). BT-only first is safer.
8. SW IRQ polling forever (WAKEUP_BT every 20 ms) while Wi-Fi uses `INFRA_WAKEUP_WF`; a transient conninfra-wake failure is
   fatal (probe semantics).
9. Polling latency (1-4 ms) good enough for HCI init; A2DP / HID will want SPI 614.
10. Byte order of `local-mac-address` and the 0xFC01 payload (see §5).

## 7. First run: what to look for (300 s, unattended, BT-only `hbtd=1` first)

Kernel log (`grep -a K-bt pmsg.bin`, in order):
1. `K-btreg class registered`, `K-btd BD address from Wi-Fi + 1 published`, `K-btreg service "bluetooth" registered`.
2. `K-cs bluetooth driver (hbtd, BT-only)`, the probe-identical bring-up lines, `K-btd WMT function on: status 0`,
   `K-btd HCI version 14 rev 1313 …`, `K-btd controller BD_ADDR … usable`, `K-btsk ctl_register com.apple.uart.sk.bluetooth error=0`,
   `K-btsk power result enabled=1 error=0 boot=0`, `K-btd bridge running`.
3. **bluetoothd connects:** `K-btsk connect unit=… pid=… by bluetoothd`, `K-btsk channel spec buf=1024 slots=63/63 … error=0`,
   `K-btsk TIOCSETA … speed=2400000/2400000 accepted`.
4. **Host opcodes:** `K-btd host cmd fc01 plen 6 -> translated to fc1a (address not logged)`, then
   `K-btd fc01 -> fc1a answered: complete status 0` (any status: the real one), then `host cmd 0c03 plen 0 -> controller`,
   `address re-applied after HCI_Reset: fc1a status 0` (our held Reset answer released), then 1001, 1002 (+ the octets line),
   1009, 1003, 1004 (?), 2003, 0c01, 0c63, 2001, 0c56, 0c6d, 2060/2002, 202f, 201c, 200f, 1005, … (bridge-17 §2.3 order).
5. `K-btd VSC xxxx … answered locally` lines = the 17.7.11 VSC catalogue actually sent (feed the table).
6. `K-btd carried:` every 30 s: host cmds rising, events up ≈ cmds, no `up drops`, `timeouts 0`, `client yes`.
hk-oslogd (`com.apple.bluetooth`): "HCI Transport is set to H4BC", "running inside a Virtual Machine, so using default chip
initialization", no "HCI initialization failed", no "VSC stall detected", no restart loop (reason 3602).

Fails and their meaning:

| Seen | Meaning / next |
|---|---|
| no `K-btsk connect` | bluetoothd did not reach the control: started earlier and gave up (try EARLY `hbtd=17`), or a non-VM path / name mismatch (oslog) |
| connect but no `channel spec` | getsockopt/setsockopt numbers differ on 17 (compare bridge-17 §1.2) |
| channel ok, no `host cmd` | kpipe sync not reaching us (kicks counters in the disconnect line), or bluetoothd waits on something else |
| `fc01` then nothing after the answer | FC01 answer form; try the plain local `CC FC01 0` (drop translation) |
| `0c03` answered, chain stops at a VSC | missing reply length: add to `vsc_reply_len` |
| chain stops at an LE command | Supported-Commands gap: run with LECMD (`hbtd=5`) |
| `vendor event e4/ff` repeatedly | firmware chatter (logs, coredump notices): harmless if the chain goes on |
| `FATAL` | firmware assert / bus: log the pc line; no recovery |

## 8. Risks

1. **Kernel-side (high):** a bug in the worker or the transport (locks around `kern_channel_notify`, slot handling) panics the
   tablet at boot → the 300 s self-ending run still applies; nothing is persistent. QcaBluetooth's transport ran on 27, not 17.
2. CONNSYS: BT bring-up is the proven probe chain; what is new is that it stays up (WAKEUP_BT toggles for the whole boot) and,
   in the Wi-Fi-first mode, runs next to the live Wi-Fi driver (§6.7).
3. Wrong VSC answers make bluetoothd restart every ~17 s (16.5 pattern); harmless for the device, noisy log.
4. Address: Wi-Fi + 1 is a made-up identity (as 16.5); devices paired under Android will not recognise it. The private file fixes that.
5. Polling cost: ~1 ms naps only while traffic flows; idle 4 ms + 50 Hz SW IRQ checks. Battery cost not measured.
6. io_submap: +80 KiB permanently (ring 32 KiB + ≤12 pages), the same as the probe; probe and driver never in one boot.
7. bluetoothd off / restart: the controller stays on; a new client starts from a clean bridge state (`new_session`), and
   bluetoothd's own HCI_Reset resets the controller side. Not exercised.

## 9. Review focus (reviewer)

`HakiosBtTransport.c` lock/busy handling (unchanged from qbt except register split and session counter); the worker's
host/TX/held-Reset state machine (`host_pump`, `tx_pump`, `bridge_packet`, `bridge_timers`, `new_session`); no OGF-0x3f path to
the chip (only `host_frame`'s FC01 branch and `make_fc1a` build a vendor frame, both 0xFC1A); `wire-btk.py` connsys conditions (BT-only
mask 0x03ff; `mask &= ~0x2000`).
