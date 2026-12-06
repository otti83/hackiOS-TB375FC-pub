# Touch (NT36532) reuse survey — 2026-12-01

Read-only. Nothing was written to the device. adb was used only for reads via `su` (`/proc/bus/input/devices`, `getevent -lp`, `/sys/bus/spi/devices`, `lsmod`, `/vendor/firmware`, `/proc/device-tree/chosen`).
The policy follows the order in docs/DRIVER_POLICY.md (same device -> same SoC -> other XNU -> Linux -> OSS).
Notation: [Confirmed] = backed by a file line, URL, or command output. [Presumed] = inference from the evidence.

---

## Conclusion (first)

- The touch IC is the **Novatek NT36532 (a cascaded TDDI)**. The bus is **SPI2 @ 0x11012000**. [Confirmed]
- **An XNU driver for the same IC already exists**: UniXNU's `ShengNovatekTouch` (NT36532/NT36532E, Apache-2.0) and `ShengHidInput` (IOHIDDevice digitizer, BSD-2-Clause-Patent, iPadOS 17.7.11 ABI). The chip ID and the memory map matched the TB375FC values byte for byte. [Confirmed]
- There are two differences.
  - Sheng's firmware is **THP (it sends the raw matrix and the host computes the contact points)**. The TB375FC's Lenovo firmware returns **coordinate reports (108 bytes of point data)** (the Android input device reports MT coordinates of 0..18400 x 0..29440).
  - Therefore `NvtTouchCore.c` (matrix processing) is not used, and a decoder for the point data (about 60 lines) is written as a thin custom part. [Confirmed + Presumed]
- There is **no XNU implementation anywhere** of the MT6897 SPI (`mediatek,mt6985-spi` = **IPM design**).
  - The closest is `loader/mtkspi.h` and `kernel/overlay/bsd/dev/mtk_tcm.c` of xnu-kernel-mtk-helio, the origin of our loader (MT6768, non-IPM, 32-byte FIFO, polling).
  - Adapting this for IPM is the thin custom part. [Confirmed]

---

## 1. Identifying the touch controller

### DT (DTBO fragment@43/45, spi2 of the base DTB)

| Item | Value | Evidence |
|---|---|---|
| Node | `novatek@0`, compatible `"novatek,NVT-ts-spi"`, reg 0 | TB375FC_dtbo.dts:808-811 [Confirmed] |
| Parent bus | target of fragment@43 = `spi2` (`spi2 = "/fragment@43:target:0"` in `__fixups__`) | fixups from TB375FC_dtbo.dts:1925 onward [Confirmed] |
| SPI2 controller | `spi2@11012000`, compatible `"mediatek,mt6985-spi"`, reg 0x11012000/0x100, GIC SPI 0xf4 (=244, level high), pad-select 0, tickdly <3 0> | TB375FC_dtb.dts:7903-7913 [Confirmed] |
| SPI2 clocks | `<topckgen 0x7d>` parent, `<topckgen 0x48>` sel (=CLK_TOP_SPI2_SEL 72), `<pericfg_ao 0xe>` (=CLK_PERAOP_SPI2_BCLK 14), clock-source mainpll | dtb.dts:7909-7911, topckgen=0x10000000 (dtb:1946-1950), pericfg_ao=0x11036000 (dtb:1986-1991), mt6897-clk.h:83,401 [Confirmed]. The gate bit positions are [Unverified] because the source of the MT6897 clock driver is not at hand |
| SPI max frequency | 0x927c00 = 9.6 MHz. No CPHA/CPOL specified -> mode 0 | dtbo.dts:812 [Confirmed]. Mode 0 also matches the comment on sheng's `nvt_bus` [Confirmed] |
| Linux mtk_chip_config | sample_sel 0, tick_delay 3 | tb375fc-linux nt36xxx.c:215-218 [Confirmed] |
| Reset GPIO | GPIO 60 (0x3c), active-high | dtbo.dts:813 [Confirmed]. pinctrl `reset1-active` = GPIO60 output-high (dtbo:903-909) |
| Interrupt GPIO | GPIO 9, flags 0x2001 | dtbo.dts:814 [Confirmed]. The Linux port requests it with IRQF_TRIGGER_FALLING (nt36xxx.c:3302) [Confirmed]. The meaning of the flags is [Presumed: the lower 1 = rising, overridden by the MTK wrapper] |
| EINT | GPIO9 is EINT 9 -> index 5 of instance 3 (`eint-n` 0x11fe0000). The EINT block as a whole is GIC SPI 0x135 (=309) | apirq@11ce0000 `mediatek,mt6983-eint` dtb.dts:5442-5450 (`0x9 0x3 0x5 0x1` in `mediatek,pins`) [Confirmed] |
| SPI2 pins | GPIO11/12/13/14 at function 1 (`nt36532_spi_cs_high`: pinmux 0xb01 0xc01 0xe01 0xd01). CS is GPIO12 (`cs_low` = 0xc00 output-low) | dtbo.dts:875-888 [Confirmed]. The CLK/MOSI/MISO assignment is [Unverified] (the MT6897 pin table is not at hand) |
| Other pinctrl | 1p8v_en GPIO63, bias_n_en GPIO186, bias_p_en GPIO187 (all panel power), GPIO184 | dtbo.dts:917-951 [Confirmed] |
| Power | `mt6368_vtp` (VTP LDO) regulator-boot-on + **regulator-always-on**. Changed to 2.8-3.3 V by the DTBO | dtb.dts:6308-6318, dtbo fragment@44 (dtbo:861-868, `mt6368_vtp = "/fragment@44:target:0"`) [Confirmed] |
| Pen | `novatek,pen-support`, `stylus-resol-double` | dtbo:815-816 [Confirmed] |
| Sensor dimensions for testing | X_Channel 0x12 (18), Y_Channel 0x24 (36) | dtbo:822-826 [Confirmed] |

