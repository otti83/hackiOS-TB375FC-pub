---
name: wireless-reuse-sources
description: "2026-12-02 user research: Wi-Fi/BT for TB375FC should reuse buntOS TB375FC (Linux), an XNU MT6768 MediaTek Wi-Fi project, and UniXNU QcaBluetooth"
metadata:
  node_type: memory
  type: reference
  modified: 2026-12-02T03:14:21.994Z
---

The user's research memo (a local Desktop file titled "Early-implementation survey of Wi-Fi and Bluetooth for iPadOS 17.7.11 on TB375FC / MT6897", 2026-12-02) says:
- github.com/blackmallangcow/buntos-TB375FC: same tablet, mainline Linux, Wi-Fi (soc7_0 CONNSYS + MT6637 RF) and BT (BEIF/EMI rings, WMT, HCI) working; mostly GPL-2.0-only.
- an XNU "HakiOS MT6768 / Infinix Hot 20" project: MediaTek gen4m Wi-Fi with Apple80211/wifid/Settings (iOS 16.5 era).
- github.com/UniXNU/QcaBluetooth: Apple bluetoothd bridge (BlueTool, Type0); swap the GENI UART HW layer for MTK BEIF.
- Plan order: conninfra power manager → BT BEIF→HCI → QcaBluetooth bridge → Wi-Fi FW/scan/WPA2/IP → Apple80211 frontend. No own Wi-Fi/BT/802.11 stacks without approval; keep GPL as reference unless the user decides otherwise.
A survey (notes/wireless/survey.md) verifies these claims. Related: reuse-first-driver-policy.
