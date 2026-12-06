# Evidence and hypotheses for the page-swipe hitch (60 to 105 ms) (2026-12-03, read only)

Logs examined: v90o, v90b (main). v89, v88b and v84 are supporting. The device was not touched.
The symbolication tools and output are in `notes/display/hitch-sym/`.
- `dsym.py`: symbolicates DSC addresses.
- `ksym.py`: symbolicates kernel addresses.
- `annot.py`: annotates K-freeze.
- `nondsc2.py`: estimates the base of images outside the DSC.
- `dtr.py`: analyzes K-dtr.
- `v90.txt`, `v89.txt`: annotated dumps.

## 0. Things confirmed as a premise (3 facts that change how to read it)
1. **`st 0x4` (TH_RUN) does not mean "running on a CPU".** It also includes being on a run queue.
   - pc / lr are the user registers from **the last time the thread entered the kernel** (`hk_dump_tasks` and `get_user_regs` in `task.c`).
   - So for a thread that keeps running in user space, pc can be several ms stale.
2. **Some of the halt dumps are not hitches.** The condition is "no 45 ms frame arrives after a 16 ms interval". This condition also holds in **intervals where the screen does not change** between the page stopping and the next touch.
   - Dump 2 of v90o is at 160.991 to 161.002 s, right before swipe 1. All SpringBoard threads are waiting in mach_msg.
   - Dump 3 of v90b has the same shape.
   - 2 of the 7 were false alarms.
3. **The per-second max of `K-flip: sec` is the maximum of three kinds of intervals.**
   - (a) A real stall right after the finger is lifted
   - (b) The gap from the end of the animation to the next touch (not a hitch)
   - (c) From the start of the touch to the first scroll frame
   - We confirmed all three in v84 and v88b, which have per-frame K-flip lines (§1).

## 1. Timeline (v84 / v88b with per-frame lines, and the pass times of v90o)
The swipe synthesis is 26 frames at 10 ms intervals (about 250 ms). The touch lasts from t0 to t0+0.26 s.

| Interval | v84 | v88b | v90o (pl / K-tl) | Kind |
|---|---|---|---|---|
| Contact of swipe 0 | 160.002 | 160.001 | 160.006 | |
| Frames every 16.6 ms | to 160.331 | to 160.331 | | normal |
| **Stall A (+70 ms after release)** | 160.331→160.444 **104.8 ms** | 160.331→160.447 **108.8 ms** | K-tl is blank for 160.07 to 160.386. **Dump 1 (SpringBoard main is TH_RUN)** | real stall |
| Heavy frames after the stall (hd 13 to 16 ms, interval 20 to 29 ms) | 160.47 to 160.67 | 160.48 to 160.68 | chain of 8 MiB BOs | GPU is heavy (known) |
| Light tail (hd 3 ms) | to 160.940 | to 160.940 | 160.966 to 160.991: 21160 KiB vm_map at 2.6 ms ×2 | normal |
| **Gap** | 160.940→161.005 62.8 ms | 160.940→160.998 55.8 ms | **Dump 2 (everyone is waiting)** | not a hitch |
| Contact of swipe 1 | 161.005 | 161.000 | 161.002 | |
| **From contact to the first scroll frame** | 161.005→161.080 **75.3 ms** | 160.998→161.063 **64.9 ms** | (the pl window starts at 161.068) | latency (c) |
| Steady | 16.6 ms | 16.6 ms | cb465 to cb493, GPU 1.2 + 0.6 ms | normal |
| **Stall A (+40 ms after release)** | outside the window | outside the window | 161.303 of cb493 → 161.351 of cb495 (**about 48 ms, dump 3: SpringBoard main is running UIKit**). Then inside the encode of cb495 a 23576 KiB bo_create takes 17.3 ms and 12.4 ms (first time only) | stall + BO allocation |

- The max of `K-flip: sec` shows stall lengths in **steps of almost exactly 16.7 ms** (common to v90o / v90b / v88b / v84).
  - There is a pair 61.2 to 62.4 and 78.2 to 80.2, and a pair 75.4 to 76.8 and 91.1 to 92.8, each differing by about 16.7 ms.
  - Interpretation: SpringBoard's work misses N display-timer ticks (16.67 ms), and is then drawn on the next timer. **The timer itself is accurate** (in the K-dtr unlock window the A intervals are a uniform 16.6 to 16.8 ms).
