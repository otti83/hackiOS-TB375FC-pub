# v14 run 1, unattended (2026-11-30 16:33:32, boot_a = v14 188d1801…, entry u: hakios-ufs=2, run 6a44f2e3aae4)

**Result: SUCCESS. XNU brought up the UFS controller itself and read the GPT, matching Android exactly.** The boot returned via PSCI in 141 s.

Bring-up times: the whole sequence took about 84 ms.
1. refclk already on;
2. device reset via SiP;
3. HCE=1 at 22 ms;
4. pre-link DME;
5. DME_LINKSTARTUP at 33 ms (HCS 0xf);
6. post-link unipro CG;
7. lists running at 38 ms;
8. NOP OUT/IN;
9. fDeviceInit set and cleared at 41 ms.

Commands:
- TUR: the first one returns UNIT ATTENTION (sense 0x29, power-on/reset, as expected); the second is OK.
- READ CAPACITY: LUN 2 has 31,240,192 blocks × 4096 B = 122,032 MiB.
- LBA 0: protective MBR (0x55aa, type 0xee).
- LBA 1: GPT 'EFI PART' rev 1.0, my 1, alt 31240191, usable 8..31240183, entries @2, n=82, size 128, **crc 0x235f26df**. This is identical to Android's own read (notes/storage/android-sdc-head.bin).
- Entries: misc 8..135, vb, para, expdb 1288..34055, frp, nvcfg, nvdata, md_sec…

Afterwards the controller was left as found (HCE=0). No write command was issued; only the fDeviceInit flag was set. Speed: the default PWM gear.
