# Investigation of the hitch cause (2026-12-03, read-only; nothing run on the device)

## Evidence (notes/display/hitch-evidence.md, hitch-sym/)
- While stalled, the SpringBoard main thread was on a P core, building the view hierarchy synchronously in UIKit.
  - Symbolication results: `_UITintColorVisitor`, `_rootAncestorViewControllerInWindow`, pan recognizer creation, `_updateSafeAreaInsets`, `NSReadBytesFromFile`, `CHSWidgetMetrics isEqual:`.
- Things that look unlikely: placement on E cores, CPU saturation, IPI storms, lock spinning, software vsync (not used), the 10 ms timer.
- Caution: st 0x4 in the dump cannot distinguish "running" from "runnable". The per-second maximum mixes the idle interval with the response to the next input.
- One structural inefficiency was found: the first 23 MiB BO allocation takes 17 ms and 12 ms, because the kernel changes the cache attribute one page at a time.

## Reviewer (notes/display/hitch-reviewer-answer.txt)
- Conclusion: when a page is committed, frame supply is late somewhere between the SpringBoard view update and backboardd's render preparation. There is a UIKit sample, but no measurement shows it used up 45 to 75 ms.
- The broken widget is a concrete candidate worth removing and testing first. There is no record yet of it retrying on every page.
- Experiments in priority order:
  1. Record the finger-lift time, the SpringBoard main thread's on-CPU / runnable / blocked time, and the commit, first-pass, submit and offer times, all on the same clock in a single run (the deciding experiment).
  2. Remove and restore the widgets on the same page (A/B/A).
  3. For the CPU A/B, keep hperf=7 and compare hpct=75 with hpct=99 (hperf=15 is the DRAM INIT, so it is not possible).
  4. Test structural factors one at a time, matched to the interval that was long in step 1.

## Web research (additional question; an answer from an actual web search)
- It appears to match Apple's "commit hitch" (the app side cannot get the CA transaction in on time).
- SpringBoard manages icon visibility during page turns (`SBRootFolderView updateVisibleColumnRangeWithTotalLists:iconVisibilityHandling:`). An existing tweak (Cylinder-Remade) hooks it with this argument set to 0.
  - https://github.com/ryannair05/Cylinder-Remade/blob/master/tweak/tweak.x
- Reports of chronod or extension launch failures and archive decode failures also exist on real devices (Apple Developer Forums).
- A similar prior example: the UniXNU Galaxy Tab S7+ port (3 clusters, 4+3+1, CpuFreqProbe). https://github.com/rui12366B/UniXNU-gts7xlwifi
- How to remove widgets: remove the widget stack from IconState.plist (existing tools: iOS-Home-Screen-Layout-Editor, ios-homescreen). `SBShouldAddDefaultWidgetsToHomeScreen` is from iOS 15 documentation and is unconfirmed on 17.
- Unresolved: there is no direct evidence that the broken widget state causes a per-page rebuild.

## Proposed next experiments (awaiting the user's decision)
1. Log only (kernel): record the SpringBoard main thread's on-CPU / runnable / blocked time and the commit and GPU times on the same clock.
2. A/B of an IconState with the widgets removed against the original.
3. A/B of hpct=75 and 99.
4. Fix the structural inefficiency (per-page attribute changes at BO allocation).

## Experiment results (v91 / v91c, evening of the same day)
- v91 (with logging): the SpringBoard main thread computes on a P core almost the whole time during the hitch. Waiting in the run queue is almost 0. The scheduler is not the cause.
- It differs by direction: the swipe back to the widget page takes 58 ms (SB computing). The swipe away takes 76 to 92 ms (SB waiting for another process's reply, with WidgetRenderer and chronod running).
- v91c (hpct=99) hit the thermal guard at 88 degC during boot, and from then on the clock stayed at the boot clock (about 1.3 GHz). SB's CPU time scaled with the clock, about 1.5 times, and the hitch got longer -> it really is CPU work.
- Data is saved on the device (RamBlock store state=2 resumed). If a widget is deleted on the iPad, it stays deleted from the next boot onward.
- Unexplained: during a swipe, backboardd and kernel threads use many of the P cores. What the kernel side is doing is not identified.

## Widget A/B (v91 run1 -> run3, same image)
- The user deleted 5 widgets on the iPad (Data is saved, so they stay gone).
- Longest interval after the finger lifts: 58 to 92 ms -> 18 to 20 ms. Page-turn fps: 51.5 -> 57.2.
- Conclusion: **the broken widgets caused SpringBoard's heavy processing on every page turn and a synchronous wait on WidgetRenderer.** It is not CPU slowness or the scheduler.
- Remaining: one interval of about 113 ms in the second of the "back" swipe (outside the 600 ms window). To be located with v91w (980 ms window).

## v91w (980 ms window and kernel PC)
- The long interval that remained (lift+505 to 600 ms of the "next" swipe, about 95 ms) is after the page has stopped. SB is waiting and all cores are idle -> there is simply nothing to draw, so it appears not to be a hitch.
- The v91 appearance of "the kernel is using the P cores" was a measurement artifact. XNU idles in the context of the thread that went to wait (machine_idle). Most of the 'k' and 'B' samples were actually idle.
- The real kernel-side work: touch SPI polling (spi_fifo), backboardd's lock-wait spinning (hw_lock_lock_contended), and copyin. All are small.
