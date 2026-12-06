# Preparation for v43 (reviewer's second v42 review, points 1, 3 and 5)

2026-12-02. Built after the result of the v42 run (m8g, normal for 600 s) arrived. The result is in §9. The device was not touched. Nothing was pushed.

## 1. Premise
- reviewer's v42 rev 2 review (the last block of `notes/cpu/v42-reviewer-review2.txt`):
  - One run of the default m8g is allowed. m8f is not allowed even once.
  - 2, 4 and 6 are resolved. 1, 3 and 5 remain.
- The kernel tree changes (see below), so the name is v43. In v42 the kernel tree was not changed, so there is no gen42.

## 2. Point 1: hand-over of screen ownership
**Problem (rev 2)**
- `initialize_screen()` inside `PE_initialize_console(…, kPEDisableScreen)`, called in take-over, finally calls `boot_progress_bind()` (`video_console.c:3058`). This is `hakios_bp_bind()`.
- As a result, the console's Device VA was set again on the `hk_fb` that yield had just detached, and even redrawing was done. This call was also confirmed in the disassembly of the shipped kernel.

**Kernel** (`gen43.py`; applied to make-hakios-ramoops-console.py after gen41)
- Added `hk_fb_owner`:
  - 0: the on-screen log may draw
  - 1: handed to the iOS display while holding hk_lock (nothing is drawing)
  - 2: handed over without getting hk_lock within 50 ms (hand-over failure)
- `hakios_screen_yield()` records this value under hk_lock when it detaches hk_fb.
  - It may go from 2 to 1 only while the display has not yet read the value.
  - If it is already 1, do nothing, because prepare_scanout is called every frame.
- `hakios_bp_bind()` refuses under hk_lock if the owner is not 0. It counts the refusals and writes one line to the ring only the first time.
- `hakios_screen_owner()`: returns the owner to the display. It records "has been read" at the time of the first read.
- What was tried: gen43 was applied to a copy of the make script and the diff was confirmed to be as expected. The kernel has not been built yet.

