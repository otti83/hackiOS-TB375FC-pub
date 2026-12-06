# v23v build record: raw log of touch reports (2026-12-01)

Stacked on top of v23u (`1331000`, which includes v22b). The only changes are `package/Tb375fcTouchDiag.cpp`, the menu, and the tests. FD (v21) and loader (v4) are unchanged. It has not yet been tried on the real device.

The real-device result of v23u: HID was published, but there were 0 contacts and 245 SPI errors, and not one raw log line appeared. v23u was built to emit a raw log only when the decoder found a finger. So even if the format was different, nothing was visible.

## 1. Raw log (`K-touch2: rep …`)
- **Range read**
  - 120 bytes from 0x125800 (chip bytes 0x00..0x77). In addition to 10 slots x 6 bytes, this includes the area for pressure and so on that Linux puts in `point_data[1+98+i]`.
  - From 0x78 is FWINFO.
- **THP header**
  - Every time, it also reads 0x125900 (+0x100..+0x11F, 32 bytes). This is the same position as ShengNovatekTouch `nvt_peek_frame_header`.
  - The consistency words (CRC and its complement, marker and its complement), counter, and type are logged.
  - If this is valid and the counter advances, the firmware is running in THP (matrix) mode, not coordinate mode.
- **How it is logged**
  - The first 20 entries are output in full. 3 lines per entry: 2 lines of 60 bytes each and the 32 bytes of THP.
  - After that, 2 lines are output only when the point block differs from the previous one.
    - The rate is up to 20 lines per second (token bucket), and the total is up to 2000 lines.
    - The number that could not be output is counted as `dropped`.
  - Identical lines are folded by the ring's duplicate collapsing (v18d).
- **Read interval**
  - It reads when GPIO9 is L. It also reads every 100 ms otherwise, so changes in content are visible even if the IRQ does not work.
- **FWINFO (+0x78, 38 bytes)**
  - Read only once at thread start.
  - It prints the check of fw_ver and its complement, x_num, y_num, abs_x_max, abs_y_max, fw_type, and pid.
- **`K-touch3` (every 10 seconds)**
  - Newly prints the following items.
    - The number of errors that were recovered and the number that failed
    - The number of lines output and the number discarded
    - The distribution of the slot's b0&7 (state)
    - The number of times the THP header was valid and the number of times the counter advanced

## 2. SPI errors
- **Record of the first 10**
  - It prints which transfer it was (page select or read), the address, and the length (number of bytes on the wire).
  - It prints STATUS0 (before and after ACT), STATUS1 (busy), CMD, CFG1, and CFG3.
  - It also prints the number of loop iterations, the µs waited, the maximum µs when successful, the µs since the last good read, and the value of GPIO9.
- **What was fixed**
  - **The completion wait is now bounded by time**
    - v23u only looped `IODelay(1)` 20000 times. If IODelay(1) does not actually take 1 µs, it would have given up earlier than 20 ms.
    - v23v measures 20 ms by uptime. The iteration cap remains only as insurance against the clock stopping.
  - **Made each transfer smaller**
    - v23u's reads were 30+2=32 bytes every time, exactly at the boundary of the FIFO (32 bytes).
    - v23v's default is 24+2=26 bytes. It can be changed with `hakios-touch-chunk=N` (1..30).
    - The error record shows the length on the wire, so it is possible to tell whether the boundary is the cause.
  - **Re-read just once**
    - On failure, it waits 0.5 ms and re-reads the whole report just once. The number recovered and the number failed are counted separately.
- **The cause is not yet determined.**
  - Problems on the IC side (such as during an update) do not stall the SPI master's completion bit. So the errors are thought to occur on the controller side (wait time, FIFO length).
  - This will be confirmed with the records of the next run.

## 3. Review of the decoder
- **Point format**
  - It matches the facts of Linux nt36xxx (GPL, facts only).
    - Slots start at byte 1 (our out[0]) and are 6 bytes each.
    - b0 is id<<3|state, where 1 is touched and 2 is moved.
    - X and Y are 16-bit big-endian, with ranges 18400/29440.
  - The 12-bit packing format is only for a scale of 1. It does not apply to this firmware (scale 10).
- **Cascade**
  - ENB_CASC is 0x02. Since bit0 is 0, it is the cascade map.
  - Even with ShengNovatekTouch's `map_cascade`, the event buffer stays at 0x125800. The second chip's points are also gathered into the same buffer by the firmware.
- **Possibility of THP mode**
  - ShengNovatekTouch is for THP (the method in which the host computes fingers from a matrix) and has no coordinate format.
  - If the firmware loaded by LK is in THP mode, the beginning of 0x125800 is not a point record. The idle content (`24 06 1a 09…`) also does not look like a point.
  - The THP header's valid count and counter in v23v will show which mode it is.

## Menu
- The default is `u` (`o` plus `hakios-touch=3 sheng-touch-hid=1`). STOP is 600 s.
- The v22b configuration remains as is. `t`, `o`, `p`, `i2`, `r`, `w` are also there.

## Deliverables and tests
- Commit: device-tb375fc-17 `3586572` (on top of `1331000`)
- Image: `stage2b-out/loader-payload-boot_a-full-v23v.bin` (`cc837db6d19bdaadf36aa2c834415586f0ef2680798e78f2f53adfa4c6004f35`)
- Payload: `a563b783…`, kernel: `19d2366a…`
- `v23v-tests.sh`: PASS 92, FAIL 0 (v23u's 85 plus v23v's 7). verify_candidate: ALL PASSED.
- QEMU s0: PSCI reset at +61 s. There is no SPI2, so the touch part can be confirmed only on the real device.
