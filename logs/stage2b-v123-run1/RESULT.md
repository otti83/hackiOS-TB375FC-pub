# v123 (2026-12-06): final demo run

[English below](#english)

- Image: same kernel and plugins as v121b (everyday-use candidate: pipelines pre-created). The only boot-arg change from v121b is `hfb=8` -> `hfb=1` (take screen thumbnails at every point) (998 B)
- Write: boot_a, readback verification OK. After the test it was restored to v114p (MATCH)
- No human touched the device. Synthetic input only (`htsyn=150`, `htpg=20`)

## Results
| Time | What happened | Evidence |
| --- | --- | --- |
| 2 s | **All 8 cores started** (`K-smp: all 8 CPUs online: processor_avail_count=8 ArmCpu running=8`) | pmsg |
| 150 s | Unlocked by a synthetic swipe (this log was pushed out of the ring, but from 165 s on it is the home screen) | shots/shot12, shot3 |
| 160-179 s | **20 home-screen page swipes** (one per second, back and forth). 46-51 frames per second; average frame interval including the waits between swipes 18-23 ms; display offer->done at most 11.3 ms | `K-flip: sec` |
| 210 s / 267 s | Home screen (icons, Dock, wallpaper) | shots/shot3, shot4 |
| 270 s | Synthetic swipe from the bottom edge -> app switcher (thumbnails are white: known open issue) | shots/shot5, shot6 |
| 300 s | STOP at the observation time limit -> PSCI SYSTEM_RESET -> automatically back to Android (bootreason reboot, expdb empty) | collect.txt |

- The frame numbers are from K-flip (per-second aggregates, including the waits between swipes). A precise measurement of only the drawing time (`mali-timeline=1`)
  was done in v117a: page swipes run at 60 fps while drawing ([../../docs/knowledge/home-fps-60-already.md](../../docs/knowledge/home-fps-60-already.md)).
  This time the boot args are close to the 1000 B limit, so the timeline could not be added.
- Thumbnails before 150 s (lock screen) did not survive because the pmsg ring (512 KiB) overflowed.
- Images: `shots/*-x8.png` (96x60 thumbnails enlarged 8x; created with `python tools/fbshot.py`)

## English

- Image: the same kernel and plug-in as v121b (the everyday candidate with pipeline pre-creation). Boot-args differ only by
  `hfb=8` → `hfb=1` (screen thumbnails at every point), 998 bytes
- Written to boot_a and read back (match). Afterwards boot_a was restored to v114p (MATCH)
- Nobody touched the tablet; only synthetic input (`htsyn=150`, `htpg=20`)

| Time | What happened | Evidence |
| --- | --- | --- |
| 2 s | **All 8 CPUs online** (`K-smp: all 8 CPUs online: processor_avail_count=8 ArmCpu running=8`) | pmsg |
| 150 s | Synthetic unlock swipe (that line was pushed out of the ring, but from 165 s on the home screen shows) | shots/shot12, shot3 |
| 160–179 s | **20 home-screen page swipes** (one per second, back and forth). 46–51 frames per second, mean frame interval 18–23 ms including the pause between swipes, display offer→done at most 11.3 ms | `K-flip: sec` |
| 210 s / 267 s | Home screen (icons, Dock, wallpaper) | shots/shot3, shot4 |
| 270 s | Synthetic swipe from the bottom edge → app switcher (thumbnails white: known open problem) | shots/shot5, shot6 |
| 300 s | STOP at the observation limit → PSCI SYSTEM_RESET → back to Android by itself (bootreason reboot, expdb empty) | collect.txt |

- The frame figures come from K-flip (per-second totals, including the pauses between swipes). The precise drawing-only measurement
  (`mali-timeline=1`) was done in v117a: page swipes run at 60 fps while animating ([../../docs/knowledge/home-fps-60-already.md](../../docs/knowledge/home-fps-60-already.md)).
  This run had no room left in the 1000-byte boot-args for the timeline.
- Thumbnails before 150 s (lock screen) were lost: the 512 KiB pmsg ring overflowed.
- Images: `shots/*-x8.png` (96x60 thumbnails scaled 8x by `python tools/fbshot.py`)