**Display** (`make-gopfb-v43.py`; made from v41's copy; includes the contents of v42 rev 2)
- `bootMapping` stays uncached (Device), as in v41. Until take-over, all paths use it.
- The WC map is created separately as a second one (`gFcMap`) and checked with AT S1E1W.
- Take-over is done once, right after the first successful prepare_scanout and before writing to gFcMap.
  1. Check that `hakios_screen_owner()==1`. From then on the on-screen log cannot reattach.
  2. Stop the video console with `kPEDisableScreen`. The last bind is refused thanks to 1.
  3. After checking that the owner is still 1, switch the thumbnail reader.
- Only after these 3 are done is `gFcTaken` set. From then on, all write paths (blank, half, scalar, diff, fast) use gFcMap through `hkScanoutVA()`.
- If 1 or 3 fails, it is treated as a "hand-over failure", WC is never used again, and the v41 Device path continues. The attributes stay aligned with the console's and thumbnails' accesses.

## 3. Point 3: return nothing until the helpers' stop is confirmed
- It waits for helpers up to 250 ms. Past that, it keeps waiting up to 1 s in total (counted as late).
- **Only when busy=0 is confirmed** does it retire that frame and start the next transfer.
- If it cannot be confirmed after 1 s, the experiment is ended as follows:
  - Stop the display (`gFcHold`: kickOnce transfers nothing from then on).
  - Do not retire that swap.
  - Keep the source map forever.
  - So the surface is neither returned nor overwritten by a new transfer.
  - Ask the kernel for a STOP (`hakios_request_stop`, gen43.py). At the next tick (within 1 s), pulse calls `hk_exit` at the same place as the other deadlines. From the STOP line, hold, PSCI SYSTEM_RESET, to the TOPRGU backstop, the existing paths are unchanged.
- Why it goes as far as STOP rather than "only stopping the display": a stuck helper might later write into the scanout buffer. Continuing measurement in that state is meaningless.
- The STOP comes before the family's 5 s timeout (cancelSwapsAfterTimeout). gFcHold is not cleared by cancel either.

## 4. Point 5: the INTID operand
- `asm-audit-diff.py`: Rid in selfprobe's `add R, Rorr, Rid, lsl #24` must be the probe's 0–15 loop variable. The check has these 3 parts, and FAIL if it is xzr.
  - The definition reaching Rid is `add Rid, Rid, #1`
  - Its input is `mov Rid, #0`
  - Right after it there is `cmp Rid, #0x10`
- "x9 at selfprobe+0xb0 changed to xzr" was added to the negative tests (2 items: SGI1R and SGI0R).
- The result on the v42 rev 2 disassembly is in §6.

## 5. Other
- `v43-display-probe.py`: the same as v42 rev 2, with only the K-fc display changed (take-over 1 / 2 / 3, late helpers, scalar-path).
- ArmCpu stays `make-armcpu-v42.py`.
- The menu will be the same as v42: default m8g, m8f not a default. To be decided after seeing v42's run result.
- The 4 display files (ArmCpu, NativeLegacyDisplay, LegacyDisplayProbe, Tb375fcTouchDiag) were made from v41 and compiled with the same commands as the build. All 4 rc=0.

## 6. Audit check (on the v42 rev 2 disassembly)
- The fixed `asm-audit-diff.py --expect v42` is ALL PASS.
  - selfprobe's SGI value can be traced from these definitions: `+0x60` (mov x9, #0), `+0xa4` (add x9, x9, #1), `+0xa8` (cmp x9, #0x10), `+0x80` (ORR).
- All 14 negative tests are as expected.
  - The 2 new ones (x9→xzr at selfprobe+0xb0, SGI1R and SGI0R) FAILed: `INTID operand xzr … is not the 0..15 loop variable`.

## 7. c4's timer interrupts (v42 run 1: c4 had 10.52 million, 98 % of them within 100 µs; the interrupted thread was tid 198 of pid 0)
**What was found: ArmCpu leaves `cpu_idle_latency` at 0**
- When ArmCpu registers a core (`ml_processor_info_t`), it does not set `powergate_latency`. So `cpu_idle_latency` stays 0.
- Then `ml_delay_should_spin()` (`osfmk/arm64/machine_routines.c:2480`) always returns FALSE.
- So `IODelay(n)`, `delay()` and `IOSleep()`, however short, become `assert_wait_deadline(clock_delay_until)` and `thread_block` (`osfmk/kern/clock.c:1584–1600`). One timer interrupt occurs per wait.
- The thread recorded as interrupted is usually that core's idle thread or similar, not the one that was waiting.

**Short waits in our own drivers** (as of v43)
| Place | How it waits |
|---|---|
| `package/Tb375fcTouchDiag.cpp:126–138` | Waiting for the touch SPI transfer to finish. Repeats `IODelay(1)` for up to 20 ms. Runs on every report read (the thread wakes every 5 ms). **The top candidate.** |
| `package/Mali/Mali.cpp:2302–2304` | MaliClient::fenceWait. For the first 200 µs, `IODelay(10)` 20 times, then `IOSleep(1)`. |
| `Mali.cpp:93, 154–162` | `IODelay(10)` / `IODelay(20)` loops (lock bits etc.). |
| `package/Mt6897GpuPower.cpp:86, 101, 300` | `IODelay(50)` / `(100)` / `(1000)` loops. Only at start-up. |
| Touch thread (`IOSleep(5)`), fbThread (`IOSleep(3)`, `(200)`) | Period of 1 ms or more. Few. |
| Display (`IOSleep(1)` in `prepare_scanout` up to 50 times, `IOSleep(1)` in take-over) | Rare. |

**What the v43 diagnostic will confirm** (kernel gen43.py, one K-tmr line per core)
- `thread_timer_expire()` counts, per core, the waits that ended at their deadline. Of those, it also counts the ones from `clock_delay_until` (IODelay / IOSleep).
- Once every 256, it records the thread being woken:
  - tid
  - wait event
  - 10 return addresses of the saved kernel stack (from machine.kstackptr's fp/lr, following only within that stack's range)
- The package prints these with the slide subtracted. It also prints the slide-subtracted address of `clock_delay_until` once.
- If the return addresses are symbolized with the unstripped kernel, we can tell who is calling IODelay.

**Candidate fixes** (not included in v43; to be decided after the results)
- (a) Set `powergate_latency` in ArmCpu so that short delays spin.
  - Apple's CPU driver sets the value from the ADT.
  - But the rtclock idle decision (`rtclock.c:341, 423–427`) also changes, so a review is needed.
- (b) Change the touch SPI wait from `IODelay(1)` to a spin (`machine_delay_until`) or a completion interrupt.

## 8. Addendum to point 1 (kernel)
- `gen43.py` also adds the records of §7 to `thread_timer_expire` in `osfmk/kern/sched_prim.c`.
- The kernel tree is **`c14a240`** of `hakios/v43-smp` (on top of a1050ce; +95 lines in pe_init.c and sched_prim.c).
- The earlier `75d9a1b` is not used. `CAST_EVENT64` was not visible in sched_prim.c and it did not compile. It was fixed to `(event64_t)(uintptr_t)&clock_delay_until` and rebuilt.

## 9. Build result (2026-12-02)
- Commit: device repo **`3a5b624`** (on top of 47fb33e). The kernel tree is `c14a240`.
- **Detour during the build**
  - The first build failed compiling sched_prim.c (`CAST_EVENT64`). That left a state without `sched_prim.o`.
  - Then the next build stopped at the libpthread-kernel stage with "`_thread_block_parameter` not found". This stage gathers names from XNU's objects and matches them, and runs before XNU is compiled, so it cannot get out by itself.
  - So a temporary `sched_prim.o` defining only those names was placed, with its date set to the year 2000. The name matching passes, and since the source is newer, make recompiles the real one.
  - After the build, it was confirmed that it had been replaced by the real one (489,592 B, containing `hakios_texp`).
- Kernel `286181cecb7371f7a00181e1d9ce6844e50836ed19d4d1551fcba1a8d5dba970` (log 163-kernel-v43, rc=0). Kernel inside the payload `20119452…`.
- payload `a67c66a07c9202ade31a64972eaa208141ecbaa0a074be5661e4472c8d06bc43` (2,573,312 B free).
  - The menu is the same as v42 (24 entries, default m8g).
  - Confirmed that the new strings (K-fc, K-tmr, `re-attach refused`, `STOP requested: `, `fast-copy helper not stopped`) are present.
- Candidate (`116-candidate-v43.sh`, FD v21, loader `a9f7e4cd…` unchanged):
  - full `1c517a59d8c4f32ba616fff40fc7a9f3664aa512d66e1ab68e7fa91c9cae9751` (`stage2b-out/loader-payload-boot_a-full-v43.bin`)
  - img `7783c883673402dca97c631cd218e62619f54d1873e1e6a8ef5a38b22b6c36da`
  - verify_candidate **ALL PASSED (72)**. The expanded kernel is 53,311,120 B (limit 54,231,360 B).
- `asm-audit-diff.py --seq … --expect v42`: **ALL PASS**. All 14 negative tests are as expected on the v43 disassembly.
- Checks on the shipped kernel:
  - In the NEON loop (`fcBand`), the destination, source and end pointers are x12, x13 and x15.
  - `fcPar` contains AT S1E1W.
  - `thread_timer_expire` contains the recording code.
- **How to read it on the device** (K-tmr, shot 0/7/8):
  - If c4's `expiries` is close to the interrupt count and most of it is `delay`, the IODelay / IOSleep timers are the cause.
  - If `woken tid` and `bt` are symbolized with the unstripped kernel, the callers are revealed. The address of `clock_delay_until` appears in the first K-tmr line.