### Information from the real Android device (read only)

- `ls /sys/bus/spi/devices` -> `spi2.0 spi:NVT-ts-spi NVT-ts` (bound to the driver), `spi1.0` is the fingerprint sensor (goodix). [Confirmed: command output]
- `getevent -lp` -> `NVTCapacitiveTouchScreen`: ABS_MT_SLOT 0..9, **ABS_MT_POSITION_X 0..18400, Y 0..29440**, TOUCH_MAJOR 0..255, PRESSURE 0..1. `touch-pen` has ABS_X/Y in the same range, PRESSURE 0..4095, TILT ±60. [Confirmed]
  - TOUCH_DEFAULT_MAX 1840x2944 and NVT_SUPER_RESOLUTION 10 in the Linux header match this range (nt36xxx.h:73-74,117). [Confirmed]
- `lsmod` -> `nt36532` (376832 bytes, vendor binary), `spi_mt65xx`, `panel_nt36532_dsi_vdo_{boe,tianma,tianma_paper}`, `sm5109` (bias), `sgm37604a` (backlight). [Confirmed]
- `/proc/device-tree/chosen/atag,videolfb` -> **`nt36532_dsi_vdo_144hz_boe_lcm_drv`**. The panel is **BOE**. [Confirmed]
- Firmware `/vendor/firmware/novatek_ts_fw_boe.bin` (also `_tm`, `novatek_ts_mp_{boe,tm}.bin`).
  - The same file is in third_party/lenovo/TB375FC_OrangeFox_device_tree/recovery/root/vendor/firmware/, 245760 bytes. [Confirmed]
  - The header has word0 = 0x200 (end) and byte 0x20 = 0x03 -> by the check in sheng's `nvt_fw_parse`, `cascade_2nd_header = 1` (cascade), with an ILM/DLM table + info section. [Confirmed: od output. The interpretation is inferred from sheng's parser rules]
- `/proc/nvt_fw_version` gives "FW info is broken! fw_ver=0x00" (dmesg). This is thought to be because the device is Dozing (screen off) and the IC is asleep [Presumed]. So the FW version has not been obtained.
- `/proc/bus/input/devices` is readable only by root.

### Touch coordinates and resolution

- Coordinate system: 0..18400 x 0..29440 = 10 times the panel's 1840x2944 (portrait). [Confirmed]
- A transform matching the display orientation on the iPadOS side (rotation of the GOP framebuffer) is needed. [Presumed]

---

## 2. Existing XNU touch drivers

