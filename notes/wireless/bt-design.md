# MT6897 Bluetooth bring-up probe (`hbt=<mask>`, draft)

Status: draft for review (reviewer first). Not built, not run. Code: `Mt6897BtProbe.cpp` (same folder).
Goal: from XNU, with CONNSYS already powered by `Mt6897ConnsysProbe.cpp`, take the BT subsystem (BGF) through power-on,
mask ROM, BEIF rings and driver own, then get the firmware to answer: WMT function on, HCI Reset, Read_Local_Version,
Read_BD_ADDR. Polled, no IRQ, no bluetoothd. The run ends by itself (the kernel's 300 s reboot to Android).

Source abbreviations:
- `0086` / `0088` / `0190` = buntOS `kernel/tb375fc/patches/0086-Bluetooth-btmtkbeif-...patch` (btmtkbeif.c), `0088-...keep-the-MCU-running...`, `0190-...keep-the-MCU-awake...`
- `0057` = buntOS mtk-connsys.c (`mtk_connsys_first_power_on`, `mtk_connsys_add_radio`, `mtk_connsys_power_off`); `0085` = DT binding
- `chk` = buntOS `docs/tb375fc/bringup-checklist.md` §9.2 (lines 1151-1263)
- `ven` = `third_party/ufs-compare/tb375fc-linux/drivers/misc/mediatek/connectivity/bt/mt66xx/include/btif/platform_mt6897.h` (`bgfsys_power_on` l.1052, `bgfsys_power_off` l.1320)
- `coda` = same tree `conninfra/platform/mt6897/include/CODA/conn_cfg.h`

## 1. Facts this rests on

| Fact | Source |
|---|---|
| buntOS ran exactly this sequence on this tablet: `WMT function on: status 0`, calibration status 0, scan finds devices, also with Wi-Fi connected | chk 9.2 results (2026-11-04/05) |
| Windows: bgf `0x18800000+0x21000`, conn `0x18000000+0x80000`; SW IRQ SPI 614, bus-hang SPI 891 (unused here) | 0085 example, survey §3.4 |
| BGF power-on order: CPU reset held, `BGF_PWR_CTL` = key `0x4254` + bit 7, iso poll `0x18060a10[19:18]==01`, `BT_FUNC_EN`, OFF ack bit 24 then bit 0, conn2bt then bt2conn sleep protection (RX first), 400 us, BGF version `0x02080000` | 0086 `btmtkbeif_mcu_power_on`; identical in ven (ven also accepts `0x02060000`) |
| ROM done = BGF `SW_DBG_CTL` (`0x1880016c`) == `0x1d1e`, 100 x 5 ms, conninfra version re-read each poll | 0086, ven |
| Ring: EMI+0xBA0000, 32 KiB, host sets up key `0x55665566`, version 0, ctrl/H2C/C2H; buffers 16304 B each; guards `0xdeadbeef`; firmware only writes `FW_CTRL.TX_PUSH` / `.RX_POP`; ring written before **and** after the MCU starts | 0086 `btmtkbeif_ring_reset`, `btmtkbeif_open`; chk "ring of 16304 bytes each way" |
| Doorbell: write 3 to `0x1803f00c` after the push; no conninfra wake around it | 0086 `btmtkbeif_ring_write` |
| SW IRQ status `0x1803f010`: bits 0 fw-log, 1 subsys reset (assert), 2 chip reset, 3 FW2AP; `0xdeadfeed` = bus dead; ack via `0x1803f014`; read under `WAKEUP_BT` | 0086 `btmtkbeif_sw_irq`, ven |
| Driver own: `0x18060030` CLR_FW_OWN (bit 1), until OWNER_SYNC (bit 2) == 0, 2 s; fw own never used (does not come back) | 0086, 0190 |
| WMT = HCI 0xFC6F, `{dir 1, op, dlen+1 (le16), flag, data}`; answered by event 0xE4 only; status = the flag byte | 0086 `btmtkbeif_wmt_sync` |
| Setup: antenna 0x55 `{0,0}` (warn), FUNC_CTRL 0x06 `{1}` (10 s, must be 0), MISC 0xf0 flag 2 UTC (8 B) and flag 3 blank `{1}` (warn), RF_CAL 0x14 flag 3 (log) | 0086 `btmtkbeif_setup` |
| Never power BGF off while Wi-Fi holds CONNSYS: the next power-on fails at the OFF power ack until every radio is off | 0088, chk 9.2 table |
| Second radio = SIP `conninfra_wakeup`(18), `a_die_cfg`(13, curr, next), `subsys_status_update`(24, 1, radio), `spi_master_cfg`(12, curr, next), `low_power_setting`(17, curr, next), `conninfra_sleep`(19); BT = radio 0 (bit 0x1), Wi-Fi = radio 3 (bit 0x8) | 0057 `mtk_connsys_add_radio`, enum `mtk_connsys_radio` |
| Either radio can go first after stages 1-2; buntOS saw `radios 0x9` both ways | chk 9.1 / 9.2 §5 |
| BT needs no NVRAM; the MCU has no storage: the BD address must come from the host (`HCI_QUIRK_USE_BDADDR_PROPERTY`), unset = all zero | 0086 probe, chk 9.2 §4 |
| `EMI_CTL_BT` is `0x18011118` (coda: `CONN_CFG_BASE 0x18011000 + 0x118`); the `+0x418` in ven's BT header is a different base and not used | coda l.36/601 |
| v104 read: `bt_ptr` (EMI+0xb48024) = `0x00009218`, BEIF key `0x55665566` (left by Android) | logs/stage2b-v104-run1 |

## 2. Hook: what BT needs from `Mt6897ConnsysProbe`

BT needs the shared stages only: S0, P1 (+P1v), PAD, PD, S1, S2, P2, CI (`hcs` 0x001-0x200). It does **not** need WF (0x400),
ROM (0x800) or the Wi-Fi firmware (0x1000). Two supported orders in one boot:

| Mode | `hcs` | S2 radio mask (`next`, radio) | BT's ADD step |
|---|---|---|---|
| BT-only | 0x23ff (`9215`) = 0x3ff + 0x2000, **0x400 clear** | `next = 0x1`, radio 0 (BT is S2's radio, 0057 first power-on) | nothing to add |
| Wi-Fi first, then BT | 0x3fff (`16383`) = 0x1fff + 0x2000 | `next = 0x8`, radio 3 (as today) | add BT: curr 0x8 -> next 0x9 |

Not supported: BT first, then Wi-Fi in the same boot (Wi-Fi would need its own add-radio SIP; later).

### 2.1 Exact `Mt6897ConnsysProbe.cpp` changes (working-directory copy, then into `package/`)

1. Header comment, after the `0x1000 FW` line:
   ```
   //   bit 0x2000 BT   after CI (BT-only, when 0x400 is clear) or after the Wi-Fi stages: Mt6897BtProbe.cpp (hbt=<mask>)
   ```
2. Declarations (next to `mt6897_wifi_fw_start`):
   ```cpp
   extern "C" bool mt6897_bt_start(unsigned radios);   // Mt6897BtProbe.cpp: radios = connsys radio mask already on
   ```
3. Radio mask (replace the `kRadioWifi` line):
   ```cpp
   constexpr uint64_t kRadioWifi = 3, kNextWifi = 1u << 3, kRadioBt = 0, kNextBt = 1u << 0;   // 0057 enum mtk_connsys_radio
   uint64_t gRadio = kRadioWifi, gNext = kNextWifi;   // BT-only boots: BT is the radio of the S2 sequence (set in mt6897_connsys_probe)
   ```
   (`gRadio`/`gNext` go after the `// ---- state` line, the constants stay where they are.)
4. `step_sip_rest()`: in `ops[]` replace `kNextWifi` by `gNext` (3 times) and `kRadioWifi` by `gRadio` (once). `ops` stays a local
   `const Op ops[]`, initialised at run time.
5. `cs_thread()`: after the `// v108: hcs bit 0x1000 ...` block, before the `K-cs result` line:
   ```cpp
   // v111: hcs bit 0x2000 runs the BT probe (Mt6897BtProbe.cpp, hbt=<mask>) on the same thread: BT-only after a clean CI step
   // (WF bit clear, S2 ran for BT), or after a clean ROM step (Wi-Fi first; the Wi-Fi firmware stage result does not matter).
   const bool btOnly = gNext == kNextBt && mt6897_cs_stats[0] == 0x200, afterWf = gNext == kNextWifi && mt6897_cs_stats[0] == 0x800;
   if ((gMask & 0x2000) && !gDry && mt6897_cs_stats[1] == 0 && (btOnly || afterWf)) {
       IOLog("K-cs bluetooth stage (hcs 0x2000, %s)\n", btOnly ? "BT-only" : "after Wi-Fi");
       IOLog("K-cs bluetooth stage %s\n", mt6897_bt_start((unsigned)gNext) ? "ok" : "FAILED");
   }
   ```
6. `mt6897_connsys_probe()`, after `gDry = mask & 0x8000;`:
   ```cpp
   if ((mask & 0x2000) && !(mask & 0x400)) {gRadio = kRadioBt; gNext = kNextBt;}   // v111: BT-only: S2 powers the BT radio
   IOLog("K-cs radio for S2: %llu (next %#llx)\n", (unsigned long long)gRadio, (unsigned long long)gNext);
   ```
   (CI keeps using `INFRA_WAKEUP_WF` 0x180601a4 for its version read in both modes; it is only a conninfra wake request and is
   released at the end of the chain. The BT probe uses its own `WAKEUP_BT` 0x180601a8.)

### 2.2 `LegacyDisplayProbe.cpp`

No change. The BT probe runs on the connsys thread (`mt6897_connsys_probe()` is already called after `tb375fc_basics_probe()`).
A separate call from `native_legacy_display_late_probe()` would race the connsys thread.

### 2.3 Build script (`scripts/build-tb375fc-legacy-display.py`, current state after v110 wiring)

Same pattern as `wire108b.py` (`rep()` asserts each anchor exists once):
```python
rep("wififw_src = KIT / 'Mt6897WifiFw.cpp'", "btprobe_src = KIT / 'Mt6897BtProbe.cpp'   # v111: BT bring-up probe (hbt=<mask>)\nwififw_src = KIT / 'Mt6897WifiFw.cpp'")
rep("wififw_obj = compile_object(wififw_src, cxx)\n", "wififw_obj = compile_object(wififw_src, cxx)\nbtprobe_obj = compile_object(btprobe_src, cxx)\n")
rep("connsys_obj, wififw_obj, nvram_obj,", "connsys_obj, wififw_obj, btprobe_obj, nvram_obj,")
rep("connsys_src, wififw_src, wpa_src,", "connsys_src, wififw_src, btprobe_src, wpa_src,")
```
The resulting object list line (line 443 today) reads `... basics_obj, connsys_obj, wififw_obj, btprobe_obj, nvram_obj, cred_obj, wpa_obj, ...`.
Copy step in the all-script: `cp $S/Mt6897BtProbe.cpp $R/package/` next to the connsys copy. Kernel check: `grep -a -c 'K-bt' .../kernel.macho`.
Payload: the v108 sed becomes `s/hch=1 hsa=1 hbd=12/hcs=$HCS hwf=$HWF hbt=$HBT/g` (BT-only: drop `hwf`). Watch the boot-arg
length (v107 already dropped `hch`/`hsa` for room): `hbt=2047` adds 9 characters.

Suggested runs (each chain stops at its first failure, so the full mask is safe as a first run):
1. BT-only: `hcs=9215 hbt=2047`.
2. Wi-Fi then BT: `hcs=16383 hwf=<v110 value> hbt=2047`.
Dry check of the BT side alone: `hbt=0x8007` (32775) with a real `hcs` (R0, would-SIP ADD, ring map + would-write header).

## 3. Bit layout (`hbt=<mask>`)

| Bit | Name | What | Writes | Risk |
|---|---|---|---|---|
| 0x001 | R0 | EMI BT version pointer + both string candidates, BEIF header as left by Android (ml_phys_read_word); AO host-CSR words: WAKEUP_BT, PWR_STATES, BGF_LPCTL, BUS_TIMEOUT, MONFLG_ON_OUT, MCU_PC | none | low |
| 0x002 | ADD | Wi-Fi first: add-radio SIP sequence (curr 0x8, next 0x9, radio 0), stops on any a0 != 0 (after conninfra_sleep). BT-only: logs "nothing to add", ok | TF-A | med |
| 0x004 | RING | `ml_io_map(0x8d7a0000, 32 KiB)`, header + ctrl + zeroed buffers + guards, read back | EMI only | low |
| 0x008 | PWR | WAKEUP_BT + conninfra version/ready, pre-state dump, CPU reset, BGF_PWR_CTL, iso, FUNC_EN, acks, sleep protections, bus-timeout word, first BGF read (version) | CONN | HIGH |
| 0x010 | ROM | MCCR, delay chain, HCLK freeze, MONFLG conn-ready, IRQ_STAT/STAT2/CCIF4 clears, CPU run, DBG_SEL, ROM-done poll, SW IRQ reset, wake release, ring rewritten, fw string | CONN, BGF, EMI | HIGH |
| 0x020 | OWN | driver own (CLR_FW_OWN every 16 polls, 2 s), IRQ_STAT clear | CONN (AO) | med |
| 0x040 | IRQ | polled SW IRQ check (wake, bus timeout, sane status, ack, sleep), ring check; arms TX | CONN | med |
| 0x080 | WMT | antenna (warn), **function on** (status 0 required, 10 s), UTC + blank (warn), calibration result (log) | ring + doorbell | med |
| 0x100 | RST | HCI_Reset 0x0c03, CC status 0 | ring | low |
| 0x200 | VER | Read_Local_Version_Information (logged), Read_BD_ADDR (only zero/set; buffer wiped) | ring | low |
| 0x400 | OFF | teardown at the end: WMT function off (if on and not dead), no more doorbells, drain + ring check, SW IRQ ack, wake released; BGF stays on | ring, CONN | low |
| 0x800 | PDN | BGF power off (0086 `btmtkbeif_mcu_power_off`), **BT-only only**, refused when radios has 0x8; not in ALL | CONN | med |
| 0x8000 | DRY | writes / SIPs logged as "would"; chain stops before PWR | - | - |
| 0x10000 | ALL | sets 0x7ff (R0..OFF) | - | - |

Chain order: ADD -> RING -> PWR -> ROM -> OWN -> IRQ -> WMT -> RST -> VER; each needs the previous one set and successful.
RING is before PWR on purpose (0086: the MCU never runs without the header).

Stats `mt6897_bt_stats[16]`: [0] last bit, [1] failed bit, [2] BGF IP version, [3] SW_DBG_CTL at the end of the ROM poll,
[4] ROM polls, [5] LPCTL after own, [6] WMT function-on status, [7] calibration status, [8] HCI_Reset status,
[9] HCI version<<16|rev, [10] LMP version<<16|subversion, [11] manufacturer, [12] BD_ADDR 1 set / 0 zero / -1 unread,
[13] timeouts, [14] bytes to chip, [15] bytes from chip. One `K-bt result ...` line at the end, then `K-bt done`.

## 4. Message path (polled)

- TX: whole H:4 frame or nothing. Free space = `(fw RX_POP + 16304 - host TX_PUSH - 1) % 16304`, waited for 1 s at most
  (the firmware does not say when it made room). Bytes stored one by one (Device mapping: no unaligned access), `dsb sy`,
  host TX_PUSH, read back, `dsb sy`, doorbell `0x1803f00c = 3`.
- RX: the C2H ring is polled every 1 ms (EMI, no CONN access). FW TX_PUSH is range-checked before use; bytes go through an
  H:4 reassembler (types 2-5; anything else = stream broken = fatal). Host RX_POP written back after each chunk.
- SW IRQ status every 20 ms during a wait (wake, bus timeout, status sanity, ack, sleep). Bits 1/2 (assert / chip reset)
  or `0xdeadfeed` = fatal: nothing more is sent, the MCU pc is logged.
- Matching: WMT answers by event 0xE4 with dir 2 and the same op; HCI answers by Command Complete with the opcode, or a
  failing Command Status. Hardware Error event = fatal. Other events: code and length only (never the content: inquiry
  results etc. carry addresses), first 16.
- Bounds: every poll has a try count; TX 1 s; WMT 2 s (function on 10 s); HCI 2 s; whole probe 60 s deadline.

## 5. Guards

- CONN window only because the caller's CI step proved conninfra on in this boot (`gConnOk`). CONN-side configuration
  registers are touched only under `WAKEUP_BT` with conninfra version `0x02050400` and cfg-ready re-checked (0086 conn_wake);
  AO host-CSR words (0x18060xxx) and the doorbell without it, as 0086.
- BGF window (`gBgfOk`) only after: OFF acks B and S, both sleep protections released (acks 0), bus-timeout word clean
  (0 or `0x87xxxxxx`). Cleared again on a wrong BGF version, a ROM timeout, any bus-timeout word, and at PDN.
- ROM poll re-reads the conninfra version and the bus-timeout word every 5 ms before touching the BGF side.
- `mark()` (log + 10 ms) before: wake, top power on, first BGF read, CPU out of reset, function on.
- Mappings: ring 32 KiB + at most 12 register pages (conn 0x18000/01/03/11/23/3e/3f/60/71xxx, bgf 0x18800/12/20xxx);
  hard budget 80 KiB, refused beyond. Version pointer/string and the R0 header use `ml_phys_read_word` (no io_submap).
  The ring's 32 KiB is within the requested 64 KiB for the EMI mapping; with registers it is 76-80 KiB of the ~3.4 MiB left.
- Logs never contain the BD address; the Read_BD_ADDR buffer is wiped.

## 6. Teardown

- OFF: WMT function off, as buntOS shutdown; the MCU stays powered and with the driver (0088 park, 0190 no fw own). The
  ring stays mapped and as it is; nothing is sent after it.
- No BGF power off while Wi-Fi holds CONNSYS (0088). PDN exists for BT-only runs only and is not in ALL; even then the
  connsys domain, pads and rails stay on until the reboot (as every connsys probe today). The add-radio SIP is not undone.
- After a failure: OFF still runs if set (function off only if it was on and the transport is not dead), `WAKEUP_BT` is
  always released.

## 7. Reading the log (after `K-cs bluetooth stage`)

| Last line | Meaning / next |
|---|---|
| `K-bt ADD: conninfra_wakeup failed` | TF-A does not do op 18 on this tablet: try BT-only first |
| `mark about to WAKEUP_BT ...` then nothing | conninfra did not answer: CONN domain/rails (as chk 9.1 step 3) |
| `poll BGF top isolation TIMEOUT` | `0x18060a10` |
| `poll power ack TIMEOUT: 18000424 = 00000000` | as 0088: BGF was powered off earlier with CONNSYS held, or not powered at all |
| `mark about to first read of the BGF side` then nothing | bus: protections/power were not what they said |
| `PWR BGF IP version` != 02080000 | other BGF revision (ven also accepts 02060000) |
| `ROM NOT done ... pc` | LK did not load `connsys_bt`, or the EMI remap (S2 op 70) is wrong |
| `candidate N EMI+...: "t-neptune-main-soc7_0-..."` | firmware release string; compare with Android `vendor.connsys.bt_fw_ver` |
| `OWN: no driver own` | MCU not running |
| `WMT antenna timed out` then `ring ... to chip N/M` | N == M: firmware read our frame but did not answer; N != M: doorbell / firmware |
| `WMT function on: status 0` | the key result: ring, doorbell and firmware all work |
| `HCI version ... manufacturer 70` | HCI path proven; then `BD_ADDR: ... all zero` is expected (no address set yet) |

## 8. Risks

1. **BGF left on by Android** (warm reboot): PWR re-runs the sequence on a live BGF (CPU reset first, as ven). Unknown
   whether a BGF powered by Android and never powered off behaves like the 0088 case; R0 + the PWR pre-state line show it.
2. **Add-radio SIP on this TF-A**: ops 18/19 never ran from XNU; S0/op 14 return -1 here. A non-zero stops ADD (safe).
3. **Calibration with Wi-Fi off** (BT-only): the vendor says the first BT power-on with Wi-Fi off often fails calibration;
   function on may still return 0 (buntOS did). Log only.
4. **Wi-Fi firmware state** in the Wi-Fi-first mode: WFDMA is off after its DOWN, its firmware keeps running; BT shares the
   A-die (PTA). Not expected to matter (buntOS ran both), but the Wi-Fi stage may have left conninfra asleep: BT wakes it itself.
5. **Device-memory ring**: buntOS uses ioremap (Device) too; byte stores are aligned by definition. A Normal-NC mapping
   (`ml_io_map_wcomb`) would be faster but needs more barrier thought; not needed at these rates.
6. **Doorbell without wake**: as 0086. If the firmware never sees it, the antenna WMT times out with N != M.
7. **Bus hang**: no software recovery; the mark lines localise it, the 300 s reboot (and TOPRGU) ends the run.
8. **io_submap**: 76-80 KiB more, permanently. Fine for now (~4.6 MiB used of 8 MiB), but each new probe adds up.
9. **Polling cost**: SW IRQ check every 20 ms toggles WAKEUP_BT; harmless for a probe, wrong for a driver (use the SPI).

## 9. Open questions

1. BT version pointer `0x9218`: offset from the EMI base (0086, then outside the window and not read) or from the window
   start (`0xb09218`)? The probe logs both candidates read-only, before power-on and after the ROM.
2. Does the firmware read the BEIF header at ROM time or at the first doorbell? (0086 writes it both before and after.)
3. Is the CONN-side 0x1803f00c doorbell really fine without `WAKEUP_BT` when conninfra is asleep (Wi-Fi-first mode, after
   the Wi-Fi stage released its wake)? 0086 relies on it; if WMT antenna times out with N != M, wrap it in conn_wake.
4. BT first, then Wi-Fi in one boot: needs an add-radio step in the Wi-Fi path; not designed.
5. ven's `CONN_INFRA_CFG_EMI_CTL_BT_EMI_REQ_BT` = CFG_START + 0x418 vs coda/0086 0x18011118: only used by PDN; we follow coda.
6. Antenna configuration: `BT_FW.cfg` on the Android vendor partition may have `bt_antswap` tags (chk 9.2 §6); we send the
   "no file" default as 0086.
7. BD address source for later: nvdata `APCFG/APRDEB/BT_Addr` or `persist.odm.bt.address` (read on Android, never logged).

## 10. What comes after (rough plan only)

The probe proves the transport. The bridge to iPadOS 17.7.11's `bluetoothd`, reusing the survey §4.2 sources:

1. **Kernel driver** (`Mt6897Bluetooth`, from this probe): keep the BEIF transport running after boot instead of a one-shot
   probe; real IRQs (SPI 614 SW IRQ, SPI 891 bus hang) through the AIC/GIC path we use elsewhere; a TX queue; the parked
   MCU state of 0088; no fw own (0190). BD address from a private local file / nvdata, set with the btmtk `set_bdaddr` vendor
   command (0xFC1A) before bluetoothd opens.
2. **UART.SK transport**: port QcaBluetooth `qbt_transport.c` (APSL-2.0): kern_control `com.apple.uart.sk.bluetooth` + Skywalk
   kernel pipe, backpressure and power requests; feed it H:4 from the BEIF rings instead of a UART. HakiOS MT6768
   `mtk_btsk.c` (MIT) is the smaller reference. Check the xnu-10063 kpipe API signatures first (survey §4.3 item 5).
3. **IORegistry**: an IOService named `bluetooth` (and `/arm-io/bluetooth` node) with `transport-encoding` 1, a baud
   property, `local-mac-address` (QcaBluetooth / `HakiosBluetooth.cpp`).
4. **BlueTool replacement**: QcaBluetooth `userland/BlueTool.c` (BSD-2-Clause-Patent) answering `com.apple.BlueTool` over XPC
   (power on/off -> a sysctl like `kern.qbt_power_on` -> WMT function on/off in the kernel); re-signed with the original
   identifier/entitlements and trusted via our trust-cache owner module (`board.toml [payload]`).
5. **bluetoothd 17.7.11 needs** (to be established on the 17.7.11 binaries, nothing known yet): H4BC transport name,
   controller-type-0 path, which Broadcom/Apple VSCs it sends at init and what it does with unknown ones (MT firmware will
   reject them: answer in the transport like MT6768's `bt_quirks`), the foreground/power gating, and arm64 (no PAC) patching
   instead of QcaBluetooth's arm64e patcher. Needs the 17.7.11 dyld cache extracted first.
6. Order: (a) this probe on device, (b) persistent kernel transport + kpipe with an HCI loopback test from userland,
   (c) IOService + BlueTool, (d) bluetoothd analysis and patches, (e) pairing/A2DP/HID.
