# v15 run 1 (S2), unattended (2026-11-30 17:50:23, boot_a = v15 811c4950…, entry s: hakios-ufs=4, run a3260df679b9)

**Result: mostly SUCCESS, plus one data bug to fix.** The boot returned via PSCI in 176 s.

**Bring-up**
- Cold init, in order: MTCMOS 0→1, host reset, refclk ack, device reset, link up at 55 ms.
- The list runs with 16 slots. NOP and fDeviceInit complete.
- **HS switch:** at 83 ms the link reports pwrmode 0x11 (FAST/FAST), **gear 4/4, lanes 2/2**, so HS-G4 with 2 lanes works.
- **Interrupt mode on INTID 200 works:** 72 interrupts.

**IOKit**
- The block device is published (LU2, 31,240,192 × 4096 B, write-protected), and **IOMedia count = 83** (the whole disk plus 82 partitions).
- disk0 is GUID_partition_scheme with 127,959,826,432 B. The partitions are disk0s1…s82, all writable=0.
- Names, sizes and order match Android, e.g. super = 9,663,676,416 B and userdata = 116,190,576,640 B.
- misc, read through IOMedia: 4 KiB, status 0, first16 = 'bootonce-bootloa'. **This matches Android.**

**BUG**
- super, 8 MiB read through IOMedia: status 0, 684 MB/s. But first16 = `a3bc6237…` is **the first 16 bytes of super's MiB 7**, while Android's MiB 0 begins with zeros. See `android-super-8mib-ref.txt` for the per-MiB first16 and sum32 references.
- The multi-chunk path of the 1 MiB bounce buffer either copies every chunk to destination offset 0, or the log prints the bounce buffer instead of the destination. This must be fixed and verified per MiB.

**Minor**
- The device-descriptor query in the driver returned len=0. It worked in the v14s probe.
