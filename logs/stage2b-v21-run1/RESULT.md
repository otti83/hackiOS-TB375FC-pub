# v21 run 1, unattended (2026-12-01 01:29, boot_a = v21 595892a1…; FD with a 4.75 GiB window above 4 GiB and the DarwinBoot WDT at 0x7D; reviewer SIGN-OFF)

**Result: the memory problem is solved, and SpringBoard and backboardd run stably for the whole 600 s.**
- `mem: span phys=0x10007c000 max_mem=0x130000000 pages=1208274`, i.e. 4.75 GiB. The window above 4 GiB works on hardware, and so does UFS DMA there: io_errors=0.
- avail stays about 965k pages (3.7 GiB) above crit 112k. **jetsam=1 for the whole run** (v19 had 313 kills).
- SpringBoard (pid 26) and backboardd (pid 56) were exec'd once and **never exited**. Only 13 process exits in total.
- The display was handed to iOS at about 95 s.
- The lock-screen wallpaper extensions launched: CollectionsPoster, AegirPoster, UnityPosterExtension. They exit with rv=0x9 reason 7/0x3, probably a poster-rendering limit (no GPU). Launching them means the lock-screen / PosterBoard stage was reached.
- 535 execs; userland settles at about 490 s.
- UFS: io_errors=0, 157,053 Data writes, 0 errors.
- STOP at 600 s, then PSCI back to Android.

What the screen showed was not observed: the user was not watching.
