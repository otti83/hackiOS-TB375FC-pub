# Debugging the basic functions (late night of 2026-12-05, unattended run)

## The 300 s limit
- Kept. Reasons:
  - Charging is not possible on the XNU side (input 500 mA, writes to the charger are on hold).
  - Logs are collected after returning to Android's adb.
  - It serves as a safety net that automatically returns to Android when the system hangs.

## v104: read-only diagnostics (`hbd=<mask>`, `package/Tb375fcBasicsDiag.cpp`)
- Review: the reviewer ended partway because of a usage limit. The findings made up to that point (do not erase other results, do not read the start of EMI) were incorporated. The reviewer then issued a conditional SIGN-OFF, and conditions A, B, C and E were incorporated (`v104-diag-reviewer.txt`).
- Run: `logs/stage2b-v104-run1` (hbd=45). Returned to Android automatically. No panic. fps 48.6.

| Target | Result |
|---|---|
| PMIF (SPMI M, 0x1cc04000) | INIT_DONE=1. STA of SWINF0-3 are all 0x8441 (idle) |
| MT6363 (SID 4) | Chip ID is correct at 0x63. 0x90f=09, 0x910=00, 0x91b=00, 0x91c=03, 0xa0e=04, 0xa0f=17 |
| MT6685 RTC (SID 9) | Read 2026-12-04 17:36:46 UTC (02:36 Japan time, the actual time). +3 s after 3 s, so the clock is running. CKPDN=0x46, BBPU=0x01 |
| Setting the time | 1969 -> 2026 via `clock_set_calendar_microtime`. The launchd log timestamps also became 2026-12-04 |
| Keypad (0x1c00e000) | Read without hanging. MEM=ffff,ffff,ffff,ffff,00ff (all released). The pressed state is unconfirmed (unattended) |
| Wi-Fi CONNSYS EMI | wifi_ptr=0x003ae234, bt_ptr=0x00009218, outside the expected range (from 0xb00000). The assumption for reading is wrong. BEIF key=0x55665566 (left by Android, i.e. right after a reboot) |

## v104b: a build with only the time setting enabled (hbd=12)
- Only the arguments were changed (the kernel is the same as v104). `logs/stage2b-v104b-run1`: setting the time succeeded, fps 48.2, returned automatically.
- However, the time is set right after "BSD root" (about 35 s), which races with the launchd startup.

## v105: set the time right after boot (everyday build, written to boot_a)
- The 20 s wait of the diagnostic thread was limited to the keypad and EMI cases. The reviewer issued SIGN-OFF.
- `logs/stage2b-v105-run1`: setting the time succeeded, fps 47.9, returned automatically. There is no 1969 timestamp in the log.
- However, the late probe itself runs at t≈31.6 s, so the time is set at t≈34.6 s. That is still later than the "BSD root" line. Even so, launchd's first log is always in 2026, so there is no real harm.
- To make it earlier, the two reads separated by 3 s would have to be shortened, or run before the late probe (needs review).
- The arguments are the same as v103b, but hbx=1 was removed and hbd=12 added (998 B).

## The Wi-Fi pointer (resolved on paper)
- The buntOS mt7921 driver (patch 0060:1086-1103) masks the value at `EMI+0xb00024` to 24 bits and reads it as an offset from the start of EMI. So wifi_ptr=0x3ae234 is correct, and the manifest is at EMI+0x3ae234.
- This location is inside the firmware region (below 0xb00000). The BT side (0086:240-246) has a policy of "do not read the lower region", and bt_ptr=0x9218 is not read because it is outside the window.
- Reading EMI+0x3ae234 from XNU can confirm whether the bootloader has loaded the Wi-Fi firmware. However, there is a concern that the EMI MPU may block it, so this goes after the reviewer's review.