| Implementation | IC / bus | How it is handed to iOS | License / commit | Value for TB375FC |
|---|---|---|---|---|
| **UniXNU ShengNovatekTouch** (`NvtProtocol.c/h`, `NvtTouchCore.c`) | **NT36532/NT36532E**, `nvt_bus` (xfer/delay abstraction) | Outputs contact points to `native_touch_*` | Apache-2.0 (SPDX in NvtProtocol.h, with a "no code copied" note). The revision pinned in components.toml is `3b44b1b7` | **Reuse first.** `nvt_identify` reads trim 0x1FB104 and checks `id[3..5]==32 65 03`. This is the same as the NT36532 row of the Linux trim table (nt36xxx_mem_map.h:398). event_buf 0x125800, boot_rdy 0x1FB50D, and the ILM/DLM/CRC registers match Linux's NT36532_memory_map (mem_map.h:236-243, values regenerated from the vendor .ko). Cascade support (tx_auto_copy 0x56), download to SRAM, and reset_state polling of 0xA0..0xAF [Confirmed: NvtProtocol.c/h on raw.githubusercontent] |
| **UniXNU ShengHidInput** (`NativeHidInput.cpp`) | — | Inherits from **IOHIDDevice**. Digitizer Touch Screen, 10 fingers, X/Y normalized to 0..32767. Read with the sequence lock of `native_touch_seq`, driven by the notification of `native_touch_set_sink` (not read from a timer). Enabled with `sheng-touch-hid=1` | BSD-2-Clause-Patent, revision `71a40e76`. os_abi is ipados-17.7.11-21H461 (UniXNU components.toml:145-163) | **Usable as is.** However the sheng-specific constants (axis 30480/20320, edge detection for a 3048x2032 panel) are changed for TB375FC. On arm64e a source API build is needed (iOS 17 arm64 keeps the original ABI) [Confirmed] |
| UniXNU-sheng `package/TouchProbe.cpp`, `TouchBoard.h` | Qualcomm GENI SPI + GCC/TLMM/SMMU | Stage switching is `sheng-touch=1..4`, a thread, and it defines `native_touch_*` | BSD-2-Clause-Patent, local clone `9a69dc2` | Use the structure (stages, diagnostic lines, sequence lock, sink) as a model. The Qcom parts are unusable [Confirmed] |
| UniXNU docs `sheng-novatek-touch.md`, `porting/input.md` | — | The procedure connecting the 3 above | UniXNU `d336e74` (WSL) | Use as the procedure document [Confirmed] |
| alioth (FocalTech FT5652, GENI SPI), asteroids, tb128fu (Himax HX83102E SPI) | Qcom | Via ShengHidInput | Each repository | Track record of the same HID path working on other devices (tb128fu has touch on the home screen) [Confirmed: UniXNU docs/devices] |
| **ruby** (MT6877, Goodix GT9916R) | **MTK, bit-banged SPI3**. The EINT14 HAL exists only on a development branch | HID down/up (confirmed on the real device at 0155) | lky005/ruby-ios-bringup | A working example of bit-banged SPI on MTK. The EINT driver (ruby_eint) has no on-device gate [Confirmed: docs/devices/ruby.md] |
| yunluo (MT6789) | NativeNovatekTouch with host tests only | — | woaphone/UniXNU-yunluo | No on-device record on MTK [Confirmed] |
| tb365fc (MT6835, Lenovo) | Himax/Novatek SPI. No XNU driver | — | LittleStar-OuO | Useful only as a way of investigating the DT [Confirmed] |
| **xnu-kernel-mtk-helio** (origin of our loader) `loader/mtkspi.h`, `loader/tcm.h`, `kernel/overlay/bsd/dev/mtk_tcm.c` | OmniVision TD4160 (TouchComm), **MT6768 SPI2 @0x11012000**, polling of the 32-byte FIFO, mode 3, bit-bang on failure | `/dev/hakios-touch` -> injected on the backboardd side (not IOHID) | APSL-2.0 (kernel) / MIT (loader), `fa0e15f` | **A model for MTK SPI register handling.** However it is a non-IPM design, so it does not fit MT6897 as is [Confirmed] |
| Hackios-mt6833-port `hakios.mt6833_touch.c` | "FT3518/Novatek on SPI4" | `/dev/hakios-touch` | APSL/MIT, `c24467f` | **Not used.** The register positions differ from Linux and helio (for example TX_DATA at 0x30). There is also no sign of verification [Confirmed: comparison of the file at :35-45 with mtkspi.h:30-35] |
| billyham07/UniXNU-tb375fc `cc4da0e` | — | — | BSD-2-Clause-Patent | Touch not started (README.md:21 "Display, touch, keys ... still need porting") [Confirmed] |
| merlinx (MT6768) | — | — | — | "No userland touch or HID provider is implemented" (docs/devices/merlinx-gytis283123.md:287) [Confirmed] |