- The same value appears for every swipe (±0.5 ms). It looks like a **fixed amount of work**, not random scheduling jitter.
- Other logs in the same window: no jetsam, launchd or memory pressure (avail about 730 to 840 thousand pages). Peak temperature 54.5 °C. DRAM is at OPP0 (8533 Mbit/s). HID is +27 per swipe, nothing missing.

## 2. Symbolication
- DSC: the 21H461 SystemOS cryptex (`/mnt/i/hakios-build/ipsw-21H461/044-76034-038.dmg`) was mounted read-only into WSL with apfs-fuse (`/tmp/cx1`).
  - The 52 subcaches and the `.symbols` (local symbols) could be read as is. LZBITMAP was not a problem.
  - UUID is 590d839a…, 3354 images. The CoreFoundation base is 0x187e71000, matching the earlier value.
- slide: `mach_msg2_trap` is at 0x1cb780b50, and the svc return address is +8. It was derived from the pc (ending in b58) of waiting threads.
  - v90o: 0x24dc000
  - v90b: 0x12b54000
  - v89: 0xb0bc000
  - v88b: 0x14e18000
  - v84: 0xabd4000
  - Cross-checked with psynch_cvwait+8 and others, and they match.
- Kernel: used `mach.development.bcm2837.unstripped` built at 18:52 (the v90 line). vm_kernel_slide is 0.
- Addresses outside the DSC (0x104xxxxxx): the pc / lr of backboardd tid 902 was matched against the function start table of `NativeMaliMetal`.
  - With base 0x10417c000 it holds that "the target of the BL at lr−4 is the start of the function containing pc". There is also a second candidate, and the Rust part has lost its symbols, so this remains an **estimate**.

### SpringBoard main thread (tid 484)
| Dump | Interval | pc / lr at the last kernel entry | Was it on a CPU (from the interrupt pc on the same core) |
|---|---|---|---|
| v90o-1, v89-1 (stall A of swipe 0) | 160.3x | `_mk_timer_arm+8` / `CoreFoundation __CFArmNextTimerInMode+0x1e4` (re-arming the run loop timer; same in both) | cpu 5 has no interrupt for 9.4 to 3.4 ms after this call. After that the user pcs are `ChronoServices -[CHSWidgetMetrics isEqual:]`, `QuartzCore CA::Render::Timing::~Timing` and `pthread_mutex_lock`. → It reads as having kept executing user code |
| v90o-3 (stall A of swipe 1) | 161.30 to 161.35 | `UIKitCore -[_UITintColorVisitor _prepareToVisitView:changedSubview:previousWindow:previousSuperview:]+0x37c` (tint propagation when moving a view to a different parent / window) | The same pc also appears in the interrupt pc of cpu 6 (about 6 ms earlier). **Running UIKit on a CPU** |
| v89-3 (same position) | | `UIKitCore -[UIViewController _nonModalAncestorViewControllerStopAtIsPresentationContext:]` ← `_rootAncestorViewControllerInWindow:` | Walking the view controller hierarchy |
| v90b-2 (swipe 0) | | `__kernelrpc_mach_vm_deallocate_trap` (freeing memory) | |
| v90b-4 (swipe 1) | | `close+8` ← `Foundation _NSReadBytesFromFileWithExtendedAttributes` (**a synchronous file read on the main thread**) | Right after on the same core: `UIKitCore _UIPanGestureRecognizerCommonInit`. cpu 0: `-[UIView _updateSafeAreaInsets]` |

**Summary**: during stall A, SpringBoard's main thread is **building the view hierarchy**.
- Specifically: re-attaching views to a window (tint / VC propagation), creating gesture recognizers, updating safe areas, comparing widget metrics, and a synchronous file read.
- This fits the shape of "when the page changes, create or re-attach the views of the icons and widgets of the neighboring page".
- Image decoding (ImageIO / AppleJPEG), CoreText, CA commit, malloc or lock spinning, and dyld / objc initialization **do not appear in the samples** (objc_msgSend and malloc are mixed in at ordinary rates).

