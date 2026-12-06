# v13: a read-only UFS probe in XNU (payload only)

## What the probe does (pexpert/arm/pe_init.c, the HAKIOS-UFS-PROBE BEGIN..END block; generator `patches/gen13.py`)
1. **Scheduling.** `hakios_pulse_start` calls `hku_start()`. With `hakios-ufs=1` it schedules a one-shot thread call (THREAD_CALL_PRIORITY_KERNEL, below the pulse's KERNEL_HIGH) 3 s later. The probe polls with interrupts enabled, so the scheduler can preempt it, and the pulse, the watchdog kick and STOP keep running.
2. **Registers.** `ml_io_map(0x112b0000, 0x3000)`. Then `K-ufs: regs` lines with CAP, VER, AHIT, MCQCAP(0x1c), IS, IE, HCS, HCE, UTRLBA/BAU/DBR/RSR/CNR, UTMRLBA/BAU/DBR/RSR and CONFIG(0x300).
3. **Preconditions**, otherwise `K-ufs: FAILED <step>`:
   - HCE=1, HCS bits 0–1 (DP, UTRLRDY), UTRLRSR=1, UTRLDBR=0, UTMRLDBR=0, no fatal IS bits;
   - CONFIG bit 0 (MCQ) clear;
   - IE=0 and AHIT=0. Interrupts would hit an XNU without a UFS handler, and auto-hibernate could drop the link.
4. **DMA.** UTRL (1 KiB), UCD (2 KiB) and the data buffer (4 KiB) are 16 KiB-aligned kernel BSS, translated with `ml_static_vtop`. The 32-bit addressing check uses CAP bit 24. Each buffer is cleaned and invalidated to PoC (`dc civac`) before and after every transfer.
5. **Per command (`hku_cmd`)**, polled, with a 2 s deadline per command:
   1. Save LK's UTRLBA/BAU, then UTRLRSR=0.
   2. Point the list base at our UTRL, then UTRLRSR=1, then UTRLDBR=1.
   3. Wait for doorbell bit 0 to clear.
   4. On a timeout, clear slot 0 (UTRLCLR).
   5. Restore LK's base, then UTRLRSR=1, and clear only our UTRCS (IS bit 0) and CNR bit 0.
   - **UTRD:** CT=1, DD=2 (read) or 0, I=0, CE=0.
   - **Command UPIU:** flags 0x40 or 0x00, LUN 2.
6. **Commands:** TEST UNIT READY (up to 3 tries on a check condition), READ CAPACITY(10), then READ(10) of LBA 0, LBA 1 and the first entry LBA.
7. **Ring output:**
   - `K-ufs: <cmd> ok|ERR rc=… ocs/st/sense=…`: OCS<<32 | SCSI status<<24 | sense key<<16 | ASC<<8 | ASCQ;
   - `K-ufs: LUN 2 capacity`;
   - `K-ufs: LBA0 protective MBR sig` (expect 0x55aa, type 0xee);
   - `K-ufs: GPT 'EFI PART' …` (my/alt LBA, usable range, entries LBA/n/size, CRC);
   - eight `K-ufs: part N name lba first..last type <first 8 bytes of the type GUID>` lines;
   - registers again;
   - `K-ufs: done`.

## Write safety
`tests/ufs_probe_static_test.py` runs on the generated patch and the built kernel, and ALL PASSED. It checks:
- NOWRITE: no SCSI write, verify, unmap or format opcode, and no write/unmap identifier;
- NOFLAGW: the UPIU flags are only 0x40/0x00;
- DDREAD / NOCE: the UTRD has DD 2/0, and neither CE nor I is set;
- NORESET: register writes go only to BA, BAU, CLR, CNR, DBR, IS and RSR, never to HCE, AHIT, IE, CONFIG or the UIC command registers;
- GATE: hakios-ufs must equal 1;
- LUN 2 only;
- HK_VER v13;
- the symbols are present in the kernel.

## Comparing with Android (after the device run)
Android root, read-only:
```
dd if=/dev/block/sdc bs=4096 count=6 2>/dev/null | od -An -tx1 -v > /data/local/tmp/sdc-head.txt   # LBA 0..5
cat /proc/partitions | grep sdc                                                                      # sizes in KiB
for p in /sys/block/sdc/sdc*/; do echo "$(cat $p/partition) $(cat $p/start) $(cat $p/size) $(grep PARTNAME $p/uevent)"; done
```
- `/sys/block/sdc/sdcN/start` and `size` are in 512-byte sectors, so divide by 8 for 4 KiB LBAs.
- The probe's capacity should equal the size of /dev/block/sdc: 124960768 KiB = 31240192 blocks of 4096 B.
- The probe's partitions 1..8 should match sdc1..sdc8: names, first LBA and last LBA = start/8 .. (start+size)/8 − 1.

## Build and tests (2026-11-30)
- **Kernel:** `stage2-out/kernel-v13/kernel.macho` 38eabe0d…. The payload kernel (with the K-entry crumb) is 34bdfac9….
- **Payload:** `stage2-out/payload-v13/payload.img` 4713f969…. Against v11w, `kernel.macho`, the ADT (per-build seed) and `unixnu.toml` differ; the trust cache and the scratch data are the same.
- **Image:** `stage2b-out/loader-payload-boot_a-full-v13.bin` **610cb1d51ff8fa5f913dc060a5366c478059a40cc4bb98c744e29d48b6f89af3**.
  - The loader a9f7e4cd… and FD 5a4e077a… are unchanged.
  - verify_candidate ALL PASSED; the inflated size is 42,534,240 B.
- **Static tests:** wdt_exit_test ALL PASSED (K1 0x7D, K81, BACK, OFF, SMC, PULSE, MARK, PARK, DB, KENTRY), wdt_sequence_test OK, ufs_probe_static_test ALL PASSED.
- **QEMU:** see the next section.

## Risks
- **The controller state LK leaves.** If LK left IE≠0, AHIT≠0 or MCQ on, the probe stops at its preconditions, and we learn the state without risk.
- **Our UTRLBA is in kernel BSS.** If the controller does a DMA after the restore, nothing points at our memory any more, because the base is LK's again.
- **A hang in a polled MMIO read.** An unclocked controller could stall the bus. The 0x7D watchdog (31 s) then returns the tablet to Android, and the ring ends at the last `K-ufs` line.
- **LK's link mode.** Prior art says LK leaves PWM-G1, about 9 ms per 4 KiB. That is fine for a few reads; no power-mode change is done.

## QEMU (stage2-out/qemu/run-v13.sh; EL2 shim, PSCI over SMC, v10 QEMU FD; logs stage2-out/qemu/v13-*.log)
| Case | Result |
| --- | --- |
| u0 (entry u, hakios-ufs=0) | No probe. Idle 94–96 %, then STOP at 40 s and PSCI. **QEMU RESET at +59 s.** |
| u1 (entry u, hakios-ufs=1) | Scheduled; the registers read 0xffffffff (virt's unassigned PCIe hole), then `K-ufs: FAILED precondition`. The boot carries on (idle, STOP, PSCI). **QEMU RESET at +59 s.** No wedge and no fault. |
| w (v12 entry, stop-after=600) | Alive and idle (92 %) for the whole 120 s window. As expected there was no reset inside the window, because STOP comes at 600 s. |

QEMU cannot exercise a real UFSHCI, so the command path (TUR, READ CAPACITY, READ(10)) and the list save/restore are tested only on the device.
