# v16b run 1 (S3), unattended (2026-11-30 19:0x, boot_a = v16b 2a7c454d…, run 10b539163c49)

**Result: S3 PASSED on both sides.** The board returned via PSCI (bootreason reboot).

XNU side:
- The guards passed and the window opened (LU2 2738176..2803711).
- The run ID was parsed from the ring with aligned 32-bit loads (the v16 panic fix works).
- The window IOMedia is "HakiOS scratch window", 256 MiB, writable=1.
- 4 MiB written at 0 (148 MB/s), then the last block, then SYNCHRONIZE CACHE. The read-back matches (sum32 20b9cfb3 / a5cfa4ee).
- **Five negative tests were refused before reaching the device:** one past the end via IOMedia, via the device, LBA−1 at the transport, crossing the end, and a write to super's IOMedia. The transport command count was unchanged (266 → 266).
- `WRITE VERIFY PASS (0 failures)`.

Android side (`tests/s3_verify.py`):
- The window dump matches the pattern for run 10b539163c49: 4 MiB sum32 20b9cfb3 and last block a5cfa4ee. No other block in the window is non-zero.
- **super outside the window is unchanged:** sha256 40c48855… (identical to before S3).

The window was dumped for the check and then deleted, since the pattern is reproducible.