### backboardd
| Dump | Thread | pc / lr |
|---|---|---|
| v90o-1 | tid 862 pri 55 | `CoreGraphics __CGColorSpaceCreateITUR_2020_sRGBGamma_block_invoke+0xfc` ← `_dispatch_client_callout` (the first creation in dispatch_once. A one-time cost) |
| v89-1 | tid 815 pri 55 | `__bsdthread_ctl` ← `_pthread_set_properties_self` (QoS change) |
| v90o-2, v89-2 | pri 37 | `__psynch_cvbroad` ← `pthread_cond_broadcast` (waking workers) |
| v90o-3, v89-3, v90b-4 | pri **93** | `mach_msg2_trap` (send/receive of the render thread. Ordinary as a way of waiting) |
| v90b-3, v90b-4, v84 | tid 902 / 1093 pri 37 | Outside the DSC. Estimated to be inside NativeMaliMetal (metal2vulkan). In v90b-4 on an **E core (cpu 1)** |

### Per-core interrupt pcs (7 dumps of v90o / v90b × 8 cores × 8 entries)
- The most frequent is `_machine_idle+0x100` (return from WFI). In every dump, **3 to 5 cores were idle within the previous 1 to 10 ms**.
- Second is `ml_set_interrupts_enabled+0x50` (the normal place where a pending interrupt is taken right after interrupts are enabled).
- Lock contention is only isolated cases.
  - `hw_lck_ticket_contended`: 3
  - `hw_lock_lock_contended`: 1
  - `lck_spin_lock_grp`: 2
  - `lck_rw_*`: a few
  - None continue on the same core. **There is no sign of kernel spinning or of being stuck waiting for an IPI**.
- Heavy kernel paths that stand out: `pmap_update_cache_attributes_locked`, `vm_page_grab_options`, `pmap_enter_pte`.
  - They appear in v90o-3 and v90b-4. They correspond to creating a 23 MiB BO (17.3 ms and 12.4 ms), changing cache attributes page by page.