## v106w: Wi-Fi A0 (2026-12-05 08:32, `logs/stage2b-v106w-run1`, hbd=204)
- The manifest at EMI+0x3ae234 could be read from XNU: `t-neptune-main-soc7_0-2104-PONSOT_SOC7_0_E1_ASIC-20250313133502`. The same as the build of connsys_wifi_a.
- **With our boot path too, LK has loaded the Wi-Fi firmware into EMI.** The read caused no panic and was not stopped by the EMI MPU. Returned to Android automatically.
- Android side (read-only): the A-die is 0x6637. The BT firmware is a LEPIN 20211206 build. The driver is wlan_drv_gen4m_6897. `/vendor/firmware` has soc7_0_ram_mcu_1*_hdr.bin and soc7_0_ram_bt_1*_hdr.bin (spare).

## Wi-Fi stage A and the WF ROM (v107, `notes/wireless/connsys-design.md`, reviewer SIGN-OFF obtained)
- v107 (`hcs=0x81f7`, R0 and dry run):
  - The CONN power domain is already on. All 5 rails are off.
  - VRFIO18 is 1820 mV. MT6368 is SID 5. The clock is a 52 MHz co-clock.
- v107b (`0x3`): INIT_ATF_DATA returned -1. Same as buntOS, so no problem.
- v107e (`0x1ff`):
  - The 5 rails came up. VRFIO18 was corrected to 1700 mV.
  - Passed PAD and the bus protection release, and the chipid check is 0.
  - All SIP steps succeeded (only afe_sw_patch returned -1, again the same as buntOS). The A-die is 0x66378a01.
- v107f (`0xfff`, cpus=1):
  - The conninfra version is 0x02050400. The WF version is 0x02040200.
  - **The WF ROM reached idle (MONFLG 0x1d1e)** (307 ms after releasing the CPU reset).
- Every run returned to Android automatically. Android's Wi-Fi also connected normally afterwards.

## Wi-Fi firmware start (v108, `notes/wireless/wififw-design.md`, reviewer SIGN-OFF obtained. The reviewer hit a usage limit)
- v108b (dry run): NVRAM is 6146 B, the calibration list is 4784 B.
- v108c / v108d:
  - The ring setup is normal (before: all rings empty; after: inside the window 0x8d90xxxx; finally idle).
  - However, after about 1 s it panicked with `kmem_alloc(614400) failed with 3`.
  - Cause: `ml_io_map` uses a dedicated io_submap (8 MiB, not freeable). With the 5 MiB window, there was not enough left for the K-temp DT mapping.
  - Fix (v108f): the window mapping is only 1 MiB, and the RX ring was made smaller.
- v108f (`hwf=0x8f`): the ROM responded to time sync. The PHY actions (NVRAM tags 7 / 8 / 9 / 21) also responded with status 0.
- v108g (`hwf=0xff`):
  - INIT 0x42 was accepted, and **the firmware became N9 ready (booted)**. DMASHDL was also configured.
  - The CE 0x8a response came. However, 5 events with eid 0x07 arrived, so the matching needs checking.
  - NVRAM was sent in 20 pieces with CE 0x48. No panic.
- Every run returned to Android automatically. Android's Wi-Fi also connected afterwards.
- The NVRAM (including the MAC) was placed at `/root/stage2/private/wifi-nvram.bin` in WSL (outside Git, mode 600). Its contents were not displayed anywhere.

## Wi-Fi scan (v109d, `notes/wireless/wifiscan-design.md`, reviewer SIGN-OFF obtained)
- `hwf=0x1eff` (`logs/stage2b-v109d-run1`).
- NIC capability: received correctly with eid 0xEC. 24 elements, A-die 0x6637.
  - The mismatch in v108g was because eid 0x07 (SLEEPY_INFO) is an unrelated event that arrives periodically.
- DBDC off: no response (buntOS does not wait for one either). The RX filter, BSS activate and channel domain (00, no DFS) passed.
- **8 BSSes were received in a passive scan**: 2.4 GHz and 5 GHz, RSSI from -23 to -84 dBm. scan done (eid 0x0d) also arrived.
- No radio waves were transmitted (passive). SSIDs and BSSIDs were not put in the log.
- Returned to Android automatically, and Android's Wi-Fi also connected.

