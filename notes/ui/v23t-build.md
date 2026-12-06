# v23t build record: touch stages 0+1 (read-only diagnostics) (2026-12-01)

Touch diagnostics were added to the v22 source (device-tb375fc-17 `f52a134`). Only the payload and kernel changed; the FD stays at v21 (`ebc1608f…`) and the loader at v4 (`a9f7e4cd…`). It has not been tried on the real device yet. For the survey results, see [touch-survey.md](touch-survey.md).

## What was put in (`package/Tb375fcTouchDiag.cpp`, runs only with `hakios-touch=1`)
- **Stage 0 (log tag `K-touch0:`)**
  - SPI2 (0x11012000) registers: CFG0, CFG1, CMD, STATUS0, PAD_SEL, CFG2, CFG3_IPM.
  - SPI2 clock gate: bit14 of PERAO0 STA (0x10) at pericfg_ao 0x11036000. Confirmed with the vendor's `clk-mt6897-peri.c`, `GATE_PERAO0(CLK_PERAOP_SPI2_BCLK, 14)`. If it is closed, it writes 1 once to CLR (0x28) to open it and logs that.
  - Function, direction, and input value of GPIO 9, 11-14, and 60. Addresses: pinctrl 0x10005000, with DIR at 0x0, DIN at 0x200, MODE at 0x300.
  - Input enable (IES), drive strength, and pull-up of iocfg_tm (0x11f20000).
  - State and mask of EINT9: index 5 of eint-n (0x11fe0000).
  - Only if the SPI2 pins (GPIO11-14) are not at function 1, or the MISO input enable is off, it sets them again and logs it. It does not write to GPIO60 (reset) or GPIO9.
- **Stage 1 (log tag `K-touch1:`)**
  - Reads with the same procedure as NvtProtocol in ShengNovatekTouch `3b44b1b7`.
    1. Page select: send `FF (addr>>15) (addr>>7)`.
    2. Read: send `(addr&0x7F) 00 …`. The data starts at the 3rd byte of the reception.
  - The values read are these three:
    - trim id (0x1FB104, 6 bytes. Expected [3..5] = 32 65 03)
    - ENB_CASC (0x1FB12C, whether cascaded)
    - event buffer (0x125800, 8 bytes)
  - All raw received bytes are logged.
  - Engine reset (0x7FFF80 ← 0x5A), bootloader reset (0x1FB43E ← 0x69), and firmware writes are not included.
- **SPI transfer**
  - The loader's helio `mtk_tcm.c` (the old design's FIFO transfer) was rewritten to match the IPM design. The IPM facts were read from Linux `spi-mt65xx.c`; the code was not copied.
  - What changes with IPM:
    - Bit19 of CMD is NONIDLE.
    - Bits 24:22 of CMD are tickdly, set to 3.
    - Bits 31:16 of CFG1 are the packet length minus 1 (16 bits).
    - Half duplex in CFG3_IPM is off (full duplex).
  - Mode 0, MSB first. CFG2 is 0x00670067, which gives about 1 MHz if the module clock is 208 MHz.
- **Menu**: the default is `t`. It is the same as `o` plus `hakios-touch=1`, with `hakios-stop-after=300` (the boot arguments are 969 characters). `o`, `p`, `i2`, `r`, and `w` are the same as v22.

## What was produced
- Image: `stage2b-out/loader-payload-boot_a-full-v23t.bin` (`5c719b05640e0e28608a0d97cdd232c69404e26dcfc696adecc9cbda272d0f1f`)
- Payload: `281bcd62…`
- Kernel: `37f5b8e8…`

## Tests
- `tests/mt6897_spi_ipm_test.py` (a newly written test): ALL PASSED.
  - The numeric values of the data to be sent were compiled on the host and checked. 9 cases of CFG1, CMD, and CFG2; the CFG2 for 9.6 MHz among them matched 0x000a000a measured on the real device.
  - The read-only rules were checked: no reset addresses or values, no writes to GPIO60, no firmware writes, and writes only to the destinations decided.
- `v23t-tests.sh` (the v22 suite; the menu check was changed to include t): all passed.
- verify_candidate: ALL PASSED.
- QEMU s0: the PSCI reset was at +67 s. QEMU has no SPI2, so stages 0 and 1 themselves can only be checked on the real device.

## What to look at on the real device
- `K-touch0: … SPI2 bclk (bit14) GATED/open`
- Whether GPIO11-14 are in mode 1
- `K-touch1: read 0x1fb104 … raw rx:` and `trim id … -> NT36532 family`
- If the read ends in "failed (STATUS0 …)", look for the cause in the clock (the topckgen spi2 selection) or the pin state.
