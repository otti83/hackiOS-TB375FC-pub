# v23t run 1 (touch stage 0+1, read-only), unattended (2026-12-01 09:24, boot_a = v23t 5c719b05…)

**Result: touch stage 0+1 PASSED.** STOP at 300 s, then PSCI back to Android. No UFS failure this run.

Stage 0:
- The SPI2 registers were all 0 (unconfigured).
- pericfg_ao PERAO0 STA 0: the SPI2 bclk (bit 14) is open.
- GPIO11–14 are mode 1 (SPI pins already muxed by LK).
- GPIO9 (irq) is mode 0, input.
- GPIO60 (reset) is mode 0, output.
- EINT mask is all set.

Stage 1 (our IPM SPI driver, PIO, 0 SPI errors):
- `read 0x1fb104` → `20 00 04 32 65 03`, i.e. **NT36532** (matches ShengNovatekTouch).
- `ENB_CASC 0x1fb12c = 0x02` → cascade map present.
- **Event buffer 0x125800 holds non-zero data** (`24 06 1a 09 4a 30 15 74`). The IC firmware appears to be already running (loaded by LK), so a firmware download may be unnecessary.

Next: stage 2. Poll GPIO9/EINT and decode coordinate reports into the ring (no reset, no firmware). Then stage 3: feed ShengHidInput.
