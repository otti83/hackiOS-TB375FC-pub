# v91w (hht=8, 980 ms window, newest irq pc of k/B cores) — widgets already removed
- Post-lift gaps inside the moving part of the swipe stay <= 20 ms ("back") / small; the only long gap is +790..+886 ms (lift+505..+600) in "next" swipes: 94–96 ms with SB main waiting (port-recv) and every core idle -> after the page settled, nothing to draw; not work.
- kpc histogram: the 'k' and most 'B' samples are machine_idle+0x100 (idle-in-place: XNU idles on the blocked thread's context, active_thread is not the idle thread). The v91 "kernel busy on P cores" reading was this artifact.
- Real kernel work seen: touch SPI polling (spi_fifo, ~35 samples/980 ms), hw_lock_lock_contended in backboardd (~20), bcopyin (~12).
- IOLog lines over ~256 B lose their tail and newline: tools/htparse.py now splits at "K-ht: ".
- fps/worst-per-second are not comparable with run3: the longer sampler window and its print right before the next swipe perturb the first frames.
