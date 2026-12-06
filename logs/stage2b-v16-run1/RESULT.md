# v16 run 1 (S3), unattended (2026-11-30, boot_a = v16 bac1735f…)

**Result: a kernel panic in our S3 diagnostic before any write. Nothing on the disk changed.**
- v15b VERIFY PASS again.
- S3 guards passed:
  - the GPT shows super at 444416..2803711 as expected;
  - the window's test blocks were zero (1025);
  - the window opened at LU2 2738176..2803711.
- Then the panic: `Unaligned kernel data abort` (ESR 0x96000021, an alignment fault), FAR 0xfffffff7a770200c.
  - x8/x10 = 0x43474244 ("DBGC", the pmsg ring signature) and x9 = 0x7fff5 (the ring capacity).
  - So this is the run-ID parser reading the pmsg ring, which is mapped as Device memory via ml_io_map, with an unaligned/word access. Our own diagnostic code, not the driver.
- Returned via PSCI as designed (bootreason reboot).
- **Android check afterwards:** the window is still all zero (sha256 a6d72ac7… as before), and super outside the window is unchanged (40c48855… as before).