## Wi-Fi connection (v110, `notes/wireless/wificonn-design.md`) and BT (v111, `notes/wireless/bt-design.md`). Both have reviewer SIGN-OFF
- v110c: an active scan (JP) found the target AP (5 GHz ch40, WPA2-PSK/CCMP). Authentication is status 0.
- v110d: association is status 0 (AID 26). The STA record state 3 also got a response.
- v110e: messages 1-4 of the 4-way handshake went through, and the PTK and GTK were obtained.
- v110f: keys were set. **An OFFER was received** in response to the DHCP DISCOVER (the encrypted data path works).
- v111b (`hcs=16383 hwf=2055935 hbt=2047`, Wi-Fi DHCP followed by BT in a single boot):
  - The BT SIP add-radio, BGF power (0x02080000), ROM 0x1d1e, driver own, BEIF, WMT function on (status 0) and HCI_Reset went through.
  - **Read_Local_Version: HCI 14 / LMP 14 (Bluetooth 5.3), MediaTek**. The BD address is set (the value was not recorded).
- The credentials (SSID / PMK) are generated from `/root/stage2/private/wifi-test.conf` and linked into the build (outside Git). This image is not published.
- The arguments are close to the 1000 B limit: the test builds remove hch / hsa / hbd and the automatic swipe (that is why the widgets are white).

## Integrated Wi-Fi (v112, `notes/wireless/a80211-port.md`, reviewer SIGN-OFF obtained)
- v112c (cpus=1):
  - wifid started and issued an Apple80211 request to en0.
  - The persistent connection succeeded. However, it disconnected on event 0x13 (a false beacon loss) about 29 s later. Userland only started after that.
- v112e (cpus=1):
  - 0x13 is ignored, and its own liveness check, reconnection, ENOENT, additional requests and so on were added.
  - **iPadOS obtained IPv4. TX 558 / RX 935**.
  - However, with cpus=1 not a single frame appears on screen (K-flip is 0). A cpus=1 run without Wi-Fi is the same.
- **v112f (cpus=8, `hwlan=67 hwlan-stop=240`, 2026-12-05 14:13):**
  - Confirmed by the user: **Wi-Fi appeared in Settings and could connect, and Google could be displayed in Safari**.
  - The Wi-Fi stop is clean. However, DMA is "enable cleared, NOT idle" (GLO_CFG 5030b872). Needs checking.
- **Unresolved: the home screen is sluggish (user report, deferred)**
  - fps could not be measured in v112f. The per-second K-flip aggregation is printed only during the automatic swipe (htsyn / htpg), and that had been removed because of the argument limit.
  - K-z5: backboardd keeps submitting to the GPU even during interaction, so it is not stopped.
  - Candidates:
    1. The Wi-Fi polling thread (every 5 ms, `hwlan-poll`) keeps using the CPU.
    2. Being connected to the network started background userland processing (sync, downloads, apsd and so on).
    3. The 1 MiB window and the DMA load.
  - How to measure next:
    - Free up space in the arguments, restore the automatic swipe, and measure the K-flip fps. For example: remove `hwlan-stop` and stop at 300 s with `hakios-stop-after`.
    - Compare `hwlan=0` and `hwlan=67`.
    - Try `hwlan-poll=20`.
- The arguments are 998 B, close to the limit. The integrated build needs to make the Wi-Fi values the code defaults to reduce the arguments.

## BT integration (v113-v114, evening of 2026-12-05)
- v113b / v113c:
  - The kernel side worked: the resident driver, HCI, registration of the UART.SK control, and the `bluetooth` service.
  - bluetoothd was on sheng-lite's disable list. It is now removed from the list when BT is enabled (BootWatchdogPolicy.c). With this, Bluetooth appears in Settings.