Linux (reference material. No code is brought in):

- u0n0u/tb375fc-linux `a887fcc` (GPL-2.0, shallow clone)
  - `drivers/input/touchscreen/nt36xxx*.c` is for Lenovo's NT36532. Many comments record findings from disassembling the vendor .ko.
  - In README-tb375fc.md:90 touch is marked 🔧 (incomplete). According to nt36xxx.c:190-195, **the firmware download stops at reset_state 0x9F and has not succeeded**.
  - There is no record of it working, but the point data format (nt36xxx.c:1890-2040) and the mmap table are useful as values taken from the vendor .ko. [Confirmed]
- `drivers/spi/spi-mt65xx.c` has `mt6985_compat` = {must_tx, enhance_timing, dma_ext, no_need_unprepare, **ipm_design**} (:231-237). The differences under IPM are as follows. [Confirmed]
  - Set IPM_NONIDLE_MODE (bit19) in CMD.
  - The tick delay goes in CMD[24:22].
  - The packet length in CFG1 is 16 bits at [31:16] (up to 64 KiB).
  - CFG3_IPM (0x40) exists.
  - The FIFO is 32 bytes.

---

## 3. Parts specific to MT6897 that are needed

| Element | Existing implementation | Status |
|---|---|---|
| SPI controller (IPM) | **None** for XNU. The closest is helio's mtkspi.h / mtk_tcm.c (non-IPM, MT6768). Linux spi-mt65xx.c (GPL) is consulted only for register facts | Thin custom part: put the IPM differences (CMD bit19 and packet length) into helio's FIFO polling version, with mode 0 and tick_delay 3. [Presumed: about 150 lines] |
| 32-byte FIFO constraint | — | An NVT write is "a 1-byte offset + data". Split into 31 bytes at a time, the 245760-byte firmware takes about 8000 transfers. A read has +2 bytes (dummy), so 30 bytes at a time. The 108 bytes of point data become 4 reads within the EVENT_BUF page. [Presumed] DMA mode (dma_ext) is deferred |
| Clocks | SPI2_SEL (topckgen) and PERAOP_SPI2_BCLK (pericfg_ao 0x11036000). Whether LK has opened them is **unknown**. LK does not use SPI2 [Presumed] | In stage 0, do a read-only check. If they are closed, write once to the gate's CLR register (confirm the bit position from `/sys/kernel/debug/clk/clk_summary` while Android is running, or by obtaining the vendor's clk-mt6897 source) [Unverified] |
| Pins | GPIO11-14 at func1. CS is GPIO12. MODE register 0x10005000+0x300+(pin/8)*0x10, 4 bits/pin (the common MTK layout) | [Presumed]. Read the current values in stage 0 |
| Interrupt | There is **no** XNU driver for EINT9 (mt6983-eint instance 3 idx 5, GIC 309) (ruby_eint is unverified) | At first, as with helio/sheng, **poll the DIN of GPIO9 (0x10005000+0x200 bit9)**. Moving to EINT is deferred [Presumed] |
| Power | VTP is always-on [Confirmed]. Since it is a TDDI, the touch IC runs from the same power as the panel (1.8 V EN GPIO63, sm5109's ± bias GPIO186/187). As the GOP display is showing, LK has already turned it on [Presumed] | Do not touch it. **Do not touch GPIO60 (TP reset) at first either.** A TDDI reset may blank the display [Presumed] |
| Firmware state | Unknown whether LK loads the touch firmware. On Android, nt36532.ko downloads to SRAM at boot [Presumed] | Decide in stage 1 by reading fw_ver/~fw_ver at EVENT_BUF+0x78 |
| Bringing in the firmware | The method of sheng's `scripts/gen-touch-firmware.py` and `proprietary-files.txt` | Embed an array generated from `/vendor/firmware/novatek_ts_fw_boe.bin` as `native_touch_firmware[]` (not put into the repository) [Confirmed: TouchProbe.cpp:30-31] |

---

## 4. Reuse plan

### Sources to port (unchanged, or with only constants changed)

1. `UniXNU/ShengNovatekTouch@3b44b1b7`: `NvtProtocol.c/h`
   - The functions to use are the equivalents of `nvt_identify`, `nvt_fw_parse`, `nvt_download_firmware`, and `nvt_get_fw_info`.
   - `NvtTouchCore.c` and the THP readout are not used.
2. `UniXNU/ShengHidInput@71a40e76`: `NativeHidInput.cpp`
   - Set the axis maximums to 18400/29440 (or the normalized values).
   - Make the edge detection for the 1840x2944 panel.
   - Match the rotation.
3. UniXNU-sheng `package/TouchProbe.cpp`: use the way stages proceed, the diagnostic lines, `native_touch_*` with the sequence lock, and the sink as a model.
4. xnu-kernel-mtk-helio `loader/mtkspi.h`, `mtk_tcm.c`: use the MTK SPI FIFO polling and bit-banging as a model (already on our branch `mt6897`).

### Thin custom parts (and why)

- **a. `Mt6897Spi` (about 150 lines)**: FIFO transfer for the IPM version. Because there is no existing implementation for XNU. It satisfies `nvt_bus.xfer`.
- **b. `TouchBoardTb375fc.h`**: SPI2, pericfg, GPIO addresses, pin numbers, and a clock divider for 9.6 MHz or below. All carry DT line numbers. Follows the shape of sheng's TouchBoard.h.
- **c. Point data decoder (about 60 lines)**: the TB375FC firmware returns coordinates, so sheng's THP core cannot be used. The format (6 bytes per point, id = b0>>3, state = b0&7, X/Y 16-bit, 10x super resolution) is written as a Novatek standard fact. No GPL code is copied.
- **d. `Tb375fcTouchProbe.cpp`**: sheng's TouchProbe shrunk for MTK. A thread that polls GPIO9, with stages selected by the boot-arg `tb375fc-touch=<n>`.

No large custom implementation is involved (under about 400 lines in total [Presumed]). However, a falls under policy 3's "reason it cannot be reused", so approval is obtained before starting.

### Staged tests (each run automatically returns to Android via the WDT. 0x2200007D, the v11b method)

| Stage | boot-arg | Content | Pass condition |
|---|---|---|---|
| 0 | `tb375fc-touch=1` | **Read only**: print the SPI2 registers, the pericfg gate state, and MODE/DIR/DIN of GPIO11-14/9/60 as diagnostic lines | Values are recorded. 0 writes |
| 1 | `=2` | Open the clock (if needed), set the pins to func1, and initialize SPI2. First do only the page setup and the fwinfo read of EVENT_BUF, then read the trim with `nvt_identify` (including eng reset 0x5A and SW reset 0x69) | `32 65 03` can be read (**read the touch IC's ID**) |
| 2 | `=3` | `nvt_fw_parse` -> `nvt_download_firmware` (BOE fw) -> reset_state 0xA0..0xAF. When GPIO9 is low, read 108 bytes of point data and leave them in the ring | fw_ver/~fw_ver match, and touching with a finger puts an ID and coordinates in the ring (**raw reports into the ring**) |
| 3 | `=3 sheng-touch-hid=1` | Decode -> `native_touch_*` -> ShengHidInput | `native_touch_hid_reports` increases (**HID events reach iOS**) |
| 4 | same as above | Swipe up on the lock screen | Enters the home screen (**unlock by swipe**) |

Notes:

- The download failure in stage 2 (tb375fc-linux's stop at 0x9F) is a known risk.
  - Sheng's procedure (eng reset inside identify, waiting for the cascade's auto-copy) may close that gap [Presumed].
  - On failure, leave the CRC and an SRAM readback as diagnostics (the instruction in UniXNU input.md).
- The boot chain is not touched (only payload changes). However, following the memory "No device test until reviewed fix", the device test is done only after passing review by two reviewers.
- The record goes in DRIVER_PROVENANCE.md. It states the 4 sources above with their commits and licenses, and that a-d are the custom parts.
