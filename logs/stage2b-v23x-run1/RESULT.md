# v23x run 1 (2026-12-01 12:49, unattended)

- run `8298345ebb5d`, boot_a `d79b1459…`
- Result: **kernel panic**. After the panic, it returned to Android via PSCI (12:59).
  - `panic: kmem_alloc(…, 21667840, 0x100021): failed with 3 @vm_kern.c:180`
  - It happened right after the touch probe (`K-touch0: map swap 1 flipx 0 flipy 1; synth 240 s; fbshot 1`).
- Cause: fbThread tried to map the whole framebuffer (2944×1840×4 = 21.7 MB) at once with `ml_io_map`. Early in boot, the kernel virtual address space was insufficient.
- Fix (second build of v23x): drop the mapping. Read only the pixels used for the thumbnail, one word at a time with `ml_phys_read_word` (reads aligned to 4-byte boundaries).
