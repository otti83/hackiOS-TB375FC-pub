---
name: widgets-cause-hitch
description: 2026-12-03 — the paging hitch was the broken (white) widgets; user removed them on the tablet and the Data persists
metadata:
  node_type: memory
  type: project
  modified: 2026-12-03T12:53:59.150Z
---

2026-12-03 v91 hitch timeline A/B (same image): with the default 5 home widgets, each page swipe had a 58–92 ms post-lift hitch (SpringBoard main thread really computing; WidgetRenderer/chronod sync waits). After the user deleted the widgets on the tablet, the hitch fell to 18–20 ms and paging went 51.5 → 57.2 fps.

- The tablet's Data volume persists across boots (RamBlock store state=2 resumed), so the widget-free layout stays for all later runs. Comparisons with older runs must account for this.
- The CPU-clock theory was wrong, as the user suspected. hpct=99 trips the LVTS guard during boot (88 °C) and latches boot clocks.

**Why:** the user doubted the CPU explanation; the timeline proved a userland cause (broken widgets).
**How to apply:** don't chase CPU/scheduler tweaks for paging smoothness. Fixing widgets (chronod/WidgetRenderer/appex) is a separate follow-up. A remaining ~113 ms gap per "back" swipe is still being located (v91w). Related: session-stop-2026-12-03.
