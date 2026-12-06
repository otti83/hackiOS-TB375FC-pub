---
name: ios-log-reader
description: "How to read every iOS process's os_log on the TB375FC (hk-oslogd via hosl=1 /usr/bin union); launchd ignores LaunchDaemons overlays"
metadata:
  node_type: memory
  type: project
  modified: 2026-12-04T02:17:37.248Z
---

2026-12-04: hk-oslogd (device repo package/oslogd/hk-oslogd.mm, ldid -Hsha256 with logging entitlements, cdhash in the owner trust bundle)
reads all processes' logs live through LoggingSupport os_activity_stream_for_pid(-1) (LLDB DarwinLog SPI). It starts as launchd's
iomfb_fdr_loader job via the kernel's hosl=1 union of /private/var/ngpu/usrbin over /usr/bin (reviewer signed off). Rows "ox<g>|" are dumped
by the kernel at hulog+1..+5 s; read them from the full pmsg-ramoops-0 on the tablet (run-records.txt misses most of them).

**Why:** launchd uses its job cache and never reads job files overlaid in /System/Library/LaunchDaemons (v93/v95 failed silently);
OSLogStore has no system store on iOS 17; the iOS 17 stream entry has one extra header word (message at entry+0x38, image path word 4).
MGCopyAnswer("ProductType") aborts the process (protected key).

**How to apply:** for any userland diagnosis, reuse hk-oslogd (builds: a working script (run96*.sh) / mkx.py / candidate scripts) instead of
plug-in hooks. Related: widgets-cause-hitch, review-reviewer-first
