---
name: wifi-bringup-progress
description: "2026-12-05 TB375FC Wi-Fi under XNU — CONNSYS power-on → firmware N9 ready → passive scan sees 8 BSS (v109d); next: connect + iPadOS Apple80211 layer"
metadata:
  node_type: memory
  type: project
  modified: 2026-12-05T10:35:54.340Z
---

On 2026-12-05 the user said: (keep going until Wi-Fi works).

**Done, all in-kernel probes, staged and reviewed:**
- `package/Mt6897ConnsysProbe.cpp` (`hcs=<mask>`) and `package/Mt6897WifiFw.cpp` (`hwf=<mask>`, called at hcs bit 0x1000).
- They power CONNSYS, start the firmware that LK loads into EMI, set up WFDMA rings, run ROM time sync / PHY action / INIT 0x42 (N9 ready), send the NVRAM, and do one passive scan.
- v109d (commit 2b683fd) saw 8 BSS.
- Runs use `hcs=0x1fff hwf=0x1eff cpus=1`, no hbd/hch/hsa (args budget).

**Facts learned:**
- On this tablet INIT_ATF_DATA and AFE_SW_PATCH return -1; this is normal (buntOS saw the same).
- The CONN power domain is already on at XNU start.
- The DMA window is 0x8d900000. Map only 1 MiB: `ml_io_map*` uses the 8 MiB `io_submap`, which cannot be freed, and a 5 MiB map caused a panic in K-temp.
- eid 0x07 is an unrelated periodic event (SLEEPY_INFO). The NIC capability answer is eid 0xEC.
- The NVRAM (contains the MAC) is at WSL `/root/stage2/private/wifi-nvram.bin` (outside Git). It is linked into the kernel by `build-tb375fc-legacy-display.py`. Never print it.
- Android Wi-Fi still connects after every run.

**Why:** these runs needed many review rounds, and reviewer was often at its usage limit (reviewer reviewed as the fallback).

**Update, 2026-12-05 midday:**
- v110f: auth, assoc, WPA2 4-way, keys, and a DHCP OFFER received (commit 1d6c77d).
- v111b: in the same boot, BT via Mt6897BtProbe (`hbt=2047`): BGF power-on, WMT function on, HCI_Reset and Read_Local_Version (HCI 14, MediaTek) (commit c17f60a).
- Test args use setargs.sh: hwf is a placeholder at build time and the synthetic swipe is dropped, which keeps the args at 992 B.
- The user prefers fewer, combined runs when confidence is high. Next goal: an "integrated ROM" with the Apple80211 layer (port of xnu-kernel-mtk-helio; notes/wireless/apple80211-17-abi.md) and a bluetoothd bridge.

**2026-12-05 afternoon — Wi-Fi works in iPadOS (v112f, commit fb924e8 kernel; boot_a = v112f):**
- The user saw Wi-Fi in Settings, it joined, and Safari showed Google.
- Persistent Mt6897WifiDrv plus the ported Apple80211 layer, with the `wlan` DTS node for wifid.
- Args: `hwlan=67 hwlan-stop=240`, cpus=8.
- cpus=1 shows NO frames on screen, so any UI test needs cpus=8 (reviewer OK'd it with the user present).

**Open items:**
- The home screen feels heavy (deferred; notes/basics/v104-results.md lists the suspects: the 5 ms poll thread, background userland). Measure fps by bringing the synthetic swipe back.
- The DMA was "NOT idle" at stop.
- BT drafts (working-directory btk/: Mt6897BtDrv, HakiosBtTransport, HakiosBluetooth; plan notes/wireless/bluetoothd-17-bridge.md) are not integrated yet.

**BT status (2026-12-05 evening):**
- v113c: the kernel side works — controller, kern_control `com.apple.uart.sk.bluetooth`, and the `bluetooth` service. bluetoothd now starts: sheng-lite had disabled it, and BootWatchdogPolicy.c now keeps it when BT is on.
- bluetoothd reports "Unsupported" because of VM mode (vmm-present=1). See notes/wireless/bluetoothd-unsupported.md.
- Fix in progress (v114): two one-word patches to bluetoothd, re-signed and trust-cached, delivered through a new /usr/sbin union. It's a kernel patch, so reviewer reviews it (reviewer is out until 12-10).
- hk-oslogd (hosl=1) now keeps bluetoothd's os_log.
- Kernel size: 54.2 MB of the 54.23 MB limit.

**2026-12-05 end — everyday = v115 in boot_a:**
- v114e kernel; args v105 − htsyn/htpg/hfb + `hbd=76 hwlan=67`.
- Wi-Fi, RTC and volume buttons verified unattended.
- Inflated size is 2.6 KB below the LK limit, so nothing more fits without shrinking first. The bluetoothd delta's signature is the big item; compute the page hashes in the kernel to shrink it.

**BT:**
- The patched bluetoothd reaches HCI init over UART.SK.
- About 10 s after 0c31 it calls exit(1) and relaunches in a loop, for an unknown reason (BlueTool is not involved). Details in notes/basics/v104-results.md.

**Closing 2026-12-05 17:40:**
- boot_a = v115 (everyday).
- BT:
  - The bluetoothd exit(1) cause was octet 18 bit 3 (0x0c5b) of the supported-commands answer. Fixed in v114j: HCI init now completes and VSCs flow (answered locally).
  - It still restarts. Next: trace the VSCs and the restart reason, and match the 16.5 VSC reply lengths (third_party/hakios/xnu-kernel-mtk-helio/docs/bluetooth-porting.md).
- The Safari demo was abandoned at the user's request.
- Always check prior art (the MT6768 16.5 port) first, as the user insists.

**2026-12-05 night (v114m-p):** 200b/200c 0x0c handled (complete / scan-off+retry). The SIGABRT on BT power-on came from fce2 sub 0x0d (_BCM_OlympicReadProfilingStats; needs 8 bytes, no sub echo). Fixed in v114p, not yet verified with BT ON. boot_a = v115. Details are in notes/basics/v104-results.md. The VSC parsers are found by disassembling /root/stage2/bt-v114/bluetoothd.orig (bluetoothd.dis), using the a working script (fce2.py)/xref.py.

**2026-12-05 21:00 — everyday = v114p in boot_a (BT on):** the user saw BT ON from the start, toggled it fine, and paired with an LG TV (playback not tested). bluetoothd stayed up and ACL data flowed. write-v114p.sh, sha 5f9ca627…

The user said not to consult reviewer for args-only changes (its usage runs out).

**How to apply:**
- Build with the a working script (all108.sh) / `all109.sh` pattern, then cpus1.sh.
- Notes are in notes/wireless/*.md and notes/basics/v104-results.md.
- Next steps: auth/assoc + WPA2 4-way + the data path, and the Apple80211 / ifnet layer for iPadOS (reuse xnu-kernel-mtk-helio hakios_* and check the 17.7.11 ABI).
- boot_a is currently a test image, not the everyday v105.

Related: rtc-calendar-v105, wireless-reuse-sources, review-reviewer-first
