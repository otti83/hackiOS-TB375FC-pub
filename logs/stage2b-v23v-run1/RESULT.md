# v23v run 1 (touch raw logging), user touched the screen (2026-12-01 10:33)

- SPI is stable: 0 errors with the 24-byte chunks and the retry.
- **The event buffer and the THP area never change.** Only the first 3 reports were dumped, and no report "differed from the previous" for the whole run, including while the user was touching.
- The content looks like stale SRAM garbage:
  - FWINFO checksum BAD; fw_ver 0xb5, x_num 154 / y_num 41 and abs_max 55442/56187 are all implausible;
  - the THP header reads "invalid".
- **Conclusion:** the NT36532 firmware is NOT running in our boot path. LK does not load it; Android's nt36532 driver downloads `novatek_ts_fw_boe.bin` at boot. The v23t "non-zero event buffer" was leftover RAM, not live data.
- **Next:** firmware download (reuse UniXNU ShengNovatekTouch's NT36532 download/boot sequence, with the firmware taken from Android /vendor/firmware). Risks: the reset (GPIO60) on a TDDI may blank the display, and tb375fc-linux got stuck at state 0x9F.