- `hakios_prz_write`: the dump's own printing (2 to 6 ms).
- `hostAwait(UfsSlot)`: waiting for UFS. Seen only in v90b-1 (the dump of 30 seconds without a submit).
- The user-side interrupt pcs contain many background daemons (PowerlogLiteOperators' PLBatteryAgent, CalendarFoundation, SafariCore, CoreServicesStore, HangTracer, RunningBoard, Biome, IMFoundation). They run on idle cores, however.

## 3. Structural checks
| Check | Result | Basis |
|---|---|---|
| The UI thread is on an E core | **Ruled out** | SpringBoard main is type 2 (P, cpu 4 to 7) in all 7 dumps. No change with v90b (hsch=1) either. Only the pri 20 background and backboardd's pri 37 workers are on E cores |
| The CPUs are saturated and work is kept waiting | **Leaning to ruled out** | Multiple cores are idle in every dump. The 10-second average idle is 58 to 85 % on P and 80 to 89 % on E. The stall is serial work of one thread |
| IPI storm | **Ruled out** | In the 10 s during a swipe (pulse 140→150) IPIs are 13.3k/s (c4 4.3k/s is the largest). Timer interrupts are about 600 to 960/s on P. Even at a cost of about 10 µs, that is a few percent |
| Kernel lock spinning | **Ruled out** | Isolated cases only, as above |
| Timer granularity (10 ms) | **Irrelevant** | 10 ms is the period of the synthetic touch (htsyn). The kernel is tickless, and there are intervals of 9 ms without an interrupt on one core. The `delay` in K-tmr is a count of IOSleep / IODelay, not a count of delays |
| Software vsync (sheng-vsync=60) | **The timer is not used** | `K-disp2 vsync 60 Hz events arm 0 tick 0`: no vsync client has ever been registered. CA runs on the refresh interval it was told (1/60) and its own timer. The interval is accurate at 16.6 to 16.8 ms. This is why the stall lengths come in 16.7 ms steps (quantization, not the cause) |
| Exposing variable refresh | **A small unconfirmed suspicion** | Without sheng-vsync-fixed, a maximum interval of 1/24 s (range 24 to 60 Hz) is exposed. It could affect CA's frame-rate choice. However, steady state is 60 Hz, so priority is low |
| Periodic small delay | New finding (small) | In the unlock K-dtr, **one frame every 171 ms is 21 ms** (+4.3 ms). The cause is unknown. Separate from the 60 to 105 ms of page swiping |
| First 23 MiB BO allocation | Real (about once per run) | 17.3 ms and 12.4 ms at v90o 161.37. `pmap_update_cache_attributes_locked` takes about 3 µs per page |
| CPU clock | Note | P is 2.4 to 2.5 GHz (upper limit 3.2 / 3.35 GHz), E is 1.7 GHz (hperf=7) |

## 4. Ranking of hypotheses
1. **SpringBoard's main thread synchronously builds the view hierarchy at the page switch (right after release) and at the start of a touch (about 45 to 75 ms). It is quantized into 3 to 5 display-timer ticks, giving 61 / 75 / 78 / 92 ms.** (most likely)
   - Support:
     - In the 3 samples of stall A (v90o-3, v89-3, v90b-4) the main thread is in UIKit view moves, VC propagation, gesture creation, and file reads. After that, v90o-1 and v89-1 also run user code (ChronoServices, CA).
     - The same length at every swipe, in 16.7 ms steps.
     - The GPU is idle.
     - Other cores are free.
   - Possible counter-evidence: TH_RUN includes being queued, so "time spent running" and "time spent kept waiting" cannot be told apart. §5 item 1 settles this.
   - On "is a modern CPU really this slow": the iPad home screen also creates the views of the neighboring page's icons and widgets on the main thread. The A715 at 2.4 GHz has considerably lower per-clock performance than Apple's P cores. Even so, more than 50 ms is long, and there may be **extra work compared with a real iPad**.
     - It reads the same file every time (v90b-4).
     - Widgets are not cached and are rebuilt every time (ChronoServices. This may relate to the white widgets problem).
2. **Because widgets (ChronoServices / WidgetRenderer) are not working properly, SpringBoard rebuilds or retries widget views every time it shows a page.**
   - Support: isEqual of CHSWidgetMetrics in v90o-1. `WidgetRenderer_` called Mali 0 times (K-z5 NO CALLS). There is the known bug that widgets are white.
   - Unconfirmed: whether the same stall happens between pages without widgets has not been looked at yet.
3. **First large BO allocation (23 MiB, 12 to 17 ms ×2, kernel cache attribute changes).** Once per run, and only a part (about 30 ms) of the 105 ms at 161 s in v90o. It is not the cause of the per-second hitch.
4. **The scheduler is not running SpringBoard's runnable main thread (a miss).** Weak.
   - Support: TH_RUN, and the last core goes idle right after (cpu 5 in v90o-1, 59 µs earlier).
   - Counter-evidence: on the same core, user code ran in the preceding few ms. No difference with v90b (hsch=1). In other dumps it is on a CPU (v90o-3).
5. **vsync / timer / IPI / kernel locks.** Leaning to ruled out by the numbers above. The quantization is normal behavior of CA's timer.

## 5. Next cheapest checks (log only, payload)
1. **Add to the halt dump whether SpringBoard's main is "on a CPU" and its cumulative user / system time.**
   - What to take: `thread->runq` or `processor->active_thread`, `timer_grab(&thread->user_timer)` / `system_timer`.
   - Take it twice: at the start of the stall (when no frame has come for 20 ms) and at dump time.
   - Judgment: if the cumulative time grew by roughly the real elapsed time, hypothesis 1 (CPU bound). If it hardly grew, it is waiting (hypothesis 4, or I/O).
2. Within the same stall, take the main thread's pc / lr 8 to 10 times, every 5 ms. If it is running in user space, get the current pc with an IPI (`get_user_regs` is stale).
3. Do not emit a halt dump in intervals where the screen does not change. Add to the condition "there was HID in the previous 200 ms" or "CA is still animating".
4. An A/B with `hperf` from 7 to 15. See whether the stall length shrinks by one step of 16.7 ms.
5. Compare the stall between a widget page and an icon-only page (change the swipe position with htpg).
