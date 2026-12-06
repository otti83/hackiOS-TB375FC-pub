---
name: home-fps-60-already
description: "2026-12-05 v117a — home page swipes already run at 60 fps during animation; K-flip \"48 fps\" counts idle gaps; bottom-edge swipe also 60"
metadata:
  node_type: memory
  type: project
  modified: 2026-12-05T11:06:07.932Z
---

On 2026-12-05 (night), v117a showed that home-screen page swipes already run at 60 fps while they animate: 698 draw CBs in 160–180 s, only 2 misses at 33 ms.

The K-flip "frames per second" figure (46–49) includes the 200–280 ms of idle after each 1 s synthetic swipe. Do not report it as the fps. Instead, count the intervals between draw CBs in the `mali-timeline=1` tl lines (`tools/pipeline/tlab.py`).

Correction: the bottom-edge swipe up at 270 s is also 60 fps (85 frames, mean 16.5 ms). The apparent 33 ms pattern came from tl lines being cut at the end (heavy entries are longer), which drops the last record. Count draw and copy CBs together (`tools/pipeline/slots.py`). The only real misses are the first ~150 ms of a gesture. `mesch` (v117) is off by default.

**How to apply:** for the next fps work, look at the client side (SpringBoard) CPU time and the GPU use of all processes during that gesture. Details are in notes/display/widgets-white.md §26.

2026-12-05 later: the start hitch is a first-use-after-boot cost only (later swipes have none). Shader-cache warm-up (v118b) and
turning off the always-on pipeline journal (v119b, mjournal=1 to enable) did not change the first-frame sum (~45-58 ms). Remaining:
cache I/O ~8, IOKit BO alloc ~7.5, pipeline creation ~8 ms + QuartzCore CPU. Next idea: pre-create QC pipelines at start (§28).

2026-12-06: pipeline pre-creation (v120/v121, own code) works: swipe-window pipeline making 35 ms -> 0.5 ms, hitch 3 frames -> 1.
Everyday candidate v121b (on by default, mpre=0 off; diagnostics trimmed for the 54,231,360 B field). See widgets-white.md §29.
Everyday args mlogoff=31 hide all plugin lines; test with mlogoff=23.
