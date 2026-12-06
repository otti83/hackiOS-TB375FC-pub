# v23u run 1 (touch stage 2+3, plus the v22b UFS timeout fix), unattended (2026-12-01 09:51, boot_a = v23u 2df43c9e…)

**UFS fix confirmed:** io_errors=0 for 600 s. `wait max=1604ms slow=7`: commands really do take up to 1.6 s at times, so the old 1 s timeout was wrong. No fail-stop. SpringBoard and backboardd did not exit. 44,843 Data writes.

**Touch:**
- The report thread runs. GPIO9 fires about 125/s (74,077 irqs) and 73,832 reports were read.
- The HID device started and was published as the built-in touch screen; IOHIDEventDriver opened it.
- But **contacts 0, frames 0, hid 0** for the whole run, and spi-err grew to 245.
- No raw report bytes were logged, so the decoder cannot be checked.
- We don't know whether the user touched the screen.

**Next:** log raw report bytes (sampled, plus every report that differs from the previous one), investigate the SPI errors, and fix the decoder (format / offsets / the cascade second chip).
