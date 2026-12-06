---
name: unattended-screen-check
description: "How to see the TB375FC iPadOS screen and drive touch without the user — kernel fb thumbnails (K-fb) + synthetic swipe (htsyn), tools/fbshot.py"
metadata:
  node_type: memory
  type: project
  modified: 2026-12-01T04:17:57.096Z
---

Since v23x (2026-12-01), device runs can check the UI with nobody at the tablet:
- `hfb` (default 1) logs 96x60 thumbnails of the GOP framebuffer (phys 0xfc16f000, 2944x1840, stride 11776, BGRX) to pmsg as `K-fb:` lines.
- `htsyn=S` injects an upward swipe through the real touch publish path at uptime S s and again at S+120 s. Shots are taken at S-10, +3, +15, +60, +117, +123, +135, +200 and +300 s.
- To render them: `python tools/fbshot.py run-records.txt <dir>`. It writes PNG and x8 PNG files, which Read can show.

Things to know:
- Read pixels with `ml_phys_read_word`. `ml_io_map` of the whole 21 MB framebuffer panics early in boot (kmem_alloc failed 3).
- Boot args must stay under 1000 chars (the menu asserts this), which is why the names are short: htsyn, hfb.
- Lock screen at ~230 s uptime; the swipe at 240 s unlocks to the home screen.

**Why:** the user is often away ( ); photos are no longer needed to judge UI state.
**How to apply:** for any UI/GPU change, keep `hfb` on and add synthetic input. Judge from the thumbnails, not from the user. Related: autonomous-device-runs.
