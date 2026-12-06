# Record of the v23w build: writing the NT36532 firmware and booting it (2026-12-01)

Stacked on top of v23v (`3586572`). The FD (v21) and loader (v4) are unchanged. Not yet tried on the device.

## What was learned (device results of v23v)
- There were 0 SPI errors.
- The event buffer and the THP header did not change during the entire run.
- The FWINFO check was BAD.
- In other words, on our boot path the touch IC firmware is not running.
  - LK does not write it. Android's nt36532.ko writes `/vendor/firmware/novatek_ts_fw_boe.bin` at every boot.
  - What was visible in the event buffer in v23t was stale content left in SRAM.
  - The nt36532.ko strings contain a record of a `point_data` checksum, so this firmware is in coordinate-report mode (not THP).

## Firmware
- We use the tablet's `/vendor/firmware/novatek_ts_fw_boe.bin`.
  - 245,760 bytes, sha256 `42c29a9c82735ad6559faeffc06d2bc17c8b656df94fc225573588bd29399305`.
  - The panel is BOE. `_tm` is for a different panel and `_mp_` is for manufacturing test, so they are not used.
- It is placed only in `/root/stage2/touch-fw/` in the build environment. It is not committed to any repository.
- `scripts/gen-touch-firmware.py` generates `NvtFirmware.c` into the output directory at every build.
  - This has the same form as the same-named script in Sheng.
  - The sha256 is pinned, and the build stops if the file differs.
- The content goes into the payload kernel. It is not published.

## Write and boot procedure (uses `NvtProtocol.c` of UniXNU ShengNovatekTouch `3b44b1b` unmodified)
1. **identify**
   - Engine reset: 0x7FFF80 ← 0x5A, wait 11 ms.
   - Up to 5 times: bootloader reset (0x1FB43E ← 0x69, 5 ms) and read the trim ID.
   - ENB_CASC is 0x02, so the cascade map is chosen.
2. **download** (up to 3 times)
   - Do a bootloader reset.
   - Write the ILM and DLM destinations, lengths and expected CRCs into the BLD CRC bank.
   - The image is for cascade (it has a second header), so set TX_AUTO_COPY_EN (0x1FC925) ← 0x56.
   - Write the 16 sections (ILM 0x1D103 bytes, DLM 0x14177 bytes and so on) to SRAM.
   - Wait for TX_AUTO_COPY_EN to become 0.
   - Zero the 7 bytes at +0x60 and write host command 0xAE (FW CRC enable) at +0x50.
   - Set BOOT_RDY (0x1FB50D) ← 1.
   - Wait, up to 60 times at 10 ms intervals, until the reset state at +0x60 becomes 0xA0..0xAF.
3. **Verify**: check FWINFO (+0x78), and log x_num / y_num, abs_x_max / abs_y_max and fw_ver. After that, the raw log and decoding thread of v23v run as they are.

- **It writes SRAM only.** NvtProtocol.c has no flash commands (erase or write). The NT36532 has no flash, and the contents disappear when power is cut.
- **Bus glue**
  - NvtProtocol sends several KB in one transfer. Our FIFO is 32 bytes.
  - So `bus_xfer` splits it into pieces of 31 bytes (30 bytes for reads), and also per 128-byte page. Each piece gets the page select and offset re-attached.
- **Because boot takes time, it is done inside a thread.** It takes about 3 seconds at 1 MHz.
- **Records on failure**
  - It prints which stage it stopped at, and the 5 bytes of reset state.
  - It also prints the BLD CRC flags and golden/result.
  - It reads back all of SRAM and prints the number of differing bytes and the CRC.

## Why tb375fc-linux stopped at 0x9F, and how to avoid it
- According to that driver's own notes, it gave up waiting for the reset state after the same 10×10 ms as the vendor. On giving up it immediately did a bootloader reset and wrote again ("if the IC needs more time, we kill it every time").
- On top of that it layered its own experiments, such as DMA-CRC settings and an auto-copy value of 0x69.
- v23w follows Sheng's procedure. The wait is 600 ms, nothing is written for DMA-CRC, auto-copy is 0x56, and no extra resets are done.

## Boot arguments
- `hakios-touch-fw=0`: do not write (default 1). If FWINFO is already correct, it proceeds without writing.
- `hakios-touch-hwreset=1`: only when the SPI path fails, pulse GPIO60 once and try again (default 0).
  - It logs the state before and after. Because it is a TDDI, the display may go off.
- `hakios-touch-start=1`: send Sheng's post-write host commands (baseline update 0x19, doze). Default 0.

## Tests
- `tests/nt36532_download_sim_test.py` runs the real NvtProtocol.c and our bus_xfer on top of a model of the NT36532 (page select and auto-advancing address).
  - It checks that long writes and reads arrive correctly even across pages.
  - It checks that transfers on the wire are 32 bytes or less.
  - It does parse, identify and download with the real firmware, and checks that SRAM matches the image.
  - It checks that not a single byte is written outside the sections and known registers.
  - The result is ALL PASSED.

## What was produced
- Commit: device-tb375fc-17 `61f1328` (on top of `3586572`)
- Image: `artifacts/images/loader-payload-boot_a-full-v23w.bin` (`ad38451fec5a7418fbfd55757272392a003a66b53cdc78b2a863f301b8cb535a`)
  - The kernel contains the vendor firmware, so do not publish it.
- Payload: `c011e4bc…`, kernel: `83c65b04…`
- verify_candidate: ALL PASSED. The kernel region is 43,312,832 bytes, within the limit.
- The payload's `--uefi` was set to `/root/stage2b/work-v21db/Mu-Silicium`. It is used only for the panic screen font. `/root/stage1d` had been removed by cleanup.
- `v23w-tests.sh`: 107 PASS, 0 FAIL. It includes `nt36532_download_sim_test.py` and `mt6897_spi_ipm_test.py`, which was fixed to match v23w.
- QEMU s0: PSCI reset at +61 s.
- `/root/stage0/inputs/private/live-fdt.dts` and `/root/stage0/out/tb375fc.dtb`, which had been removed by cleanup, were restored from `I:\hakios-archive\20261201\UniXNU-Build-full-before-prune.tar`.
