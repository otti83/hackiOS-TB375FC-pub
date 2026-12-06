---
name: android-debugfs-panic
description: "Reading MTK debugfs on the TB375FC's Android (clk_summary etc.) caused a kernel panic and reboot; don't do it"
metadata:
  node_type: memory
  type: feedback
  modified: 2026-12-02T22:18:38.322Z
---

On 2026-12-03 a subagent mounted debugfs on the tablet's Android and read clk_summary (read-only). On the second attempt Android panicked and rebooted (bootreason kernel_panic). It recovered by itself, and adb, root and Magisk were fine.

**Why:** some MediaTek debugfs nodes touch powered-off clock/register blocks when read, and that panics the vendor kernel. The standing rule is to keep Android working.

**How to apply:** don't mount or read debugfs on the tablet's Android. Use /proc/gpufreqv2 and the sysfs nodes, or measure from our own XNU side instead. Tell subagents this in their briefs. Related: autonomous-device-runs.
