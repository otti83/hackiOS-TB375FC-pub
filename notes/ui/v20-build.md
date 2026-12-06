# Record of the v20 build: handling the v19 out-of-memory problem (2026-12-01)

The device log of v19 is in [../../logs/stage2b-v19-run1/RESULT.md](../../logs/stage2b-v19-run1/RESULT.md). Its provenance is written in [../../docs/DRIVER_PROVENANCE.md](../../docs/DRIVER_PROVENANCE.md). v20 has not yet been tried on the device.

## Analysis of v19
### (a) The backboardd exception
The shared cache used is the one from the 21H461 system cryptex (`044-76034-038.dmg`). It was read with `apfs-fuse` (sgan81, built from source). The old libfsapfs 20201107 could not read the sealed volume.

The slide is 0x9798000.

| Value | Address | Value without slide | Location |
| --- | --- | --- | --- |
| PC | 0x1a99c5904 | 0x1a022d904 | `libMobileGestalt.dylib` +0x27904. +0x20 into a private function (starting at 0x1a022d8e4) |
| LR | 0x1a99a5a30 | 0x1a020da30 | `libMobileGestalt.dylib` +0x7a30. A function starting at 0x1a020d614 (near `_MGIsDeviceOfType`) |

esr 0x82000007 is an instruction-fetch translation fault at EL0 (level 3). far equals pc.

This exception is not a code bug. The order in the ring is as follows.
1. Line 1994: `exit pid=360 SpringBoard rv=0x9 reason=1/0x4`
2. Line 1995: `exit pid=57 backboardd rv=0x9 reason=1/0x4`
3. Line 1997: backboardd's EL0 abort

jetsam (VM page shortage) killed the processes first. While the address space was being torn down, a thread that was still running tried to fetch a page that had been evicted.

The other exceptions also occur after kills in the same way: lockdownd (dyld +0x11b4), biomesyncd (IDS), audiomxd (PowerLog), apsd (PersistentConnection).

### (b) What SpringBoard is waiting for
It is not a specific wait. The cause is a shortage of memory.
- There were 313 exits with `reason=1/0x4`.
- SpringBoard was killed many times, as pids 26, 360, 370 and 413. backboardd, keybagd and lockdownd were also killed.
- From about t=50 s, idle is 0 to 4%.
- UFS commands run about 5,800 times per second (580,000 between 100 s and 200 s). This is page-in spinning.

The window (the kernel and the whole VM) was only 256 MiB.

Secondary problems should become visible once memory is sufficient. They are the following two.
- `systembag.kb` is missing (MKB_INIT -8).
- `IOMFB: default_fb_surface` is missing.

### (c) `store state=2 header=0`
This is normal. state 2 means "taken over", and header 0 means "valid as the header of this seed". APFS also loaded the previous Data as `reloading after unclean unmount, checkpoint xid 44`, and the mount completed.

However, the "UUID: MISSING" of K-ufs8 was a wrong display. The cause is as follows.
- The Data seed is an APFS container placed as is in RamBlock's disk0. There is no partition scheme.
- Because of this, there is no IOMedia holding the volume UUID. APFS checks the UUID when mounting (disk1s1).

In v20 this display was changed to `raw APFS container on disk0`.

## Changes in v20
1. Increased `owned_memory_size` in `board.toml` from 0x10000000 to 0x17000000 (368 MiB).
   - Only the payload's ADT changes. The FD and loader are the same.
   - The window runs from 0x4b27c000 to 0x6227c000. Of the free area 0x4b001000 to 0x66f00000, 76 MiB remains (sirius leaves about 70 MiB).
2. Added `sheng-lite=1` to the menu. It stops the 21 jobs (network, iCloud, photos) in the list in sirius's `BootWatchdogPolicy.c`.
3. With `gen20.py`, added the following lines to the ring.
   - A `mem:` line every 10 seconds: free, active, inactive, wire, avail, crit, compressed (in units of 4 KiB pages. Confirmed on QEMU s0: free 73399 + wire 20721 = 368 MiB. The C comment in the patch wrongly says 16 KiB, to be fixed in v21), the jetsam count, and the exec count.
   - `exec pid=N name` on every exec (limited to 1000 lines).
4. Fixed the K-ufs8 display ((c) above).
5. STOP is 600 s.

## What was produced
| Item | sha256 |
| --- | --- |
| Full image for the device `stage2b-out/loader-payload-boot_a-full-v20.bin` | `2ce3dad41e475c8cc5f2910dcfccb461afabc2398f6ebad55fa3259d06a83906` |
| Payload `stage2-out/payload-v20/payload.img` | `6622b64c…` (ADT darwinboot-memory-size is 0x17000000) |
| Kernel `stage2-out/kernel-v20/kernel.macho` | `dd65a156…` |
| Loader, FD | same as v19 (`a9f7e4cd…`, `5a4e077a…`) |

Test results:
- Host tests: all 57 items passed (`stage2-out/payload-v20/tests-v20.log`).
- verify_candidate: ALL PASSED. The kernel size after inflation is 43,209,984 bytes.
- QEMU s0: PSCI reset at t=64 s. `mem:` lines appeared every 10 seconds.

## What to look at on the device
- DarwinBoot: `args pa … window 0x17000000 bytes` should appear.
  - On failure, the screen shows `NO WINDOW … BIG RUN` and stops. The watchdog before K1 in the v10 FD is still 0x81, so a manual restore may be needed.
- `mem:` lines: whether avail stays below crit. Whether the jetsam count keeps rising.
- SpringBoard and backboardd: whether they survive without being killed. Check on the `exec pid=` lines that they are not being restarted repeatedly.
- K-ufs9: how cmds grows (v19 was about 5,800 per second).
- What comes next: keybag (`systembag.kb`), `IOMFB default_fb_surface`.

## Long-term measures
Put DRAM above 4 GiB in the FD's memory map, and use a larger window or DarwinBoot's free-range table (sheng's `owned_memory_outside_ranges`). This is a change to the boot flow, so it needs review.