- v113e (recording bluetoothd's os_log): bluetoothd reports "Unsupported". The cause is VM mode (`vmm-present=1`), where the chip initialization deliberately returns a failure (`notes/wireless/bluetoothd-unsupported.md`).
- v114:
  - Two words (P1 / P2) of bluetoothd are rewritten, re-signed and put into the trust cache. The cdhash is c41d4e31…
  - The kernel assembles it at boot from the diff (99 KB). An overlay of `/usr/sbin` (bit 1 of hosl).
  - Committed. **The boot image exceeds the LK limit (54,231,360 B after expansion) by about 26 KB, so it has not been tried on the real device yet.**
  - Removing the test probes saved about 30 KB and removing hk-oslogd about 15 KB, but this is still not enough.
  - Remaining candidates:
    - Remove the GPU test file embedded in the kernel (gpu_files.inc, about 34 KB). After confirming it is unused.
    - Trim symbols of the plugin and the ICD (requires rebuilding the trust cache).
    - Reduce log strings.

## 2026-12-05 evening: results of the unattended finish (the user was out. No review, per the user's instruction)
- **The everyday build is v115 (written to boot_a)**:
  - Kernel v114e: the Wi-Fi driver and Apple80211, the BT driver (currently disabled), the `/usr/sbin` union (disabled). The test probes and gpu_files.inc were removed.
  - Arguments: from v105, htsyn / htpg / hfb were removed, and `hbd=76` (RTC time + volume buttons, no power key sent) and `hwlan=67` (persistent Wi-Fi connection + keepalive) were added. 983 B.
  - Unattended test (`logs/stage2b-v115-run1`):
    - Wi-Fi: TX 1454 / RX 2529.
    - The stop was clean, and DMA idle was also confirmed. The time was set. The button driver also started. No panic.
  - Size after expansion is 54,228,768 B (2.6 KB below the limit). **Nothing more can be added.**
- BT (v114d-v114i, the build with bluetoothd rewritten, `hwlan=323 hosl=2/3`):
  - The rewritten bluetoothd, still in VM mode, got as far as "Starting up StackManager" and "HCI Transport is set to H4BC".
  - Connected to UART.SK and sent the HCI initialization: 0c03 / 1001 / 1002 / 1003 / 1004 / 1005 / 1009 / 0c01 / 0c63 / 2001 / 0c56 / 0c6d / 2060 / 202f / 2031 / 2024 / 201c / 200f / 204a / 2074 / 0c33 / 0c31. All returned with status 0.
  - But then, about 10 s later, **`exit(1)`** (rv=0x100). launchd restarts it, and this repeats. BlueTool is not running. The reason for the exit does not appear in os_log (even filtering by keywords).
  - Next steps:
    - Use static analysis of bluetoothd to find what it waits for after the HCI initialization (the caller of `exit(1)`, a timer of about 10 s).
    - Or check in the bt_quirks of MT6768 16.5 which responses were rewritten.
  - Headroom in size is also needed: make the bluetoothd diff (99 KB, mostly signature) smaller. If the page hashes of the signature are computed in the kernel, the diff would be a few KB.

## Closing (2026-12-05 17:40)
- **The everyday build is v115** (written to boot_a, read-back MATCH). Wi-Fi, time, volume buttons, widgets.
- Demo (v116: automatic swipe, and opening Safari from hk-oslogd):
  - The swipe worked (14 times, 47 fps). Safari did not open.
  - Stopped on the user's instruction.
- BT:
  - Cause of `exit(1)`: the MT6897 does not set bit 3 of octet 18 of Read_Local_Supported_Commands (`0x0c5b`). bluetoothd cannot send the last step of the HCI initialization, and does `Bluetooth error - restarting` -> `_exit(1)` (`notes/wireless/bluetoothd-exit1.md`. The same path as the 16.5 precedent).
  - In v114j this bit was set (commit "v114j"). The HCI initialization now completes, and after that Broadcom VSCs started flowing (the kernel answers in its place).
  - However, it still repeats `exit(1)` every few tens of seconds (23 times in 5 minutes).
  - **Next steps** (following the precedent in `xnu-kernel-mtk-helio/docs/bluetooth-porting.md`):
    1. Log all VSCs (TRACE of hbtd, 0x40). Capture "`Bluetooth error - restarting { reason, context }`" from bluetoothd's os_log (hk-oslogd, `hosl=3`).
    2. If the reason is 3602 (VSC stall), fix the data length of the response to the stalled VSC. Values from 16.5: fd48 is 1 B, fce2 (sub 0x15 / 0x36) is 16 B, fd1b is 64 B (starting with 0x51), everything else 0 B.
    3. In 16.5, responses to BlueTool's "boot / init", the keybag and wifid were also needed.
  - The BT test build is `hwlan=323 hosl=2` (the v114j configuration). The headroom in kernel size is about 22 KB.

## Buttons (v106d, reviewer SIGN-OFF obtained)
- The driver started: CON0 went from 0x09 to 0x1b, and the sink is connected.
- The user did not press the buttons, so whether it works is unconfirmed. In the test, they will be asked to press them from about 3 minutes in (because the ring buffer overwrites anything older than 120 s).

## Remaining (not started, needs a decision)
- Volume keys and buttons:
  - Volume- is expected to be obtainable by polling the keypad.
  - However, on this board `native_hid_input_requested()` is false, and no HID device that receives the buttons is published. Publishing one changes what userland sees, so it needs review and someone to press and verify.
  - Power and volume+ require reading the interrupt status (PSC) of the MT6363 and clearing it by writing 1. Since this is a write to the PMIC, the reviewer's approval is required.
- Wi-Fi: re-examine the format of the EMI pointer (buntOS patches 0060 / 0086).
- The time zone is displayed as Pacific time (UTC-8). It can be changed in iPadOS Settings.

## 2026-12-05 night: BT iterations v114m-v114p

- v114m: if 200b (LE_Set_Scan_Parameters) is rejected with 0x0c (Command Disallowed), it is treated as done -> the failure moved to 200c.
- v114n: if 200c(enable=1) gets 0x0c, the driver sends 200c(0) and resends the original 200c once (Linux knowledge: 0x0c is a scan-state problem). The rejection went away, and restarts dropped from 19 to 8.
- The remainder is SIGABRT (rv=0x6 reason=2/0x6). In the attended test v114oh (turning BT ON by hand), it turned out that it is killed every time 3 ms after the kernel answers fce2 sub 0x0d locally.
- Disassembly of bluetoothd 17.7.11: sub 0x0d = `_BCM_OlympicReadProfilingStats`, and the response parser 0x100195518 reads four uint16 (assert `ByteStream_NumReadBytesAvail(*pBs) >= 2`). The parser 0x100195180 for sub 0x05/0x0a is 1 byte. The sub echo is not needed (0x1e passes with 0 bytes). The send sites for each fce2 sub and the list of parsers can be regenerated with fce2.py in the working directory (not included).
- v114p: fce2 response length 0x0d -> 8, 0x05/0x0a -> 1. In the unattended test BT stayed in the OFF state (neither scanning nor fce2 was sent), and bluetoothd restarted 0 times over 300 s. Confirmation with BT turned ON has not been done.
- In v114oh, ON/OFF could be toggled by user action, 0401 (Inquiry) flowed, and events also came up from the chip.
- Web research: IntelBTPatcher (bluetoothd scans without a random address set -> 0x12 -> crash. Injects 0x2005 before 0x200b, resets with 0c03) is a close precedent. However, on this device bluetoothd itself sends 2005.
- boot_a was returned to v115 (everyday build) (MATCH).
- Next: turn BT ON with v114p and confirm attended -> if there are no problems, build an everyday build with BT from the v115 arguments + hwlan=323 hosl=2.

## 2026-12-05 night: attended confirmation of BT with v114p (user present) and making it the everyday build
- Run v114pb (the same image as v114p. Arguments are v115 + `hwlan=323 hosl=2`, no synthetic swipe). It terminated by itself and returned to Android.
- User's confirmation: ON from the start. Toggling ON/OFF in Settings works normally. Connected to an LG TV (playback unconfirmed).
- Log: bluetoothd stays a single process (no restarts or SIGABRT). ACL data is 96 up / 97 down, timeouts 0, drops 0. With 0c03 (reset) at OFF, the session ended cleanly twice. Wi-Fi connected and keys were installed. No actual panic.
- **v114p was made the everyday build**: written to boot_a (`scripts/device/run/write-v114p.sh`, sha 5f9ca627…, read-back MATCH). It replaces v115.
- Unconfirmed: audio playback (A2DP), and profiles such as HID.
