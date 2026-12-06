# The v57l freeze (after a few swipes by hand on the device): reading the log

Read-only analysis. The target is logs/stage2b-v57l-run1/run-records.txt. The boot args are v55w's `mali-sched-wait=1` plus `mpl=1` (without `mq=1`).
Times are on the touch / mali clock (seconds since boot). The t= of K-ufs9 / mem is 30 s smaller than that (for example mem t=210 s = 240 s).

## 1. Timeline of real touch (converted from the K-touch3 reports: t ≈ 31 s + reports / 133.9)
| t | reports | contacts | frames / hid | dropped | spi-err |
|---|---|---|---|---|---|
| 190 s | 21349 | 0 | 0 | 1274 | 1 |
| 200 s | 22693 | 5 | 261 | 1567 | 1 |
| 210 s | 24031 | 20 | 823 | 2041 | 2 |
| 220 s | 25371 | 23 | 946 | 2157 | 2 |
| 230 s | 26712 | 23 | 946 | 2241 | 2 |
| 240 s | 28012 | 23 | 973 (+27 from the synthetic swipe) | 2333 | 3 |

- A finger actually touched for about 30 s from 190 to 220 s. There were 23 contacts and 946 frames were handed to HID. After 230 s there was no real touch (the user stopped, or gave up because the screen froze).
- The synthetic swipe (240.0 s, 26 frames) was handed to HID as 27 frames. That is, the HID hand-off from the kernel touch driver stayed alive to the end.
- The finger coordinate lines of K-touch2 (73 lines) line up in 200 to 220 s. The first `K-touch2: 1 finger id 1 x 59 …` is a horizontal swipe from the left edge.

## 2. Display and GPU: no frame since 205.42 s
- `mali: user: status` (printed at 240 s) is `c335/0 d335`, and the latest K line is **K335: t=205.421 s**. That is, backboardd's last GPU commit was at 205.42 s, and not a single one was added even after the synthetic swipe at 240 s.
  - c335 and d335 have the same value, so everything that was committed has completed. A GPU job did not hang.
  - Just before 205 s it is heavy: K326 to K334 are rp8 to 9, dr92 to 93, kpx 160 to 170 thousand (about 3 times the screen), ctc 75 to 122 ms, st 40 to 80 ms (queue of 4 to 5 frames). But all of them completed.
- K-disp2 (shot 0, about 230 s): generations 167 = GPU swap 166 + blank 1. cancelled, dropped, failed, stale and offer-unknown are all 0. There is no dangling swap on the display driver side.
- Why there are only 2 K-flip lines: per-frame lines are printed only after the first synthetic swipe (240 s) opens the window. No frame arrived during the window, so there are no lines. This itself is evidence of "no frames after 240 s".
- The `mpl=1` lines (per-pass log, window is synthetic swipe +0.8 to +3.0 s) are also zero. Not a single render pass ran.
- The K-fb thumbnail (about 230 s) is the frozen screen as it was.
- There are no error / fail / timeout / fault lines for mali user. There are no kernel-side `gpuFaultScan` or stall lines either.

## 3. backboardd / SpringBoard neither crashed nor restarted
- `exec pid=`: the last were the launch of a group of subscribers (remotemanagementd, PasscodeSettingsSubscriber and others, about 27) plus Spotlight and sbd during 170 to 200 s. execs=468 is unchanged from 190 s to 300 s. There is no restart of backboardd / SpringBoard (no new pid).
- jetsam=1 is fixed from 30 s, with no new kills. mem is stable at about 263000 free pages.
- The 10 'watchdog' lines are all UEFI / XNU TOPRGU and boot-time watchdogd lines, not a hang report during the run. The 4 'hang' lines only matched boot-arg strings (hakios-hold and so on).
- CollectionsPoster's `mem t:` lines keep appearing every 10 s until 300 s. User processes are running. The CPU is 85 % idle, smp is also normal. The kernel was healthy up to the 300 s STOP.
- In other words, neither backboardd nor the kernel is dead. **The render server has stopped producing frames** (blocked, or input is not reaching it).

## 4. Is the touch side the cause: no
- `dropped` keeps growing from 19 to 1274 over 40 to 150 s without touch (contacts 0). It is a background counter that rises by about 20 to 100 every 10 s even before real touch, and is unrelated to the freeze.
- spi-err had its first at 181 s (at rest before touch), the second at about 210 s, and the third at about 240 s. After the freeze at 205 s, it jumps from 13 to 64 after 260 s. It is not the cause of the freeze; it is a degradation of the touch controller that started after the freeze (failures up to 2). Treat it as a separate matter.
- HID kept receiving 946 frames. The kernel side of touch kept working even after the frames stopped.

## 5. Most likely cause
**backboardd (or SpringBoard) stopped after a run of heavy frames (the page flip / app launch at about 205 s), and has processed neither later touches nor the synthetic swipe.** The stop is not in the GPU, the kernel or the display driver; it is on the user side.
- Evidence: commits stopped (205.42 s), all commits completed, all swaps completed, HID kept progressing in the kernel, the processes are alive, and there was CPU headroom.
- v57l is the first run to use `mali-sched-wait=1` for a long time with real touch. v55w (sched-wait=1) had only one synthetic swipe, and multiple swipes with real touch happened for the first time here. A state where the queue builds up to 4 to 5 frames ahead appeared in real use for the first time with sched-wait=1.
- A plausible mechanism (unverified):
  1. Because the render server commits ahead with sched-wait=1, the queue stays deep, and the presenter's NBWaitInFlight and completion waits contend with the render server's threads for locks (gInFlight, gCommitLock) and stop.
  2. The commits made ahead break the ordering of an IOSurface shared with another process (SpringBoard's snapshot), and the render server keeps waiting for a completion notification.
  3. Memory pressure from 22 to 23 MB buffers (backboardd holds 394 MiB, pool 31/32 granules, "14 have no free space"). However, mem is stable and there are no alloc failure lines.
- The possibility that it freezes independently of sched-wait=1 (on the HID delivery side, or SpringBoard itself) also remains.

## 6. Next cheapest steps
1. **A/B**: with the same build (v57l), return `mali-sched-wait=1` to `=2` and see whether it freezes with the same usage (10 or more real swipes). Only the payload boot arg changes. If it does not freeze, the cause narrows to sched-wait=1 (hypotheses 1 / 2).
2. **Add diagnostics for the moment of the freeze (log only)**:
   - Kernel side: if no frame arrives for 5 s but HID advances, print once the wait kind (wait_event, continuation, kernel stack) of all threads of backboardd / SpringBoard / hidd.
   - Plugin side: the time of the last commit, the number of command buffers remaining in gInFlight, and where the presenter / completion threads are waiting (WC line: the caller of waitUntil).
3. Things to fix first: the K-flip and mpl windows open at the synthetic swipe (240 s). To know the time of the freeze, either start the window at "the first real touch", or print one line every 5 s showing the progress of c / d / last commit.

---
# Addendum: information that it froze during home screen page swiping

## 7. What happened just before the freeze (200 to 205 s): first use of blur and a burst of new GPU resources
- **Mass creation of new pipelines.** mali user status (180 s → 240 s):

  | Item | At 180 s | At 240 s |
  |---|---|---|
  | vkpipe n | 58 | 82 (+24) |
  | cache miss | 6 | 52 (+46) |
  | total creation time | 84 ms | 158 ms (+74 ms) |
  | draw count D | 546 | 9072 |
  | render passes R | 106 | 709 |
  | full-screen-area draws F | 46 | 298 |

  - The new states include `downsample_blur_vert_lph / single_pass_blur_3_lph` (blur, 7.7 ms) and `fixed_vert_lph_spc / fixed_frag_lph_cph` (11.4 ms). These are blur-type shaders used for the first time by page swiping.
  - The degrade "copy the A8 texture every time" (shadowed-texture) appears 5 times, and a `dont-care-load-tiles` degrade also appears. The icon and label textures are copied every frame.
- **Many full-screen-size buffers were created in a short time.**
  - backboardd created 8 buffers of 22.6 to 23.6 MB in a row (reusing buffer numbers 472 to 616, 280 → 394 MiB alive). Off-screen surfaces of one screen (2944×1840×4 B = 21.7 MB).
  - After that a group of 8 MB buffers was created, and alive returned to 248 to 264 MiB. Allocation and release happen within a few ms to tens of ms.
  - SpringBoard also created a 5.5 MB buffer (the 15th, alive 51 MiB). This is the last resource creation line before the freeze (in log order, between contacts 5 → 20 of K-touch3).
- **Render passes became heavy.** K326 to K334 (205.12 to 205.36 s) have 6 to 9 passes, 81 to 93 draws, kpx 10 to 18 thousand (2 to 3 times the screen). ctc 75 to 122 ms, GPU 31 to 42 ms, st 30 to 80 ms (4 to 5 frames in the queue). 3 times a normal unlock (1 pass, 41 draws, gpu 13 ms).
- **CPU and temperature spike.** K-temp: 38.0 °C at t=195 s becomes **60.0 °C at t=205 s (all 16 sensors at 54 to 60 °C)**, and returns to 40.3 °C at 215 s. This is the load on all cores second only to just after boot at 64 s (67 °C). It looks like the load of blur shader creation and the CPU-side A8 copy running at the same time. It does not reach the 85 °C guard.

## 8. Checks of GPU memory, OOM and fences (all "none")
- Mali OOM (`mali-oom=1`): 0 OOM or heap-growth lines in the whole log. The tiler heap stays at the 6 created at boot (5×2 MiB each) and has not grown.
  - However, a 17 Mpx-class, 93-draw pass is heavy for a fixed 10 MiB heap. If OOM is configured to "wait silently", it is theoretically possible for a job to stop from heap shortage.
  - But `c335/0 d335` in status shows that everything committed has completed, that is, there is no stopped GPU job.
- GPU memory growth: client mappings on the kernel side are 134504 pages (about 525 MB), almost unchanged until 195 s. The granule pool is 31/32 (peak 31, "14 have no free space"), unchanged since boot. After 195 to 205 s, when it froze, the kernel's `mali: calls` / `client mappings` lines never appeared (the last is at line 3256, about 195 s).
  - These lines are emitted triggered by Mali calls, so this suggests that **after 195 s no process called Mali much** (backboardd's fence waits should have occurred hundreds of times per second, so what stopped is backboardd's render side).
- Fence timeouts, GPU faults, `a fence wait ran out`, hang detection: 0 lines in the whole log.
- Records of waits by the render server and SpringBoard: `J scheduled wait n=169 total=169 ms`, `J completed wait n=166 total=703 ms max=32 ms` in status. The maximum wait is 33 ms and there is no sign of a freeze (a call that waits and never returns is not counted in the totals until it returns).

## 9. Conclusion (updated)
- The GPU, kernel and display driver are not the cause of the freeze but the result. What stopped is a user-side process (the main thread of SpringBoard or backboardd).
- The trigger was right after page swiping on the home screen created 46 blur-type pipelines (+24 states) for the first time, allocated and released screen-size off-screen surfaces a few at a time, and queued heavy passes up to 4 to 5 frames ahead.
- Within 0.3 s of that, commits stop. mem is stable, no process restarted, and K-temp returned to normal at 215 s. That is, it has the shape of "everybody stopped and went idle".
- Candidate explanations (all unverified):
  1. A SpringBoard thread stopped returning from something other than Mali (a lock for shader / pipeline compilation, a synchronous XPC, IOSurface / memory allocation). Pipeline creation is synchronous in `vkpipe` (7.7 to 11.4 ms, 46 times). It may have stopped on a contended lock here.
  2. With `mali-sched-wait=1` CA commits ahead, and the piled-up commits contended with the reuse of buffers that were scheduled earlier (buffer numbers 472 / 473 repeat allocate → release → allocate), leading to a wait in which nobody releases a buffer used for drawing.
  3. HID is arriving, but the event delivery target (SpringBoard) is blocked and does not consume it.

## 10. Next steps (in priority order)
1. **A/B (cheapest)**: with the same build as v57l, return to `mali-sched-wait=2` and do home screen page swiping 20 or more times. If it does not freeze, the cause is sched-wait=1 (hypothesis 2). If it freezes, it is blur / pipeline creation (hypothesis 1) or HID (hypothesis 3).
2. **Print the process state at the time of the freeze once from the kernel (diagnostics only)**: if there was no commit for 5 s, print wait_event and the kernel stack of all threads of backboardd / SpringBoard / hidd / backboardd. This shows which lock or Mach message they are waiting on.
3. **One line every 5 s on the plugin side**: c / d, the time since the last commit, the number of threads creating pipelines and the longest time, the number of pending NBWaitInFlight, and the number of Mali calls per process (backboardd / SpringBoard). The current status is every 60 s and misses the moment of the freeze.
4. To reproduce the freeze faster, make the synthetic swipe a page swipe (left and right), and repeat screen transitions that show blur.

---
# Addendum 3: K-freeze dumps of v59 / v59s (thread states, wait events, identifying the cause)

## 11. How to read the XNU bits / numbers (checked in this XNU: osfmk/kern/thread.h, block_hint.h)
- State bits: WAIT 0x01, SUSP 0x02, RUN 0x04, **UNINT 0x08 (uninterruptible wait)**, TERMINATE 0x10, TERMINATE2 0x20, WAIT_REPORT 0x40, IDLE 0x80.
  - 0x1 = normal wait, 0x9 = uninterruptible wait (UNINT), 0x41 = wait + WAIT_REPORT (a wait such as ulock / psynch).
- block_hint: 0 none, 1 kernel mutex, 2 port receive, 3 port set receive, 4 port send, 5 sending, 6 semaphore, 7 to 9 kernel RW lock, **10 UserLock (ulock)**, 11 pthread mutex, 12 / 13 pthread rwlock, **14 pthread condvar**, **15 parked workqueue**, 16 workloop, 17 waiting for a process, 18 sleep with inheritor, 19 eventlink, 20 compressor.
- Accordingly, the threads are as follows.

  | hint | Meaning | Assessment |
  |---|---|---|
  | 2 | waiting in mach_msg receive (run loop or server idle) | normal wait |
  | 4 | waiting for port send | only SpringBoard's main thread (tid 480). ev 0xfffffff007b54320. The same in v59 and v59s. It is stuck unable to send to a peer whose queue is full. **Abnormal** |
  | 6 | semaphore wait (the shared event at ev 0xfffffff007007004) | normal wait (dispatch workers) |
  | 10 | ulock wait (backboardd tid 787, tid 762 in v59s) | **Abnormal** (waiting for the lock holder) |
  | 14 | condvar wait | 7 to 8 in each of the two processes. Idle metal2vulkan workers. Normal |
  | 15 | parked workqueue | normal wait |
  | 0 and UNINT | backboardd tid 844 (tid 786 in v59s) | **Abnormal** (this is the one that is actually stuck) |

## 12. Common threads (v59 and v59s)
- The shape is the same in both. Only the tids differ (they change at every boot).
  - SpringBoard: the main thread (tid 480) is in a port send wait (hint 4), with the same ev.
  - backboardd: one UNINT thread (v59: tid 844, st 0x9, ev 0xfffffff2b062c502, pri 55. v59s: tid 786, ev 0xfffffff26f770e02). One ulock waiter (v59: tid 787, v59s: tid 762, st 0x41, hint 10).
- The states are exactly the same in the two dumps (5.6 s later and 114.7 s later). It does not resolve with time, that is, a deadlock.
- Only the shared cache layout differs (the pc difference is an offset within the same function). For example the mach_msg wait pc is 0x1e55d8b58 in v59 and 0x1cf370b58 in v59s (a difference of around 0x1_626_8000). A different slide in each run.

## 13. What the ev of tid 844 is (confirmed)
- `ev 0xfffffff2b062c502` = **vm_object address 0xfffffff2b062c500 + 2**.
  - `vm_object_sleep()` calls `assert_wait(object + event)` (osfmk/vm/vm_object.h:1096).
  - event 2 = `VM_OBJECT_EVENT_PAGING_IN_PROGRESS`.
  - The ev 0x…770e02 of v59s has the same shape (object 0x…770e00 + 2).
- That is, tid 844 is inside `vm_object_paging_wait(object, THREAD_UNINT)`.
  - That wait continues until `paging_in_progress != 0 || activity_in_progress != 0` clears.
  - The callers are vm_object_terminate / vm_object_destroy / the copy-related functions (vm_object.c lines 1767, 1997, 3567). This corresponds to a user Mach VM call (vm_deallocate / munmap) removing the last mapping and destroying the object.
  - This is not a ulock, not IOLockSleep, and not a Mali fence wait (Mali's fenceWait is IOSleep(1) polling and does not use this event).

## 14. What holds this object's "activity": the Mali host BO pin (the same type as a known deadlock)
- `boCreateHost` in device-tb375fc-17/package/Mali/Mali.cpp (VK_EXT_external_memory_host). It **pins user memory for the lifetime of the BO** with `IOMemoryDescriptor::withAddressRange(...)->prepare()`.
- The comment in the same file (lines 1066 to 1071): a pin holds the object's activity count. **Unmapping the last mapping of that file (and so on) waits in vm_object_destroy for activity to become 0. The one that releases the pin is the same thread that closes out the GPU work (the render server), so the render server stops forever.** Measured on evb10 (xnu-probe/runs/t17, at the first app launch).
- As a countermeasure there is a branch that copies instead of pinning file-backed ranges, but the decision function `evb10_range_is_file_backed` is **a weak stub on this tb375fc (always 0)** (Mali.cpp:53). The real one is on the evb10 kernel side, and is in neither the tb375fc source nor UniXNU. As a result, **the copy branch is never taken in this build** (the "host bo … copied" log also has 0 lines in all runs).
- The flow this time (estimated):
  1. When the home screen is shown after unlock, backboardd pins a surface it received from SpringBoard or the widget side (file-backed or shared memory) as a host BO.
  2. CA tries to release that surface, and tid 844 unmaps the last mapping and waits UNINT in vm_object_destroy for activity to become 0.
  3. The side that releases the same pin (the completion thread) is stopped in a ulock wait (tid 787) for a lock held by 844. 844 waits for 787, and 787 waits for 844.
  4. 844 is the side that receives CA commits from SpringBoard, so SpringBoard's main thread stops in a port send wait (hint 4).
- Circumstantial evidence:
  - Reproduced 3 times (v57l, v59, v59s). The same with either mali-sched-wait=1 or 2 (v59s stops at c218 d218, passes 238. The queue depth is irrelevant).
  - The stop time is about 5 s after unlock (150 s), before page swiping (160 s).
  - Just before stopping, `backboardd makes buffer 555 of 22596 KiB` and `SpringBoard makes buffer 15 of 5520 KiB` appear every time.
  - c = d (all commits completed), and 0 threads are creating pipelines. It is not a GPU stop.

## 15. Relation to widgets
- The widgets stay white squares (K-fb 210 s). This means they were already white in the frames before the freeze.
- WidgetRenderer_Default (pid 195) connected to Mali (`mali: connection opened by WidgetRenderer_D`) and loaded the Metal bundle, but never appears in K-z5's table of Mali calls. **It does not use the GPU** (only backboardd, SpringBoard and CollectionsPoster appear in the table). chronod has no GPU connection.
- Widget images should be made on the CPU side (shared memory / IOSurface) and handed to backboardd, and they are white because drawing failed. This shared memory could be a target of the host BO pin.
- However, the place where it is stopped is a kernel wait (vm_object) in backboardd, and the widget-side process is not waiting. The whiteness of widgets is a separate bug (a WidgetKit drawing failure) and remains only one candidate trigger for the deadlock.

## 16. About symbolication
- The dyld shared cache is not extracted in this workspace or in WSL. The 21H461 cache is inside the SystemOS cryptex DMG (needs `ipsw` and apfs-fuse). Neither ipsw nor apfs-fuse is available locally. Symbolication has not been done.
- However, the correspondence between hint and stub is consistent. These are system call stubs in libsystem_kernel (pc 0x…d88xx to 0x…dexxx), with the following correspondence.
  - mach_msg family (0x…d8b58): hint 2
  - workq_kernreturn (0x…d88e8): hint 15
  - __psynch_cvwait (0x…de1a4): hint 14
  - __ulock_wait2 (0x…debdc): hint 10
  - semaphore waits (0x…de394, 0x…d8ad4): hint 6
- The pc 0x…d89cc of tid 844 is inside the Mach trap stub area. It looks like a vm_deallocate / mach_vm_deallocate-type trap, but this is unconfirmed. lr 0x…dce80 is a caller inside libsystem_kernel.
- lr 0x…f748203c / …2068 (hint 14) and 0x…f747a580 (hint 15) are inside libsystem_pthread (return addresses of cond wait and _pthread_wqthread), i.e. idle workers.

## 17. Cheapest fixes, and diagnostics to take first
1. **Diagnostics (log only, safe)**: in K-freeze, read the vm_object at ev−2 of tid 844 and print `ref_count, paging_in_progress, activity_in_progress, internal, pager (is it a vnode), shadow, vo_size`. At the same time have Mali print "a list of live host BOs (task, ptr, size, the object looked up from vm_map)" and see whether any matches 844's object. This settles the cause.
2. **Fix A (minimal)**: implement `evb10_range_is_file_backed` in the tb375fc kernel (look up the entry with vm_map_lookup_entry, and return whether the object's pager is a vnode pager, or whether the one reached by following shadows is). Porting evb10's definition is the quickest.
3. **Fix B (no kernel change, crude but certain)**: in `boCreateHost`, **copy everything and do not pin** except IOSurfaces (which are known to be fine to pin) (make the condition at Mali.cpp:1073 true). The side effect is that GPU reads of memory the CPU rewrites later become stale. For images that change little, such as home screen icons and widgets, this is expected to be acceptable. First confirm with B that the freeze disappears, and if it does, narrow it down to the needed range with A.
4. **Fix C**: shorten the pin's lifetime to "until the GPU work finishes" (release it when the command buffer completes). Because the releasing side is the completion thread, the deadlock window gets smaller as long as the processing order is kept, but the design change is large.
